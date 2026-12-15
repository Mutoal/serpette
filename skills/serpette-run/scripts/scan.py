#!/usr/bin/env python3
"""The scan: every mechanical check in one fixed order, with no model involved.

  scan.py [--full] [--no-tools]   run the checks, write .serpette/signals.json
  scan.py --questions             print the reading-pass questions
  scan.py --merge-reading FILE    check the answers cover every question, add them to signals.json
  scan.py --account               check every signal has exactly one line in .serpette/dispositions.txt

Run from the root of the target repository. Without --full, results are limited to
the files in .serpette/changed_files.txt. Outside tools (knip, vulture, jscpd) are
run through npx and pipx (or uvx, when pipx cannot run vulture) without installing; one
that cannot run becomes a `tooling` signal, so the reader knows which evidence is missing.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from scope import co_changes, refuse_unusable, resolve
from serpette_config import ignored, load_config
from tracker import TrackerError, Unsupported, tracker

HERE = Path(__file__).parent
STATE = Path(".serpette")
SIGNALS = STATE / "signals.json"
DISPOSITIONS = STATE / "dispositions.txt"
QUESTIONS = json.loads((HERE.parent / "references" / "reading-questions.json").read_text())
DEFINITION = re.compile(r"(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:def|class|function|const|let|var|interface|type|enum)"
                        r"\s+([A-Za-z_]\w*)|([A-Za-z_]\w*)\s*(?::[^=]+)?=[^=]")
SOURCE_SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".sql", ".go", ".rs", ".yml", ".yaml", ".json"}
JS_SUFFIXES = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
TOOL_TIMEOUT = 300
VULTURE_RUNNERS = (["pipx", "run", "vulture"], ["uvx", "vulture"])  # tried in this order


def run(command, cwd=".", timeout=TOOL_TIMEOUT):
    try:
        return subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None


def signal(kind, locations, evidence, source, subject=""):
    """`subject` tells apart two signals of one kind at one location (two packages in one manifest)."""
    return {"kind": kind, "locations": [str(l) for l in locations], "evidence": evidence, "source": source,
            "subject": subject}


def tracked():
    config = load_config()
    return [Path(p) for p in run(["git", "ls-files"]).stdout.splitlines() if not ignored(p, config)]


def read(path):
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def own_scripts(focus):
    """`focus` is the files this scan is about, or None for all of them."""
    out = []
    if focus is not None:
        STATE.mkdir(exist_ok=True)
        (STATE / "focus_files.txt").write_text("\n".join(focus))
    for command in ([str(HERE / "build_index.py"), "--query"] + (["--all"] if focus is None else ["--files-from", str(STATE / "focus_files.txt")]),
                    [str(HERE / "unused_deps.py")]):
        result = run([sys.executable, *command])
        if result is None or result.returncode != 0:
            out.append(signal("tooling", [], f"{Path(command[0]).name} failed", "scan.py"))
            continue
        for item in json.loads(result.stdout):
            if item.get("kind") == "duplication":
                item["evidence"] = f"{item.pop('match')} match, similarity {item.pop('similarity')}, {item.pop('lines')} lines"
            out.append(item)
    return out


def tool_json(text):
    """What a tool printed as JSON, when a config file it loaded printed lines of its own first."""
    try:
        return json.loads(text)
    except ValueError:
        report = [line for line in text.splitlines() if line.startswith("{")]
        if not report:
            raise
        return json.loads(report[-1])


def knip(files):
    out = []
    for manifest in [f for f in files if f.name == "package.json"]:
        result = run(["npx", "--yes", "knip", "--reporter", "json", "--no-progress"], cwd=manifest.parent)
        try:
            issues = tool_json(result.stdout)["issues"]
        except (AttributeError, ValueError, KeyError, TypeError):
            out.append(signal("tooling", [manifest], "knip could not run; unused files and exports not checked", "knip"))
            continue
        for issue in issues:
            path = manifest.parent / issue["file"]
            if issue.get("files"):
                out.append(signal("dead-code", [path], "unused file", "knip"))
            for dep in issue.get("dependencies", []):  # same id as the unused_deps.py signal: a second source
                out.append(signal("unused-dependency", [manifest], f"{dep['name']}: knip finds no use", "knip", dep["name"]))
            for export in issue.get("exports", []) + issue.get("types", []):
                out.append(signal("dead-code", [f"{path}:{export.get('line', '')} {export['name']}"],
                                  f"unused export {export['name']}", "knip"))
    return out


def vulture(files):
    roots = sorted({f.parts[0] for f in files if f.suffix == ".py" and len(f.parts) > 1})
    if not roots:
        return []
    for runner in VULTURE_RUNNERS:  # a machine with uv often has no pipx
        result = run([*runner, *roots, "--min-confidence", "60"])
        if result is not None and result.returncode in (0, 3):
            break
    else:
        return [signal("tooling", roots, "vulture could not run; unused Python code not checked", "vulture")]
    out = []
    for line in result.stdout.splitlines():
        match = re.match(r"(.+?):(\d+): unused (function|method|class|import) '([^']+)' \((\d+)% confidence\)", line)
        if not match:
            continue  # unused variables and attributes are mostly framework fields: too noisy to report
        path, number, what, name, confidence = match.groups()
        if re.search(r"(^|/)tests?/|test_", path):
            continue
        lines = read(Path(path)).splitlines()
        nearby = lines[max(int(number) - 2, 0):int(number)]
        plain = ("@classmethod", "@staticmethod", "@property", "@abstractmethod", "@functools", "@cache", "@lru_cache")
        if what != "import" and any(l.lstrip().startswith("@") and not l.lstrip().startswith(plain) for l in nearby):
            continue  # registered by a decorator (a route, a plugin), so nothing calls it by name
        out.append(signal("dead-code", [f"{path}:{number} {name}"], f"unused {what}, {confidence}% confidence", "vulture"))
    return out


def jscpd():
    with tempfile.TemporaryDirectory() as tmp:
        result = run(["npx", "--yes", "jscpd", "--reporters", "json", "--output", tmp, "--min-lines", "5",
                      "--min-tokens", "40", "--ignore",
                      ",".join(["**/node_modules/**"] + ["**/" + e + ("**" if e.endswith("/") else "")
                                                         for e in load_config()["ignore_paths"]]),
                      "--silent", "."])
        report = Path(tmp) / "jscpd-report.json"
        if result is None or not report.exists():
            return [signal("tooling", [], "jscpd could not run; block-level duplication not checked", "jscpd")]
        out = []
        for dup in json.loads(report.read_text()).get("duplicates", []):
            first, second = dup["firstFile"], dup["secondFile"]
            out.append(signal("duplication", [f"{first['name']}:{first['start']}", f"{second['name']}:{second['start']}"],
                              f"repeated block, {dup['lines']} lines, {dup['tokens']} tokens", "jscpd"))
        return out


def git_history(files):
    """Hotspots (changed often and large) and pairs of files that change together."""
    changes, pairs = co_changes(str(f) for f in files)
    out = []
    sizes = {p: read(Path(p)).count("\n") for p, n in changes.items() if n >= 3}
    for path in sorted(sizes, key=lambda p: -changes[p] * sizes[p])[:5]:
        out.append(signal("hotspot", [path], f"changed in {changes[path]} commits, {sizes[path]} lines", "git history"))
    for n, a, b in sorted(pairs, key=lambda t: (t[1].split("/")[0] == t[2].split("/")[0], -t[0], t[1], t[2]))[:15]:
        where = "in different parts of the system" if a.split("/")[0] != b.split("/")[0] else "in the same part"
        out.append(signal("temporal-coupling", [a, b], f"changed together in {n} commits, {where}", "git history"))
    return out


def dbt_models(files):
    """dbt models that no other model or exposure refers to."""
    if not any(f.name == "dbt_project.yml" for f in files):
        return []
    models = [f for f in files if f.suffix == ".sql" and "models" in f.parts]
    referenced = set()
    for f in files:
        if f.suffix in {".sql", ".yml", ".yaml"}:
            referenced |= {m for m in re.findall(r"ref\(\s*['\"](\w+)['\"]\s*\)", read(f)) if m != f.stem}
    return [signal("dead-model", [m], "no ref() from another model or exposure; check it is not queried directly", "dbt refs")
            for m in models if m.stem not in referenced and not m.stem.startswith("stg_")] + \
           [signal("dead-model", [m], "staging model with no ref() from another model", "dbt refs")
            for m in models if m.stem not in referenced and m.stem.startswith("stg_")]


def doc_drift(files):
    """Names, paths and routes that the docs mention and the code no longer has."""
    code = {str(f): read(f) for f in files if f.suffix in SOURCE_SUFFIXES}
    paths = [str(f) for f in files]
    everything = "\n".join(code.values())
    out = []
    for doc in [f for f in files if f.suffix == ".md"]:
        for number, line in enumerate(read(doc).splitlines(), start=1):
            for span in re.findall(r"`([^`\n]+)`", line):
                span = span.strip()
                route = re.search(r"(?:GET|POST|PUT|PATCH|DELETE)?\s*(/[\w{}/.-]*[\w}])$", span)
                call = re.fullmatch(r"[\w.]*?(\w+)\(\)", span)
                if call:
                    missing = not re.search(r"\b" + re.escape(call.group(1)) + r"\b", everything)
                elif re.fullmatch(r"[\w./-]+/[\w./-]*", span) and not span.startswith("/"):
                    missing = not any(span.rstrip("/") in p for p in paths)
                elif route and span.count("/") >= 2:
                    missing = re.sub(r"\{\w+\}", "", route.group(1)).rstrip("/") not in re.sub(r"\{\w+\}", "", everything)
                else:
                    continue
                if missing:
                    out.append(signal("doc-drift", [f"{doc}:{number}"], f"`{span}` is not in the code", "doc check", span))
    return out


def finish(signals, changed):
    if changed is not None:
        signals = [s for s in signals if not s["locations"] or s["kind"] == "tooling"
                   or any(c in " ".join(s["locations"]) for c in changed)]
    for s in signals:
        s.setdefault("subject", "")
        key = s.pop("key", None) or "|".join(
            [s["kind"], *sorted(re.sub(r":\d+", "", l) for l in s["locations"]), s["subject"]])
        s["id"] = "S-" + hashlib.sha1(key.encode()).hexdigest()[:8]
    unique = {}
    for s in signals:
        first = unique.get(s["id"])
        if first and s["source"] not in first["source"]:  # two tools agree: keep both names
            s.update(source=f"{first['source']} + {s['source']}", evidence=first["evidence"])
        unique[s["id"]] = s
    return sorted(unique.values(), key=lambda s: (s["kind"], s["locations"], s["source"]))


def scan(args):
    if not Path(".git").exists():
        sys.exit("run this from the root of the target repository")
    files = tracked()
    changed_file = STATE / "changed_files.txt"
    changed = None if args.full or not changed_file.exists() or not read(changed_file).strip() \
        else [l for l in read(changed_file).splitlines() if l]
    scope = resolve()
    refuse_unusable(scope)
    covers = "full" if changed is None else f"{len(changed)} changed files"
    if scope["vision_set"] is not None:  # the paid reading follows the vision, not the size of the repository
        changed = sorted(scope["vision_set"]) if changed is None else [c for c in changed if c in scope["vision_set"]]
        covers += f", vision {scope['vision']}: {len(scope['vision_set'])} files"
    signals = own_scripts(changed)
    if not args.no_tools:
        if any(f.suffix in JS_SUFFIXES for f in files):
            signals += knip(files)
        signals += vulture(files)
        signals += jscpd()
    else:
        signals.append(signal("tooling", [], "outside tools skipped (--no-tools)", "scan.py"))
    signals += git_history(files) + dbt_models(files) + doc_drift(files)
    signals = finish(signals, changed)
    STATE.mkdir(exist_ok=True)
    SIGNALS.write_text(json.dumps(signals, indent=1) + "\n")
    print(json.dumps({"signals": len(signals), "by_kind": Counter(s["kind"] for s in signals),
                      "scope": covers}))


def anchor(place):
    """The file and the top-level definition a `path:line` place sits in: the same after the wording of the
    answer, the line numbers or the other places change."""
    match = re.match(r"(.+?):(\d+)", place.strip())
    if not match:
        return place.strip()
    for line in reversed(read(Path(match.group(1))).splitlines()[:int(match.group(2))]):
        found = DEFINITION.match(line)
        if found:
            return f"{match.group(1)} {found.group(1) or found.group(2)}"
    return match.group(1)


def merge_reading(args):
    answers = json.loads(Path(args.merge_reading).read_text())
    problems = [f"no answer for question '{q['key']}'" for q in QUESTIONS
                if not any(a.get("question") == q["key"] for a in answers)]
    problems += [f"answer {i} needs question, concept, places (a list) and agree" for i, a in enumerate(answers)
                 if not isinstance(a.get("places"), list) or "agree" not in a or not a.get("concept")
                 or a.get("question") not in {q["key"] for q in QUESTIONS}]
    if not SIGNALS.exists():
        sys.exit("no .serpette/signals.json here: run this from the root of the target repository, after scan.py")
    for a in answers:
        for place in a.get("places") or []:
            path, line = Path(re.sub(r":\d+.*$| .*$", "", str(place))), re.search(r":(\d+)", str(place))
            if not path.is_file():
                problems.append(f"'{a.get('concept')}': {place} is not a file in this repository")
            elif line and int(line.group(1)) > len(read(path).splitlines()):
                problems.append(f"'{a.get('concept')}': {place} is past the end of the file; count lines per file")
    if problems:
        sys.exit("reading pass incomplete:\n  " + "\n  ".join(problems))
    kinds = {q["key"]: q["kind"] for q in QUESTIONS}
    found, keys, left_out = [], Counter(), []
    vision = resolve()["vision_set"]
    for a in answers:
        if len(a["places"]) < 2 and a["agree"] is not False:
            continue  # checked, defined once or not at all: nothing to report
        if vision is not None and not vision & {re.sub(r":\d+.*$| .*$", "", str(p)) for p in a["places"]}:
            left_out.append(a["concept"])  # no file in the vision states it: not this run's to raise
            continue
        kind = kinds[a["question"]]
        if kind == "knowledge":
            kind = "knowledge-drift" if a["agree"] is False else "knowledge-duplicate"
        found.append(signal(kind, a["places"], f"{a['concept']}: {a.get('evidence', '')}".strip(),
                            f"reading:{a['question']}", a["concept"]))
        # The id comes from the question and where the first place is defined, not from the wording or from
        # `agree`, which differ between runs. A second answer with the same key is numbered, never dropped.
        key = f"reading|{a['question']}|{anchor(a['places'][0]) if a['places'] else ''}"
        keys[key] += 1
        found[-1]["key"] = key if keys[key] == 1 else f"{key}|{keys[key]}"
    existing = [s for s in json.loads(read(SIGNALS) or "[]") if not s["source"].startswith("reading:")]
    signals = finish(existing + found, None)
    SIGNALS.write_text(json.dumps(signals, indent=1) + "\n")
    # Mechanical leads (code repeated in two files, files in different parts that change together) that no
    # answer lists two files of. Not proof of a miss, but a reason to read those files again.
    covered = [{re.sub(r":\d+.*$| .*$", "", str(p)) for p in a["places"]} for a in answers]
    leads = []
    for s in existing:
        files = {re.sub(r":\d+.*$| .*$", "", l) for l in s["locations"]}
        is_lead = (s["kind"] == "duplication" and len(files) > 1) or \
                  (s["kind"] == "temporal-coupling" and "different parts" in s["evidence"])
        if is_lead and not any(len(files & places) > 1 for places in covered):
            leads.append({"id": s["id"], "files": sorted(files)})
    print(json.dumps({"questions_answered": len(QUESTIONS), "answers": len(answers), "signals_added": len(found),
                      "signals": len(signals), "outside_vision_left_out": left_out, "leads_no_answer_covers": leads}))


def account(args):
    """Refuse unless every signal has exactly one disposition: `<id> issue <N>`, `<id> ledger` or
    `<id> discard <reason>`. On the local and github platforms the issue or the ledger must also name the id."""
    signals = {s["id"]: s for s in json.loads(read(SIGNALS) or "[]")}
    seen, counts, problems = Counter(), Counter(), []
    try:
        where = tracker(load_config())
        ledgers = where.ledger_texts()
    except Unsupported:
        where = None  # no tracker to read on this platform: the dispositions file is all that can be checked
    except TrackerError as problem:
        sys.exit(f"scan.py --account: {problem}")
    for number, line in enumerate(read(DISPOSITIONS).splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        sid, what, rest = (line.split(None, 2) + ["", ""])[:3]
        seen[sid] += 1
        counts[what] += 1
        if sid not in signals:
            problems.append(f"line {number}: {sid} is not a signal id in {SIGNALS}")
        elif what == "issue" and re.fullmatch(r"#?\d+", rest.strip()):
            if where and sid not in where.issue_text(rest.strip().lstrip("#")):
                problems.append(f"line {number}: issue {rest.strip()} does not exist or does not name {sid}")
        elif what == "ledger" and not rest:
            if where and not any(sid in text for text in ledgers):
                problems.append(f"line {number}: no issue labelled serpette:ledger names {sid}")
        elif what == "discard" and rest.strip():
            pass
        else:
            problems.append(f"line {number}: write `{sid} issue <number>`, `{sid} ledger` or `{sid} discard <reason>`")
    problems += [f"{sid} has {n} lines; one signal, one disposition" for sid, n in seen.items() if n > 1]
    # A lead is not a finding and nobody has to decide it; a line for one is accepted, not required.
    problems += [f"missing: {sid}  {s['kind']}  {' '.join(s['locations'][:2])}  {s['evidence'][:60]}"
                 for sid, s in signals.items() if sid not in seen and not s.get("lead")]
    if problems:
        sys.exit(f"the books do not balance ({len(signals)} signals, {len(problems)} problems):\n  " + "\n  ".join(problems))
    print(json.dumps({"signals": len(signals), **counts}))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--no-tools", action="store_true", help="skip knip, vulture and jscpd")
    parser.add_argument("--questions", action="store_true")
    parser.add_argument("--merge-reading", metavar="FILE")
    parser.add_argument("--account", action="store_true")
    args = parser.parse_args()
    if args.questions:
        print(json.dumps(QUESTIONS, indent=1))
    elif args.merge_reading:
        merge_reading(args)
    elif args.account:
        account(args)
    else:
        scan(args)


if __name__ == "__main__":
    main()
