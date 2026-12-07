#!/usr/bin/env python3
"""Where this run reads and where it may change code. No model involved.

  scope.py                    profile, vision, action, and the files in the vision and in reach
  scope.py check BRANCH       fail when the branch changes a file outside the reach
  scope.py owners FILE...     who the repository's ownership file gives each file to

Vision is where the paid reading looks: `touched` (files the person of this checkout changed in
the last `touched_days`, committed or not, plus their neighbours), `area` (the paths in `scope`,
or every file the ownership file gives to `owner`), or `all`. Neighbours are files that change
together with a touched file or that the index pairs with one as a copy; they are read, never
changed. Reach is where code may change: the touched files, the area, or everything, less any
file the ownership file gives to someone else when `owner` is set.

Every other script asks this one. Run from the root of the target repository.
"""
import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

from serpette_config import PROFILES, RENAMED, ignored, load_config

OWNER_FILES = [".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS"]
# Written by a package manager when a manifest beside it changes: it goes with the manifest.
LOCKS = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "uv.lock", "Pipfile.lock", "Cargo.lock"}


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True).stdout


def tracked(config, ref="HEAD"):
    listing = git("ls-files") if ref == "HEAD" else git("ls-tree", "-r", "--name-only", ref)  # here: with work not yet committed
    return [p for p in listing.splitlines() if not ignored(p, config)]


def co_changes(files):
    """How often each file changed, and the pairs that change together: at least twice, and in at
    least half the commits of the one that changes less."""
    present = set(files)
    commits = [[p for p in block.split("\n") if p in present] for block in git("log", "-500", "--name-only", "--format=%x00").split("\0")]
    commits = [c for c in commits if 0 < len(c) <= 30]  # ignore bulk commits
    changes = Counter(p for c in commits for p in c)
    together = Counter(pair for c in commits for pair in combinations(sorted(c), 2))
    return changes, [(n, a, b) for (a, b), n in together.items() if n >= 2 and n / min(changes[a], changes[b]) >= 0.5]


def pattern(text):
    """An ownership pattern as a regular expression. A pattern with no slash matches at any depth; any
    other is anchored at the root. A folder, or a path with no wildcard at its end, takes everything under it."""
    anchored = "/" in text.rstrip("/")
    body = re.escape(text.strip("/")).replace(r"\*\*/", "(?:.*/)?").replace(r"\*\*", ".*").replace(r"\*", "[^/]*").replace(r"\?", "[^/]")
    return re.compile(("^" if anchored else "(^|.*/)") + body + ("$" if text.endswith("/*") else "(/.*)?$"))


def ownership():
    """The rules of the ownership file, or None when the repository has none."""
    for name in OWNER_FILES:
        if Path(name).is_file():
            rows = [line.split("#", 1)[0].split() for line in Path(name).read_text().splitlines()]
            return [(pattern(row[0]), [name.lower() for name in row[1:]]) for row in rows if row]  # hosts ignore case in names
    return None


def owners(path, rules):
    found = []
    for rule, names in rules or []:
        if rule.match(path):
            found = names  # the last matching pattern wins, as the hosts do it
    return found


def touched(config, files, ref):
    """(files the person committed to lately, files with work not yet committed). The second are read and
    never changed: a branch cannot carry an edit to a file whose work is still on the person's desk."""
    me = git("config", "user.email").strip()
    since, rest = f"{config['touched_days']} days ago", ["-F", f"--author={me}", "--name-only", "--format=", ref]
    # As a filter: plain --since stops at the first older commit, and history is not always in date order.
    log = subprocess.run(["git", "log", f"--since-as-filter={since}", *rest], capture_output=True, text=True)
    mine = (log.stdout if log.returncode == 0 else git("log", f"--since={since}", *rest)).splitlines() if me else []
    working = [line[3:].split(" -> ")[-1].strip('"') for line in git("status", "--porcelain").splitlines() if not line.startswith("??")]
    return sorted(set(mine) & set(files)), sorted(set(working) & set(files))


def neighbours(config, files, mine):
    """Copies first (strongest first), then files that change together with mine, then same-named definitions."""
    import build_index
    ties = {}
    for found in build_index.find_duplicates(build_index.update_index()[0], set(mine), 5, 0.6, 200):
        strength = (2, 0) if found["match"] == "same-name" else (0, -found["similarity"] * found["lines"])
        for place in found["locations"]:
            path = place.rsplit(":", 1)[0]
            ties[path] = min(ties.get(path, strength), strength)
    for n, a, b in co_changes(files)[1]:
        for path, other in ((a, b), (b, a)):
            if other in mine:
                ties[path] = min(ties.get(path, (1, -n)), (1, -n))
    near = [p for p in ties if p not in mine and p in set(files)]
    return sorted(near, key=lambda p: (ties[p], p))[:config["max_neighbours"]]


def combination_problems(config, rules):
    """Settings that cannot work together, each with what to set first. Needs no look at the files."""
    found = [f"profile `{config['profile']}` is now called `{RENAMED[config['profile']]}`: write profile: {RENAMED[config['profile']]}"]\
        if config["profile"] in RENAMED else []
    found += [f"{key} is `{config[key]}`; it takes one of: {', '.join(takes)}"
              for key, takes in (("profile", list(PROFILES)), ("vision", ["touched", "area", "all"]),
                                 ("action", ["report", "safe", "full"])) if config[key] not in takes and config[key] not in RENAMED]
    if config["vision"] == "area":
        if not config["scope"] and not (config["owner"] and rules):
            found.append("vision is `area` but neither `scope` (paths) nor `owner` (with an ownership file in the repository) "
                         "says where: set one first")
        if config["platform"] == "github" and not config["scope_name"]:
            found.append("an area on a shared tracker needs a `scope_name`, so that its state, ledger and questions stay "
                         "apart from other teams': set one first")
    return found


def resolve(config=None, ref="HEAD", near=True):
    """The scope of this run, as seen from `ref` (the base branch, when a work branch is being judged).
    `vision_set` and `reach_set` are sets of paths, or None for every file; `reaches(path)` also answers
    for a file that does not exist yet. `near=False` leaves an area's neighbours out, which needs no index."""
    config = config or load_config()
    files, rules = tracked(config, ref), ownership()
    out = {"profile": config["profile"], "vision": config["vision"], "action": config["action"], "platform": config["platform"],
           "scope_name": config["scope_name"], "touched": [], "neighbours": [], "problems": combination_problems(config, rules),
           "files": files, "rules": rules}
    ours = {name.lower() for name in config["owner"]}
    theirs = lambda path: bool(ours and owners(path, rules) and not ours & set(owners(path, rules)))  # noqa: E731
    if config["vision"] == "touched":
        committed, working = touched(config, files, ref)
        out["touched"] = sorted(set(committed + working))
        out["neighbours"] = neighbours(config, files, out["touched"]) if out["touched"] else []
        vision = set(out["touched"]) | set(out["neighbours"])
        inside = lambda path: path in committed or path not in files  # noqa: E731  (a new file is the run's own)
    elif config["vision"] == "area" and config["scope"]:
        inside = lambda path: any(path == e.rstrip("/") or path.startswith(e.rstrip("/") + "/") for e in config["scope"])  # noqa: E731
        vision = {p for p in files if inside(p)}
    elif config["vision"] == "area":
        inside = lambda path: bool(ours & set(owners(path, rules)))  # noqa: E731
        vision = {p for p in files if inside(p)}
    else:
        inside, vision = (lambda path: True), None
    if config["vision"] == "area" and not vision and not out["problems"]:
        out["problems"].append(f"the area has no file: `scope` is {config['scope']} and `owner` is {config['owner']}")
    elif config["vision"] == "area" and near:
        # Read what shares knowledge with the area (its copies, what changes with it), so a rule written on both
        # sides of a boundary is seen whole. Reach stays the area.
        out["neighbours"] = neighbours(config, files, sorted(vision))
        vision |= set(out["neighbours"])
    out["reaches"] = lambda path: inside(path) and not theirs(path)
    whole = vision is None and not (ours and rules)
    out.update(vision_set=vision, reach_set=None if whole else {p for p in files if out["reaches"](p)})
    if config["vision"] != "touched" and config["action"] != "report" and out["reach_set"] == set() and not out["problems"]:
        out["problems"].append(f"action is `{config['action']}` but there is no file in reach: every file in the vision belongs to "
                               f"someone other than {config['owner']}. Set `action` to report, or correct `scope` or `owner`")
    return out


def refuse_unusable(scope):
    if scope["problems"]:
        print("\n".join(scope["problems"]), file=sys.stderr)
        sys.exit(2)


def in_vision(path, scope):
    return scope["vision_set"] is None or path in scope["vision_set"]


def named(path, rules):
    """The owners of a file, for a message."""
    return ", ".join(owners(path, rules)) or "no owner named"


def show(scope):
    listed = lambda files: "all" if files is None else sorted(files)  # noqa: E731
    return {**{k: scope[k] for k in ("profile", "vision", "action", "platform", "scope_name", "touched", "neighbours")},
            "vision_files": listed(scope["vision_set"]), "reach_files": listed(scope["reach_set"])}


def check(branch, base):
    """Judged from the base branch: what the work branch itself commits must not widen what it may change."""
    here = git("rev-parse", "--abbrev-ref", "HEAD").strip()
    base = base or here
    if base == branch:
        print(f"{branch} is checked out, so there is nothing to compare it with: pass --base <the branch it was cut from>", file=sys.stderr)
        sys.exit(2)
    diff = subprocess.run(["git", "diff", "--name-only", "--no-renames", f"{base}...{branch}"], capture_output=True, text=True)
    if diff.returncode != 0:  # an unknown branch is not a branch that changes nothing
        print(f"cannot compare {branch} with {base}: {(diff.stderr.strip().splitlines() or ['git diff failed'])[0]}", file=sys.stderr)
        sys.exit(2)
    scope = resolve(ref=base)
    refuse_unusable(scope)
    changed = diff.stdout.splitlines()
    beside = lambda lock: any(Path(p).parent == Path(lock).parent and scope["reaches"](p) for p in changed if p != lock)  # noqa: E731
    outside = [p for p in changed if not scope["reaches"](p) and not (Path(p).name in LOCKS and beside(p))]
    if outside:
        sys.exit(f"{branch} changes files outside the reach of this run: "
                 f"{'; '.join(f'{p} ({named(p, scope['rules'])})' for p in outside)}. "
                 "Take those changes out; a finding that needs them belongs to their owner.")
    print(json.dumps({"branch": branch, "base": base, "changed": len(changed), "outside": outside}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command")
    p = sub.add_parser("check")
    p.add_argument("branch")
    p.add_argument("--base", help="the branch it was cut from; the checked-out branch when left out")
    sub.add_parser("owners").add_argument("files", nargs="+")
    args = parser.parse_args()
    if args.command == "owners":
        rules = ownership()
        print(json.dumps({"ownership_file": rules is not None, "owners": {f: owners(f, rules) for f in args.files}}, indent=2))
        return
    if args.command == "check":
        check(args.branch, args.base)
    else:
        scope = resolve()
        refuse_unusable(scope)
        print(json.dumps(show(scope), indent=2))


if __name__ == "__main__":
    main()
