#!/usr/bin/env python3
"""Measure how often a description makes an agent start the serpette-run skill. Uses a model: it costs money.

  trigger.py REPO [--description TEXT | --description-file FILE] [--runs 3] [--model sonnet]
             [--set tune|held|all] [--jobs 6] [--out FILE]

REPO is a repository to ask the questions in (python evals/make_fixture_repo.py /tmp/shelfview).
Each request in trigger_set.json is sent --runs times to headless Claude Code with a copy of this
plugin loaded, and nothing else of serpette. With --description the copy's serpette-run
description is replaced by that text first, so candidates can be compared without editing the skill.
A request counts as triggered when the agent calls the Skill tool for a serpette skill within its
first three turns. Nothing is changed in REPO: headless mode grants no permission to edit.

Prints, per set: the rate on requests that should trigger, the rate on those that should not, and
the lowest and highest rate over the runs, which is the spread. Judge a description by the held
set and the spread, not by its best run.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUESTS = json.loads((Path(__file__).parent / "trigger_set.json").read_text())["requests"]
MAX_DESCRIPTION = 1024  # the Agent Skills specification's limit for a description


def plugin_copy(folder, description):
    for part in (".claude-plugin", "skills", "agents"):
        shutil.copytree(ROOT / part, Path(folder) / part, ignore=shutil.ignore_patterns("__pycache__"))
    if description:
        skill = Path(folder) / "skills/serpette-run/SKILL.md"
        skill.write_text(re.sub(r"(?m)^description: .*$", lambda _: f"description: {json.dumps(description)}", skill.read_text(), count=1))
    return folder


def ask(repo, plugin, model, text):
    """(triggered, dollars) for one request."""
    done = subprocess.run(["claude", "-p", text, "--model", model, "--max-turns", "3", "--plugin-dir", plugin,
                           "--output-format", "stream-json", "--verbose"],
                          cwd=repo, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=600)
    triggered, cost = False, None
    for line in done.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "assistant":
            for block in event["message"]["content"]:
                if block.get("type") == "tool_use" and block["name"] == "Skill" and "serpette" in str(block["input"].get("skill", "")):
                    triggered = True
        elif event.get("type") == "result":
            cost = event.get("total_cost_usd")
    if cost is None:
        raise RuntimeError(f"no result for `{text[:40]}`: {done.stderr.strip()[:200]}")
    return triggered, cost


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repo")
    parser.add_argument("--description")
    parser.add_argument("--description-file")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--model", default="sonnet")
    parser.add_argument("--set", choices=["tune", "held", "all"], default="all")
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--out", help="write every answer to this file as JSON")
    args = parser.parse_args()
    description = Path(args.description_file).read_text().strip() if args.description_file else args.description
    if description and len(description) > MAX_DESCRIPTION:
        sys.exit(f"the description is {len(description)} characters; the limit is {MAX_DESCRIPTION}")
    requests = [r for r in REQUESTS if args.set in ("all", r["set"])]
    with tempfile.TemporaryDirectory() as folder:
        plugin = plugin_copy(folder, description)
        jobs = [(r, run) for run in range(args.runs) for r in requests]
        with ThreadPoolExecutor(args.jobs) as pool:
            answers = list(pool.map(lambda job: ask(args.repo, plugin, args.model, job[0]["text"]), jobs))
    rows = [{"id": r["id"], "set": r["set"], "should": r["should"], "run": run, "triggered": hit, "usd": cost}
            for (r, run), (hit, cost) in zip(jobs, answers)]
    report = {"model": args.model, "runs": args.runs, "usd": round(sum(row["usd"] for row in rows), 2), "sets": {}}
    for name in sorted({r["set"] for r in requests}):
        for should in (True, False):
            mine = [row for row in rows if row["set"] == name and row["should"] is should]
            per_run = [sum(row["triggered"] for row in mine if row["run"] == run) for run in range(args.runs)]
            size = len(mine) // args.runs
            report["sets"].setdefault(name, {})["should_trigger" if should else "should_not"] = {
                "requests": size, "triggered": f"{sum(per_run)} of {len(mine)}",
                "per_run_low_high": [min(per_run), max(per_run)],
                "never" if should else "ever": sorted({row["id"] for row in mine} - {row["id"] for row in mine if row["triggered"]}) if should
                else sorted({row["id"] for row in mine if row["triggered"]})}
    if args.out:
        Path(args.out).write_text(json.dumps({"description": description or "(the skill's own)", "report": report, "rows": rows}, indent=1) + "\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
