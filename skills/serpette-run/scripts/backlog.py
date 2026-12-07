#!/usr/bin/env python3
"""What earlier runs left behind, and what this run should work on. No model involved.

  backlog.py                    close what a person merged, then print the state of the tracker
  backlog.py take --run-type T  also promote ledger items into hypothesis issues to fill the
                                run's slots, and print the work list the orchestrator follows

The same rules on the local tracker and on GitHub; tracker.py reads and writes whichever the
config names. Run from the root of the target repository, on the base branch.

Slots per run: `max_deep_dives`, or `quiet_day_backlog` on a backlog run. They are filled in
a fixed order: findings an earlier run left part-way (furthest along first), then hypotheses
triage opened this run, then the ledger queue from the top. Nothing is taken while an issue
is blocked or `max_open_pulls` branches are waiting for a person to merge, and a queue item
that touches a file an unmerged branch changes waits for that branch.
"""
import argparse
import datetime as dt
import json
import re
import sys

from serpette_config import load_config, slots as cap
from tracker import TrackerError, git, step_of, tracker

STAGES = [("serpette:verified", None), ("serpette:in-progress", "verify"), ("serpette:specified", "execute"),
          ("serpette:planned", "specify"), ("serpette:confirmed", "plan"), ("serpette:hypothesis", "investigate")]
PATH_TOKEN = re.compile(r"[\w.-]+(?:/[\w.-]+)*\.[A-Za-z]\w*")
QUEUE_HEADING = re.compile(r"queue|beyond the cap", re.I)


def files_in(text, tracked):
    """Tracked files a text names, by full path or by a unique ending such as `app/units.py`."""
    found = set()
    for token in set(PATH_TOKEN.findall(text)):
        matches = [t for t in tracked if t == token or t.endswith("/" + token)]
        if len(matches) == 1:
            found.add(matches[0])
    return found


def queue(ledgers):
    """Numbered items under the ledger's queue heading, in order, minus those already promoted."""
    items = []
    for ledger in ledgers:
        for section in re.split(r"(?m)^(?=## )", ledger["body"]):
            if not QUEUE_HEADING.search(section.split("\n", 1)[0]):
                continue
            for match in re.finditer(r"(?ms)^(\d+)\. (.*?)(?=^\d+\. |^## |\Z)", section):
                text = match.group(2).strip()
                if text.startswith("Promoted to issue"):
                    continue
                bold = re.match(r"\*\*(.+?)\*\*", text)
                title = (bold.group(1) if bold else text.split(". ")[0]).strip(" .")[:90]
                items.append({"ledger": ledger, "number": match.group(1), "title": title, "text": text,
                              "raw": match.group(0)})
    return items


def number_key(ident):
    return (0, int(ident)) if str(ident).isdigit() else (1, str(ident))


def survey(write):
    cfg = load_config()
    where = tracker(cfg)
    base = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    tracked = git("ls-files").stdout.split()
    issues, pulls = where.issues(), where.pulls(base)
    out = {"base": base, "merged_now": [], "waiting_for_merge": [], "declined": [], "branch_missing": []}

    busy = {}  # file -> unmerged branch that changes it
    for pull in pulls:
        branch, number = pull.get("branch", ""), pull["issue"]
        if pull["status"] == "missing":
            out["branch_missing"].append({"issue": number, "branch": branch})
        elif pull["status"] == "merged" and pull["fresh"]:
            out["merged_now"].append({"issue": number, "branch": branch})
            if write:
                where.mark_merged(pull)
                for issue in issues:
                    if issue.get("state") == "open" and number in (issue.get("id"), step_of(issue)):
                        where.close(issue, f"{branch} is merged into {pull.get('base') or base}. Closed.")
        elif pull["status"] == "open":
            changed = pull["files"]
            busy.update({f: branch for f in changed if not f.endswith(".md")})  # docs are docs-sync's, and merge easily
            out["waiting_for_merge"].append({"issue": number, "branch": branch, "files": changed})
        elif pull["status"] == "declined":
            out["declined"].append({"issue": number, "branch": branch})
    busy = {**where.held_by_others(), **busy}
    # A pull that names no issue says nothing about any issue: "" would match every issue without a parent.
    named = lambda *statuses: {p["issue"] for p in pulls if p["issue"] and (not statuses or p["status"] in statuses)}  # noqa: E731
    has_pull, done = named(), named("merged")
    # A person closed the pull without merging, or merged it somewhere else, and no other pull took its place:
    # theirs to decide, not a run's.
    declined = named("declined", "elsewhere") - named("open", "merged")
    out["declined"] = [d for d in out["declined"] if d["issue"] in declined]

    opened = [i for i in issues if i.get("state") == "open" and i.get("id") not in done
              and step_of(i) not in done]
    label = lambda name: [{"issue": i["id"], "title": i.get("title", "")} for i in opened if name in i["labels"]]  # noqa: E731
    out["blocked"], out["waiting_for_person"] = label("serpette:blocked"), label("serpette:needs-human")
    out["outside_reach"] = label("serpette:outside-reach")  # confirmed, but part of it is someone else's code
    out["rejected"] = [{"issue": i["id"], "title": i.get("title", "")} for i in issues if "serpette:rejected" in i["labels"]]

    resume = []
    for issue in opened:
        if set(issue["labels"]) & {"serpette:blocked", "serpette:needs-human", "serpette:outside-reach", "serpette:ledger", "serpette:rejected"}:
            continue
        if declined & {issue["id"], issue.get("parent")}:
            continue
        phase = next((p for l, p in STAGES if l in issue["labels"]), None)
        if phase == "plan" and issue.get("parent"):
            phase = "specify"  # split off by the planner from a finding that waits for a person: its plan exists
        if phase == "execute" and issue["id"] in has_pull:
            phase = "verify"
        if phase and not where.reviewed(issue["id"]):
            resume.append({"issue": issue["id"], "title": issue.get("title", ""), "start_at": phase})
    order = [p for _, p in STAGES]
    out["in_flight"] = sorted(resume, key=lambda r: (order.index(r["start_at"]), number_key(r["issue"])))

    ledgers = [i for i in opened if "serpette:ledger" in i["labels"]]
    out["ledger"] = [l["id"] for l in ledgers]
    out["queue"], out["queue_waiting_on_branch"], entries = [], [], []
    for item in queue(ledgers):
        clash = sorted({busy[f] for f in files_in(item["text"], tracked) if f in busy})
        if clash:
            out["queue_waiting_on_branch"].append({"item": item["number"], "title": item["title"], "branch": clash})
        else:
            out["queue"].append({"item": item["number"], "title": item["title"]})
            entries.append(item)
    out["problems"] = [f"{len(ledgers)} open ledger issues ({', '.join(out['ledger'])}): merge them into {out['ledger'][0]}"] \
        if len(ledgers) > 1 else []
    out["problems"] += where.problems
    if ledgers and not out["queue"] and not out["queue_waiting_on_branch"] and not any(
            QUEUE_HEADING.search(l) for ledger in ledgers for l in ledger["body"].splitlines() if l.startswith("## ")):
        out["problems"].append(f"ledger {out['ledger'][0]} has no `## Queue` section with numbered items")

    if out["blocked"]:
        out["stopped"] = "an issue is blocked: no new work until it is cleared"
    elif len(out["waiting_for_merge"]) >= cfg["max_open_pulls"]:
        out["stopped"] = f"{len(out['waiting_for_merge'])} branches wait for a person to merge (max_open_pulls)"
    out["available"] = 0 if "stopped" in out else len(out["in_flight"]) + len(out["queue"])
    return out, cfg, where, entries


def take(out, cfg, where, entries, run_type):
    limit = cfg["quiet_day_backlog"] if run_type == "backlog" else cfg["max_deep_dives"]
    if "stopped" in out:
        limit = 0
    slots = cap(limit)
    work = out["in_flight"][:slots]
    today = dt.date.today().isoformat()
    for item in entries[:max(slots - len(work), 0)]:
        ledger = item["ledger"]
        ident = where.open_issue(item["title"], f"{item['text']}\n\nPromoted from ledger issue {ledger['id']}, "
                                                f"queue item {item['number']}, on {today}.")
        where.replace_in_body(ledger, item["raw"],
                              f"{item['number']}. Promoted to issue {ident} on {today}: {item['title']}\n\n")
        work.append({"issue": ident, "title": item["title"], "start_at": "investigate"})
    out["queue"] = out["queue"][max(slots - len(out["in_flight"][:slots]), 0):]
    out.update(run_type=run_type, slots=limit, work=work)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", choices=["take"])
    parser.add_argument("--run-type", choices=["backlog", "incremental", "full"])
    args = parser.parse_args()
    if args.command == "take" and not args.run_type:
        parser.error("take needs --run-type")
    try:
        out, cfg, where, entries = survey(write=True)
        if args.command == "take":
            take(out, cfg, where, entries, args.run_type)
    except TrackerError as problem:
        sys.exit(f"backlog.py: {problem}")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
