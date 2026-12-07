#!/usr/bin/env python3
"""The fast lane: decide, with no model, which removals are safe enough to skip investigation.

  fast_lane.py                  read .serpette/signals.json; write .serpette/fast_lane.json and one
                                issue body per group under .serpette/fast_lane/
  fast_lane.py --check GROUP    check a branch against GROUP's locked list; exit 1 if it fails
                                (--base and --head default to the recorded baseline and HEAD)

Run from the root of the target repository, after scan.py. The rules and the reasons
for them are in references/fast-lane.md. Anything a rule cannot settle is held, with
the reason, and stays available to triage.
"""
import argparse
import ast
import fnmatch
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

from scope import named, resolve
from serpette_config import load_config
from unused_deps import IMPORT_NAMES

HERE = Path(__file__).parent
STATE = Path(".serpette")
PLAN = STATE / "fast_lane.json"
RUNTIME_ONLY = [line.split("#")[0].strip() for line in
                (HERE.parent / "references" / "runtime-only-packages.txt").read_text().splitlines()]
LOCK_FILES = {"package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb",
              "poetry.lock", "Pipfile.lock", "uv.lock"}
JS_SUFFIXES = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
ENTRY_STEMS = {"__init__", "__main__", "main", "manage", "setup", "conftest", "wsgi", "asgi", "settings", "index"}
ENTRY_FOLDERS = {"migrations", "alembic", "scripts", "bin", "tests", "test"}
LOADS_BY_NAME = re.compile(r"import_module|__import__|pkgutil|iter_modules|walk_packages|entry_points|"
                           r"importlib\.util|glob\(|listdir|scandir")
JS_EXPORT = r"export\s+(?:default\s+)?(?:async\s+)?(?:function\*?|class|const|let|var|type|interface|enum)\s+(\w+)"
JS_TOP_LEVEL = r"^(?:export\s+)?(?:async\s+)?(?:function\*?|class|const|let|var)\s+(\w+)"
NOT_FAIL_OBVIOUS = {
    "dead-model": "a model builds a table that can be queried from outside the repository; a wrong removal "
                  "leaves it silently stale, so this needs investigation",
}
IF_WRONG = {
    "code": "If one of these is used after all, the import or call fails loudly the first time it runs. "
            "It cannot produce a plausible wrong number.",
    "dependencies": "If one of these is needed after all, the first import or command that needs it fails loudly "
                    "at start-up. Before merging, think of anything loaded without an import that this "
                    "repository cannot show: a start command kept in deployment settings elsewhere, or an "
                    "optional backend of another library.",
}


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True).stdout


def word(name):
    return re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)")


class Repo:
    """The tracked files as they are now, and the commit `min_age_days` ago to compare with."""

    def __init__(self, today, min_age_days):
        self.days = min_age_days
        self.texts = {}
        for path in git("ls-files").splitlines():
            if not path.startswith(".serpette/") and Path(path).name not in LOCK_FILES:
                try:
                    self.texts[path] = Path(path).read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    pass
        cutoff = (today - timedelta(days=min_age_days)).strftime("%Y-%m-%dT%H:%M:%S")
        self.old = git("rev-list", "-1", f"--before={cutoff}", "HEAD").strip()

    def named_in(self, name, exact=True):
        """Files that mention `name`, with counts. exact=False matches any substring in any letter case."""
        if exact:
            pattern = word(name)
            return {p: len(pattern.findall(t)) for p, t in self.texts.items() if name in t and pattern.search(t)}
        return {p: t.lower().count(name.lower()) for p, t in self.texts.items() if name.lower() in t.lower()}

    def unsettled(self, path, names, snippet, exact=True):
        """Why the item is too new to remove, or '' when it has sat unchanged and unreferenced for `days`."""
        if not self.old:
            return f"the repository has no commit older than {self.days} days"
        shown = subprocess.run(["git", "show", f"{self.old}:{path}"], capture_output=True, text=True)
        if shown.returncode != 0:
            return f"added within the last {self.days} days: unfinished, not dead"
        if names_now := elsewhere(self, names, path) if exact else "":
            return names_now
        if (snippet if snippet is not None else self.texts[path]) not in shown.stdout:
            return f"changed within the last {self.days} days"
        for name in names:
            flags = ["-w"] if exact else ["-i"]
            hits = {line.split(":", 1)[1] for line in git("grep", "-I", "-l", "-F", *flags, "-e", name, self.old).splitlines()}
            others = sorted(h for h in hits if h != path and Path(h).name not in LOCK_FILES)
            if others:
                return f"{name} was still referenced {self.days} days ago (in {others[0]})"
        return ""


def elsewhere(repo, names, path):
    """A sentence naming the first other file that mentions one of `names`, or ''."""
    for name in sorted(names):
        others = sorted(p for p in repo.named_in(name) if p != path)
        if others:
            return f"{name} is named in {others[0]}" + (f" and {len(others) - 1} more" if len(others) > 1 else "")
    return ""


def dependency(repo, signal):
    manifest, name = signal["locations"][0], signal["subject"]
    if Path(manifest).name == "package.json" and "knip" not in signal["source"]:
        return None, "one signal only: knip did not also report it as unused"
    if any(fnmatch.fnmatch(name.lower(), pattern) for pattern in RUNTIME_ONLY if pattern):
        return None, "on the runtime-only list: used from the command line or loaded by a framework, not imported"
    names = sorted({name, IMPORT_NAMES.get(name.lower(), name.replace("-", "_"))})
    for candidate in names:
        counts = repo.named_in(candidate, exact=False)
        others = sorted(p for p in counts if p != manifest)
        if others:
            return None, f"{candidate} appears in {others[0]}" + (f" and {len(others) - 1} more" if len(others) > 1 else "")
        if counts.get(manifest, 0) > 1:
            return None, f"{candidate} appears more than once in {manifest}: a script or setting may use it"
    line = next(l.strip().rstrip(",") for l in repo.texts[manifest].splitlines() if name.lower() in l.lower())
    reason = repo.unsettled(manifest, names, line, exact=False)
    evidence = [signal["evidence"], f"the name appears nowhere else in {len(repo.texts)} tracked files, in any letter case"]
    if "knip" in signal["source"]:
        evidence.insert(1, "knip also reports it as unused")
    return {"kind": "dependency", "path": manifest, "name": name, "names": names, "lines": 1, "evidence": evidence}, reason


def js_file(repo, signal):
    path = signal["locations"][0]
    text, stem = repo.texts.get(path, ""), Path(path).stem
    if Path(path).suffix not in JS_SUFFIXES or stem in ENTRY_STEMS or ".config" in path or path.endswith(".d.ts"):
        return None, "an entry point, config or declaration file: run or loaded by name, not imported"
    names = sorted({stem, *re.findall(JS_EXPORT, text)})
    reason = repo.unsettled(path, names, None)
    return {"kind": "file", "path": path, "name": "", "names": names, "lines": text.count("\n"),
            "evidence": ["knip: no file imports it", f"not named in any other tracked file: {', '.join(names)}"]}, reason


def declaration(lines, start):
    """(first, last+1) line indexes of the exported declaration at `start`, with the comment above it, or None."""
    if not re.match(r"export\s+(?!default\b)(?:async\s+)?(?:function|const|let|var|class|type|interface|enum)\b", lines[start]):
        return None
    depth = 0
    for index in range(start, len(lines)):
        code = re.sub(r"""(['"`])(?:\\.|(?!\1).)*\1|//.*""", "", lines[index])
        depth += sum(code.count(c) for c in "([{") - sum(code.count(c) for c in ")]}")
        if depth < 0:
            return None
        if depth == 0 and code.rstrip().endswith((";", "}")):
            while start > 0 and lines[start - 1].lstrip().startswith(("//", "/*", "*")):
                start -= 1
            return start, index + 1
    return None


def js_export(repo, signal):
    where, name = signal["locations"][0].rsplit(" ", 1)
    path, number = where.rsplit(":", 1)
    text, stem = repo.texts.get(path, ""), Path(path).stem
    counts = repo.named_in(name)
    if sum(counts.values()) != 1:
        extra = sum(counts.values()) - 1
        return None, f"{name} is named {extra} more time(s) (in {', '.join(sorted(counts))}): if only the word " \
                     "`export` can go, no line is removed"
    quoted = r"""['"][^'"]*\b""" + re.escape(stem) + r"""(?:\.\w+)?['"]"""
    if any(re.search(r"\*\s*(?:as\s+\w+\s+)?from\s*" + quoted + r"|(?:require|import)\(\s*" + quoted, t)
           for p, t in repo.texts.items() if Path(p).suffix in JS_SUFFIXES):
        return None, f"{stem} is imported whole (`* as`, `require` or `import()`), so a member can be reached by a built name"
    lines = text.splitlines()
    span = declaration(lines, int(number) - 1) if number.isdigit() and int(number) <= len(lines) else None
    if span is None:
        return None, "the script cannot measure where the declaration ends"
    snippet, rest = "\n".join(lines[span[0]:span[1]]), "\n".join(lines[:span[0]] + lines[span[1]:])
    defined = set(re.findall(JS_TOP_LEVEL, rest, flags=re.M))
    for imported in re.findall(r"^import\s+(.+?)\s+from", rest, flags=re.M):
        defined |= set(re.findall(r"\w+", imported)) - {"as", "type"}
    for other in sorted(defined & set(re.findall(r"\w+", snippet))):
        if len(word(other).findall(rest)) == 1:
            return None, f"removing it would leave {other} unused in {path}: more than a deletion"
    return {"kind": "export", "path": path, "name": name, "names": [name], "lines": span[1] - span[0],
            "evidence": [f"knip: {signal['evidence']}", f"{name} appears once in the tracked files, at its definition"]}, \
        repo.unsettled(path, [name], snippet)


def python_module(repo, path):
    text, parts = repo.texts.get(path, ""), Path(path).parts
    stem = Path(path).stem
    if stem in ENTRY_STEMS or ENTRY_FOLDERS & set(parts) or "__main__" in text:
        return None, "an entry point, script or test: run by name, not imported"
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None, "the file does not parse"
    names = {stem}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names |= {t.id for t in targets if isinstance(t, ast.Name)}
    names = sorted(names)
    parent = Path(path).parent
    reason = repo.unsettled(path, names, None)
    if not reason and LOADS_BY_NAME.search(repo.texts.get(str(parent / "__init__.py"), "")):
        reason = f"{parent}/__init__.py loads modules by name"
    if not reason:
        in_string = re.compile(r"""['"][^'"]*\b""" + re.escape(parent.name) + r"\b")
        loader = next((p for p, t in sorted(repo.texts.items()) if p.endswith(".py") and any(
            LOADS_BY_NAME.search(line) and in_string.search(line) for line in t.splitlines())), None)
        reason = f"{loader} loads modules from {parent.name} by name" if loader else ""
    return {"kind": "module", "path": path, "name": "", "names": names, "lines": text.count("\n"),
            "evidence": ["vulture: unused code in the file",
                         f"not named in any other tracked file: {', '.join(names)}",
                         "its package does not load modules by name"]}, reason


def candidates(repo, signals):
    """(signal ids, label, item or None, reason held) for every signal the lane considers, in a fixed order."""
    modules = {}
    for signal in sorted(signals, key=lambda s: (s["kind"], s["locations"], s["id"])):
        label = f"{signal['locations'][0]} {signal.get('subject', '')}".strip() if signal["locations"] else ""
        if signal["kind"] in NOT_FAIL_OBVIOUS:
            yield [signal["id"]], label, None, NOT_FAIL_OBVIOUS[signal["kind"]]
        elif signal["kind"] == "unused-dependency":
            yield [signal["id"]], label, *dependency(repo, signal)
        elif signal["kind"] == "dead-code" and signal["source"] == "knip":
            yield [signal["id"]], label, *(js_file if signal["evidence"] == "unused file" else js_export)(repo, signal)
        elif signal["kind"] == "dead-code" and signal["source"] == "vulture":
            path = signal["locations"][0].split(":")[0]
            if re.match(r"unused (function|class)", signal["evidence"]):
                modules.setdefault(path, []).append(signal["id"])
            else:
                yield [signal["id"]], label, None, "only whole unimported Python modules are in the lane, not a method or import"
    for path, ids in sorted(modules.items()):
        yield ids, path, *python_module(repo, path)


def lock(base, items):
    listed = [[i["kind"], i["path"], i["name"], i["lines"]] for i in items]
    return hashlib.sha256(json.dumps([base, listed]).encode()).hexdigest()[:16]


def issue_body(group, base):
    items, part, sort = group["items"], group["part"], group["class"]
    rows = "\n".join(f"| {n} | `{i['path']}`{' `' + i['name'] + '`' if i['name'] else ''} | "
                     f"{'the whole file' if i['kind'] in ('file', 'module') else 'the declaration' if i['kind'] == 'export' else 'its line in the manifest'}"
                     f" | {i['lines']} | {'; '.join(i['evidence'])} |" for n, i in enumerate(items, start=1))
    return f"""# {group['title']}

Chosen by `scripts/fast_lane.py` from scan signals, with no model involved. Each item passed every rule in
`references/fast-lane.md` and has been unchanged and unreferenced for at least {group['min_age_days']} days.

## Goal

Delete the {len(items)} item(s) below from `{part}` and change nothing else.

## Items

| # | Item | Remove | Lines | Evidence |
| --- | --- | --- | --- | --- |
{rows}

## Acceptance criteria (locked: `{group['lock']}`)

1. `fast_lane.py --check {group['group']}` prints `"pass": true` and the lock above. It checks that every item
   is gone, that no tracked file still names one, that no other file changed and that no line was added.
2. The test suite gives the same result as on the baseline.
3. `net_lines.py` reports zero or more net production lines removed, never fewer.

There are no characterisation tests: unreferenced code has no behaviour to record. The lock stands in for the
frozen-test hash.

## Interfaces

Removed: the items above. Every other interface stays the same.

## Out of scope

Any other edit, including fixing something noticed on the way. If an item cannot be removed by deletion alone,
leave it and say so on this issue.

## If this is wrong

{IF_WRONG[sort]}

## Baseline

`{base}`
"""


def decide(args):
    config = load_config()
    today = datetime.strptime(args.today, "%Y-%m-%d") if args.today else datetime.now()
    base = git("rev-parse", "HEAD").strip()
    plan = {"enabled": str(config["fast_lane"]).lower() not in ("off", "false", "no", "0"), "base": base,
            "min_age_days": config["dead_code_min_age_days"], "max_lines": config["fast_lane_max_lines"],
            "lines": 0, "groups": [], "held": []}
    if plan["enabled"]:
        repo = Repo(today, plan["min_age_days"])
        branches = git("for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes").split()
        keep = [str(k) for k in config["fast_lane_keep"]]
        scope = resolve(config)
        eligible = []
        for ids, label, item, reason in candidates(repo, json.loads((STATE / "signals.json").read_text())):
            if item and not reason:
                part = Path(item["path"]).parts[0] if len(Path(item["path"]).parts) > 1 else "root"
                item.update(signals=ids, group=f"{part}-{'dependencies' if item['kind'] == 'dependency' else 'code'}")
                waiting = [b for b in branches if b.endswith("fast-" + item["group"])]
                if not scope["reaches"](item["path"]):
                    reason = f"outside the reach of this run ({named(item['path'], scope['rules'])}): theirs to remove"
                elif item["path"] in keep or item["name"] in keep:
                    reason = "listed in fast_lane_keep"
                elif waiting:
                    reason = f"an earlier fast-lane change for {item['group']} is still open (branch {waiting[0]})"
                elif item["lines"] > plan["max_lines"]:
                    reason = f"larger than fast_lane_max_lines ({plan['max_lines']}): goes through triage"
            if reason:
                plan["held"].append({"signals": ids, "item": label, "reason": reason})
            else:
                eligible.append(item)
        groups = {}
        for item in sorted(eligible, key=lambda i: (i["group"], i["path"], i["name"])):
            if plan["lines"] + item["lines"] > plan["max_lines"]:
                plan["held"].append({"signals": item["signals"], "item": f"{item['path']} {item['name']}".strip(),
                                     "reason": f"over this run's cap of {plan['max_lines']} lines: next run"})
                continue
            plan["lines"] += item["lines"]
            groups.setdefault(item.pop("group"), []).append(item)
        (STATE / "fast_lane").mkdir(parents=True, exist_ok=True)
        for name, items in groups.items():
            part, sort = name.rsplit("-", 1)
            count, lines = len(items), sum(i["lines"] for i in items)
            title = (f"Fast lane: remove {count} unused dependenc{'y' if count == 1 else 'ies'} from {part}" if sort == "dependencies"
                     else f"Fast lane: delete {count} unreferenced item{'' if count == 1 else 's'} in {part} ({lines} lines)")
            group = {"group": name, "part": part, "class": sort, "title": title, "branch_suffix": f"fast-{name}",
                     "lock": lock(base, items), "lines": lines, "min_age_days": plan["min_age_days"],
                     "issue_body": str(STATE / "fast_lane" / f"{name}.md"), "items": items}
            Path(group["issue_body"]).write_text(issue_body(group, base))
            plan["groups"].append(group)
    PLAN.write_text(json.dumps(plan, indent=1) + "\n")
    print(json.dumps({"enabled": plan["enabled"], "lines": plan["lines"], "held": len(plan["held"]),
                      "groups": [{k: g[k] for k in ("group", "title", "lock", "lines", "issue_body", "branch_suffix")}
                                 | {"items": [f"{i['path']} {i['name']}".strip() for i in g["items"]]}
                                 for g in plan["groups"]]}, indent=1))


def check(args):
    plan = json.loads(PLAN.read_text())
    group = next((g for g in plan["groups"] if g["group"] == args.check), None)
    if group is None:
        sys.exit(f"no fast-lane group named {args.check}")
    base, head, items = args.base or plan["base"], args.head, group["items"]
    span = f"{base}...{head}"
    status = dict(reversed(row.split("\t", 1)) for row in git("diff", "--name-status", span).splitlines())
    counts = {path: (added, deleted) for added, deleted, path in
              (row.split("\t", 2) for row in git("diff", "--numstat", span).splitlines())}
    listed = {i["path"] for i in items}
    problems = [f"{path} changed and is not on the list" for path in sorted(status)
                if path not in listed and not (Path(path).name in LOCK_FILES and group["class"] == "dependencies")]
    for path in sorted(listed & set(counts)):
        added, deleted = (int(n) if n.isdigit() else 0 for n in counts[path])
        mine = [i for i in items if i["path"] == path]
        allowed = 1 if mine[0]["kind"] == "dependency" else 0  # a JSON list may need one comma moved
        if added > allowed:
            problems.append(f"{path}: {added} line(s) added")
        if mine[0]["kind"] in ("dependency", "export") and deleted > sum(i["lines"] for i in mine) + 2 * len(mine):
            problems.append(f"{path}: {deleted} lines deleted, more than the listed items")
    for item in items:
        whole, exact = item["kind"] in ("file", "module"), item["kind"] != "dependency"
        if whole and status.get(item["path"]) != "D":
            problems.append(f"{item['path']} is not deleted")
        for name in item["names"]:
            hits = {line.split(":", 1)[1] for line in
                    git("grep", "-I", "-l", "-F", "-w" if exact else "-i", "-e", name, head).splitlines()}
            for hit in sorted(h for h in hits if Path(h).name not in LOCK_FILES and not h.startswith(".serpette/")):
                problems.append(f"{name} is still named in {hit}")
    print(json.dumps({"group": group["group"], "lock": lock(plan["base"], items), "base": base, "head": head,
                      "pass": not problems, "problems": problems}, indent=1))
    sys.exit(1 if problems else 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", metavar="GROUP")
    parser.add_argument("--base")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--today", help="YYYY-MM-DD, to make the age rule repeatable in tests")
    args = parser.parse_args()
    check(args) if args.check else decide(args)


if __name__ == "__main__":
    main()
