#!/usr/bin/env python3
"""Two checks on a branch that a script can decide and a reader of the diff can miss.

  branch_check.py BRANCH --base BASE [--tests-removed]

Run from the root of the target repository. Nothing is checked out: both sides are read from git.
Prints one JSON report and exits 1 when a check fails.

1. No new duplication. A block of MIN_LINES or more lines of code that the branch adds must not
   already exist elsewhere at the head of the branch, and must not be added twice. Test files
   count: that is where pasted helpers pile up. Lines are compared without their indentation;
   blank lines, comments, imports and lines with no name in them are left out. A copy with a
   renamed variable is not caught: this proves a paste, it does not prove there is none.
   A block that was moved is not a copy, because the old place no longer has it at the head.

2. No tests lost. Test definitions are counted in the files of both sides without running
   anything: Python `test_*` functions and methods, JavaScript and TypeScript `it(` and `test(`
   calls in test files, Go `Test*` functions. Fewer at the head than at the base fails, unless
   --tests-removed is given, which is right only when the spec in the issue lists the tests to
   remove. A test class or function the branch puts below a `unittest.main()` call fails too:
   run directly, the file never reaches it. One that was already there in a file the branch
   changes is listed under `there_before` and does not fail the branch. When neither side has a test this
   script can count, the report says "not checked" and the check does not pass silently.
"""
import argparse
import ast
import json
import re
import subprocess
import sys
from collections import defaultdict

from build_index import LANGS
from serpette_config import ignored, is_test, load_config

MIN_LINES = 6
NOT_CODE = re.compile(r"^(#|//|/\*|\*|--|import\b|from\s+\S+\s+import\b|export\s+\*|package\b|use\s|@)|\brequire\(")
JS = {s for s, lang in LANGS.items() if lang == "js"}
JS_TEST = re.compile(r"^\s*(?:it|test)(?:\.(?:only|skip|each|concurrent)\b[^(]*)?\s*\(", re.M)
GO_TEST = re.compile(r"^func\s+(Test\w*)\s*\(", re.M)


def git(*args, check=True):
    result = subprocess.run(["git", *args], capture_output=True, text=True, errors="ignore")
    if check and result.returncode != 0:
        sys.exit(f"branch_check.py: git {' '.join(args[:2])} failed: {(result.stderr.strip().splitlines() or ['no message'])[0]}")
    return result.stdout


def files_at(ref):
    config = load_config()
    return [p for p in git("ls-tree", "-r", "--name-only", ref).splitlines()
            if any(p.lower().endswith(s) for s in LANGS) and not ignored(p, config)]


def code_lines(text):
    """(line number, text without indentation) for each line that counts as code."""
    out = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = " ".join(raw.split())
        if len(re.findall(r"[A-Za-z_]\w*", line)) >= 2 and not NOT_CODE.search(line):
            out.append((number, line))
    return out


def added_lines(base, head):
    """For each file the branch changes, the line numbers it adds."""
    added, path = defaultdict(set), None
    for line in git("diff", "-U0", "--no-renames", f"{base}...{head}").splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@") and path:
            start, _, count = re.match(r"@@ -\S+ \+(\d+)(,(\d+))?", line).groups()
            added[path].update(range(int(start), int(start) + int(count if count is not None else 1)))
    return added


def duplication(base, head):
    added = added_lines(base, head)
    lines = {path: code_lines(git("show", f"{head}:{path}", check=False)) for path in files_at(head)}
    windows = defaultdict(list)  # the text of MIN_LINES code lines in a row -> every place it starts
    for path, rows in lines.items():
        for i in range(len(rows) - MIN_LINES + 1):
            windows["\n".join(text for _, text in rows[i:i + MIN_LINES])].append((path, i))
    pairs = defaultdict(set)  # (file the branch added it to, other file, offset between them) -> window starts
    for places in windows.values():
        for path, i in places:
            if path not in added or not all(n in added[path] for n, _ in lines[path][i:i + MIN_LINES]):
                continue
            for other, j in places:
                # skip itself, and a block that only overlaps itself (a run of the same line)
                if (other, j) != (path, i) and not (other == path and abs(i - j) < MIN_LINES):
                    pairs[(path, other, j - i)].add(i)
    found, seen = [], set()
    for (path, other, shift), starts in sorted(pairs.items()):
        run = []
        for i in sorted(starts) + [None]:
            if run and (i is None or i != run[-1] + 1):
                first, last = run[0], run[-1] + MIN_LINES - 1
                a = (path, lines[path][first][0], lines[path][last][0])
                b = (other, lines[other][first + shift][0], lines[other][last + shift][0])
                if (b, a) not in seen:  # two added copies are one finding, reported once
                    seen.add((a, b))
                    found.append({"lines": last - first + 1, "added_at": f"{a[0]}:{a[1]}-{a[2]}", "same_as": f"{b[0]}:{b[1]}-{b[2]}",
                                  "starts": lines[path][first][1][:80]})
                run = []
            if i is not None:
                run.append(i)
    found.sort(key=lambda f: (-f["lines"], f["added_at"], f["same_as"]))
    return {"pass": not found, "min_lines": MIN_LINES, "found": found}


def python_tests(source):
    """(names of test functions and methods, (line of the unittest.main() call, line of the first test below it) or None)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None, None
    names = [f"{node.name}" for node in ast.walk(tree)
             if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test")]
    ran, unreached = None, None
    for node in tree.body:
        calls_main = any(isinstance(n, ast.Call) and (getattr(n.func, "attr", "") == "main" and getattr(getattr(n.func, "value", None), "id", "") == "unittest")
                         for n in ast.walk(node)) and not isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        if ran is not None and unreached is None:
            is_case = isinstance(node, ast.ClassDef) and (node.name.startswith("Test") or any(
                "TestCase" in ast.unparse(base) for base in node.bases))
            if is_case or (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test")):
                unreached = (ran, node.lineno)
        if ran is None and calls_main:
            ran = node.lineno
    return names, unreached


def count_tests(ref):
    counts, unread = defaultdict(int), []
    for path in files_at(ref):
        suffix = "." + path.rsplit(".", 1)[-1].lower()
        if not (is_test(path) or (suffix == ".py" and path.rsplit("/", 1)[-1].endswith("_test.py"))):
            continue
        text = git("show", f"{ref}:{path}", check=False)
        if suffix == ".py":
            names, _ = python_tests(text)
            if names is None:
                unread.append(path)
            else:
                counts["python"] += len(names)
        elif suffix in JS:
            counts["javascript"] += len(JS_TEST.findall(text))
        elif suffix == ".go":
            counts["go"] += len(GO_TEST.findall(text))
    return counts, unread


def tests(base, head, removed_by_spec):
    start = git("merge-base", base, head).strip()
    before, _ = count_tests(start)
    after, unread = count_tests(head)
    kinds = sorted(set(before) | set(after))
    counts = {kind: {"base": before[kind], "head": after[kind]} for kind in kinds}
    fewer = [kind for kind in kinds if after[kind] < before[kind]]
    unreached, already = [], []
    for path, added in sorted(added_lines(base, head).items()):
        if path.endswith(".py"):
            _, lines = python_tests(git("show", f"{head}:{path}", check=False))
            if lines:  # the branch's doing when it added the test or the call; otherwise it was there before
                (unreached if set(lines) & added else already).append(f"{path}:{lines[1]}")
    problems = [f"{kind}: {before[kind]} tests at the base, {after[kind]} at the head" for kind in fewer if not removed_by_spec]
    problems += [f"{place}: a test below unittest.main() does not run when the file is run directly" for place in unreached]
    problems += [f"{path}: cannot be parsed, so its tests cannot be counted" for path in unread]
    if not any(before.values()) and not any(after.values()) and not problems:
        return {"pass": False, "status": "not checked", "reason": "no tests found in a form this script counts (Python test functions, "
                "JavaScript and TypeScript it/test calls, Go Test functions)", "counts": counts}
    return {"pass": not problems, "status": "checked", "counts": counts, "fewer_allowed_by_spec": bool(removed_by_spec and fewer),
            "problems": problems,
            "there_before": [f"{place}: a test below unittest.main(), in a file this branch changes but not added by it" for place in already]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("branch")
    parser.add_argument("--base", required=True, help="the branch it was cut from")
    parser.add_argument("--tests-removed", action="store_true", help="the spec in the issue lists tests to remove")
    args = parser.parse_args()
    report = {"branch": args.branch, "base": args.base,
              "duplication": duplication(args.base, args.branch), "tests": tests(args.base, args.branch, args.tests_removed)}
    # "not checked" is reported and left to the reader: it is not a pass, and it is not the branch's fault
    report["pass"] = report["duplication"]["pass"] and (report["tests"]["pass"] or report["tests"]["status"] == "not checked")
    print(json.dumps(report, indent=1))
    sys.exit(0 if report["pass"] else 1)


if __name__ == "__main__":
    main()
