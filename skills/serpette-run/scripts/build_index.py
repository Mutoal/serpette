#!/usr/bin/env python3
"""Build or update the codebase index, and find code that repeats other code.

The index lets an incremental run compare a few changed files against the whole
codebase without re-reading it. Only files whose content changed are re-parsed.
Run from the root of the target repository.

  build_index.py                 update .serpette/index/symbols.json
  build_index.py --query         also report duplicates involving the changed files
                                 (.serpette/changed_files.txt, or --files a b c)
  build_index.py --query --all   report duplicates across the whole codebase

Supported: Python (parsed), JavaScript/TypeScript, Go, Rust (pattern-matched),
SQL (one symbol per file). Other files are skipped. Functions are indexed, not
classes: in Python a copied class shows up through its methods; JavaScript and
TypeScript class methods are not indexed yet. Matching is
textual: copies with renamed variables score lower and may be missed.
"""
import argparse
import ast
import hashlib
import json
import re
import subprocess
import zlib
from collections import defaultdict
from pathlib import Path

from serpette_config import ignored, is_test, load_config

INDEX = Path(".serpette/index/symbols.json")
CHANGED = Path(".serpette/changed_files.txt")
VERSION = 2  # 2: a Python method records its class as `owner`
SKETCH_SIZE = 32
BRACE_PATTERNS = {
    "js": [
        r"^[ \t]*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(\w+)",
        r"^[ \t]*(?:export\s+)?(?:const|let|var)\s+(\w+)[^=\n]*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*(?::[^=\n]*)?=>",
    ],
    "go": [r"^func\s+(?:\([^)]*\)\s*)?(\w+)"],
    "rust": [r"^[ \t]*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+(\w+)"],
}
LANGS = {
    ".py": "python", ".sql": "sql", ".go": "go", ".rs": "rust",
    ".js": "js", ".jsx": "js", ".ts": "js", ".tsx": "js", ".mjs": "js", ".cjs": "js",
}
COMMON_NAMES = {"main", "init", "__init__", "constructor", "render", "setup", "run", "handler",
                "get", "set", "test", "default", "index", "new", "update", "create", "delete"}


def fingerprint(text):
    """Whitespace-insensitive hash plus a small sketch for similarity."""
    tokens = re.findall(r"[A-Za-z_]\w*|\d+|[^\s\w]", text)
    digest = hashlib.sha1(" ".join(tokens).encode()).hexdigest()[:16]
    shingles = {zlib.crc32(" ".join(tokens[i:i + 3]).encode()) for i in range(max(1, len(tokens) - 2))}
    return digest, sorted(shingles)[:SKETCH_SIZE]


def symbol(name, line, text, owner=""):
    """`owner` is the class a method belongs to, or empty for a function."""
    digest, sketch = fingerprint(text)
    return {"name": name, "line": line, "lines": text.count("\n") + 1, "hash": digest, "sketch": sketch, "owner": owner}


def python_symbols(source):
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    owner = {id(child): node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef) for child in node.body}
    found = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
                body = body[1:]  # ignore docstring
            text = "\n".join(ast.unparse(stmt) for stmt in body)  # drops comments and formatting
            found.append(symbol(node.name, node.lineno, text, owner.get(id(node), "")))
    return found


def brace_symbols(source, lang):
    clean = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group().count("\n"), source, flags=re.S)
    clean = re.sub(r"//[^\n]*", "", clean)
    found = []
    for pattern in BRACE_PATTERNS[lang]:
        for match in re.finditer(pattern, clean, flags=re.M):
            line_end = clean.find("\n", match.end())
            line_end = len(clean) if line_end == -1 else line_end
            start = clean.find("{", match.end(), line_end + 200)
            if start == -1:
                body = clean[match.end():line_end]  # one-line arrow function
            else:
                depth, pos = 0, start
                while pos < len(clean):
                    depth += {"{": 1, "}": -1}.get(clean[pos], 0)
                    if depth == 0:
                        break
                    pos += 1
                body = clean[start:pos + 1]
            found.append(symbol(match.group(1), clean.count("\n", 0, match.start()) + 1, body))
    return found


def extract(path, lang):
    try:
        source = Path(path).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    if lang == "python":
        return python_symbols(source)
    if lang == "sql":
        text = re.sub(r"--[^\n]*", "", source)
        return [symbol(Path(path).stem, 1, text)]
    return brace_symbols(source, lang)


def update_index():
    old = {}
    if INDEX.exists():
        loaded = json.loads(INDEX.read_text())
        if loaded.get("version") == VERSION:
            old = loaded["files"]
    files, parsed = {}, 0
    config = load_config()
    listing = subprocess.run(["git", "ls-files", "-s"], check=True, capture_output=True, text=True).stdout
    for row in listing.splitlines():
        meta, path = row.split("\t", 1)
        lang = LANGS.get(Path(path).suffix.lower())
        if not lang or ignored(path, config):
            continue
        blob = meta.split()[1]
        if path in old and old[path]["blob"] == blob:
            files[path] = old[path]
        else:
            files[path] = {"blob": blob, "symbols": extract(path, lang)}
            parsed += 1
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps({"version": VERSION, "files": files}))
    return files, parsed


def similarity(a, b):
    union = sorted(set(a) | set(b))[:SKETCH_SIZE]
    both = set(a) & set(b)
    return sum(1 for x in union if x in both) / len(union) if union else 0.0


def find_duplicates(files, focus, min_lines, threshold, limit, same_name_min=None):
    """Pairs of similar symbols. focus = set of paths to report on, or None for all.

    Two definitions that share only a name are weak evidence. Such a pair is not reported at all when
    either file is a test or when the two are methods of differently named classes (test doubles and
    interfaces repeat method names by design). Otherwise it is reported with the similarity of the two
    bodies, and marked `lead` when that is below `same_name_min`: the reading pass and the neighbour
    search still see a lead, and rank.py never makes it a candidate. When unsure, a lead: it costs
    nothing, and a candidate costs an investigation."""
    if same_name_min is None:
        same_name_min = load_config()["same_name_min_similarity"] / 100
    entries = [(path, s) for path, data in files.items() for s in data["symbols"]]
    by_hash, by_sketch, by_name = defaultdict(list), defaultdict(list), defaultdict(list)
    for i, (path, s) in enumerate(entries):
        if s["lines"] >= min_lines:
            by_hash[s["hash"]].append(i)
            for value in s["sketch"][:8]:
                by_sketch[value].append(i)
        if len(s["name"]) >= 4 and s["name"].lower() not in COMMON_NAMES:
            by_name[s["name"]].append(i)

    pairs = {}

    def consider(i, j, match, score):
        (path_a, a), (path_b, b) = entries[i], entries[j]
        if i == j or (path_a == path_b and a["line"] < b["line"] + b["lines"] and b["line"] < a["line"] + a["lines"]):
            return  # same symbol, or one nested inside the other
        if focus is not None and entries[i][0] not in focus and entries[j][0] not in focus:
            return
        key = (min(i, j), max(i, j))
        if key not in pairs or score > pairs[key][1]:
            pairs[key] = (match, score)

    for group in by_hash.values():
        for i in group:
            for j in group:
                consider(i, j, "exact", 1.0)
    for group in by_sketch.values():
        if len(group) > 200:  # boilerplate shared by too many symbols to be a useful signal
            continue
        for i in group:
            for j in group:
                if i < j:
                    score = similarity(entries[i][1]["sketch"], entries[j][1]["sketch"])
                    if score >= threshold:
                        consider(i, j, "near", round(score, 2))
    for group in by_name.values():
        for i in group:
            for j in group:
                (path_a, a), (path_b, b) = entries[i], entries[j]
                if i >= j or path_a == path_b or is_test(path_a) or is_test(path_b):
                    continue
                if a.get("owner") and b.get("owner") and a["owner"] != b["owner"]:
                    continue
                consider(i, j, "same-name", round(similarity(a["sketch"], b["sketch"]), 2))

    results = []
    for (i, j), (match, score) in pairs.items():
        size = min(entries[i][1]["lines"], entries[j][1]["lines"])
        results.append({
            "kind": "duplication", "match": match, "similarity": score, "lines": size,
            "locations": [f"{entries[k][0]}:{entries[k][1]['line']} {entries[k][1]['name']}" for k in (i, j)],
            "source": "build_index.py",
        })
        if match == "same-name" and score < same_name_min:
            results[-1]["lead"] = True
    results.sort(key=lambda r: (r["match"] == "same-name", -r["similarity"] * r["lines"]))
    return results[:limit]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--query", action="store_true", help="report duplicates as JSON")
    parser.add_argument("--all", action="store_true", help="with --query: whole codebase, not just changed files")
    parser.add_argument("--files", nargs="*", help="with --query: files to check instead of changed_files.txt")
    parser.add_argument("--files-from", metavar="FILE", help="with --query: the same, one path per line in a file")
    parser.add_argument("--min-lines", type=int, default=5)
    parser.add_argument("--threshold", type=float, default=0.6)
    parser.add_argument("--limit", type=int, default=200)
    args = parser.parse_args()

    files, parsed = update_index()
    if not args.query:
        total = sum(len(d["symbols"]) for d in files.values())
        print(f"indexed files={len(files)} symbols={total} reparsed={parsed}")
        return
    if args.all:
        focus = None
    elif args.files_from:
        focus = set(Path(args.files_from).read_text().split("\n")) - {""}
    elif args.files is not None:
        focus = set(args.files)
    else:
        focus = set(CHANGED.read_text().split("\n")) - {""} if CHANGED.exists() else set()
    print(json.dumps(find_duplicates(files, focus, args.min_lines, args.threshold, args.limit), indent=2))


if __name__ == "__main__":
    main()
