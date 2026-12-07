#!/usr/bin/env python3
"""The workflow templates must be able to reach every script they run.

One once downloaded a single script on its own; that script imports a neighbour, so the job failed
before any model call. Scripts are taken as a whole folder, and every one named must exist.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "serpette-run" / "scripts"
# What each template cannot do its job without, and why.
NEEDS = {
    "serpette.yml": (["run_state.py\" restore", "run_state.py\" save", "GH_TOKEN"],
                     "day two on GitHub needs saved state and the gh CLI signed in"),
    "serpette-close.yml": (["backlog.py", "GH_TOKEN", "issues: write", "github.base_ref", "startsWith(github.head_ref, 'serpette/')"],
                           "closing a finding at merge time needs the backlog script on the base branch, for serpette's pull requests only"),
}
problems, count = [], 0
templates = sorted((ROOT / "templates").glob("*.yml"))
for missing in sorted(set(NEEDS) - {t.name for t in templates}):
    problems.append(f"templates/{missing} is missing")
for template in templates:
    text, found = template.read_text(), []
    found += [f"fetches a single file: {url}" for url in re.findall(r"\S*raw\.githubusercontent\.com\S*", text)]
    named = sorted(set(re.findall(r"([\w-]+\.py)\b", text)))
    count += len(named)
    found += [f"runs {name}, which is not in {SCRIPTS.relative_to(ROOT)}" for name in named if not (SCRIPTS / name).exists()]
    if "skills/serpette-run/scripts" not in text:
        found.append("does not take the scripts from skills/serpette-run/scripts")
    needed, why = NEEDS.get(template.name, ([], ""))
    found += [f"lacks `{need}`: {why}" for need in needed if need not in text]
    problems += [f"templates/{template.name} {p}" for p in found]
print("\n".join(problems) or f"{len(templates)} templates, {count} scripts named, all reachable")
sys.exit(1 if problems else 0)
