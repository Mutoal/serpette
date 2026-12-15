#!/usr/bin/env python3
"""What earlier runs left behind, and what this run should work on. No model involved.

  backlog.py                    close what a person merged, then print the state of the tracker
  backlog.py take --run-type T [--all]
                                also fill the run's slots and print the work list the
                                orchestrator follows. Opens no issue.
  backlog.py resolve --item N --verdict confirmed --evidence FILE [--title T] [--needs-human]
  backlog.py resolve --item N --verdict rejected --reason "one line"
                                record what the investigation of a queue item found
  backlog.py review --issue N --verdict pass|fail --evidence FILE
                                record the verifier's verdict: the review, and the label

The same rules on the local tracker and on GitHub; tracker.py reads and writes whichever the
config names. Run from the root of the target repository, on the base branch.

Slots per run: `max_deep_dives`, or `quiet_day_backlog` on a backlog run. They are filled in
a fixed order: findings an earlier run left part-way (furthest along first), then the ledger
queue from the top, where triage puts this run's candidates. A fast-lane group left part-way
is on the work list and uses no slot: the fast lane is not counted against the cap. Nothing is
taken while an issue is blocked or `max_open_pulls` branches are waiting for a person to merge,
and a queue item that touches a file an unmerged branch changes waits for that branch.

A confirmed finding is one issue, and nothing else is. A queue item is investigated from the
ledger. `resolve` opens an issue only for a finding the investigation confirmed; a rejected one
moves to the ledger's `## Rejected` section as one line with its signals, the reason and the
date, so it is not raised again and nobody has to close anything. One run on a large
application opened 73 issues from its queue and closed 67 of them as rejected within minutes.

The cap is kept here, not by the caller. `take` writes the items it handed out to
.serpette/taken.json, `resolve` refuses any other item, and a second `take` in the same run
counts what the first one already resolved and keeps what it handed out and nobody has resolved
yet. The file belongs to one run: change_budget.py removes it when a run starts and when one is
recorded, so a run that was cut short leaves the next one its slots. `resolve` takes a lock, so
investigators that finish together record their verdicts one after the other. `--all` is for a
person who asks for the whole queue: the work list then says how many investigations that is,
before any starts.

`review` is how a verifier's verdict is recorded on either tracker: the review itself (a file
under .serpette/reviews/ on the local tracker, a pull request review on GitHub) and the label,
`serpette:verified` or `serpette:blocked`. A change with no recorded verdict is verified again
by the next run.

A title must be something a person can read: at least three words, and not the scan's own
wording ("same-name match", "similarity"). `resolve` refuses any other title and leaves the
item in the ledger; pass a better one with --title.
"""
import argparse
import contextlib
import datetime as dt
import json
import re
import sys
from pathlib import Path

from serpette_config import load_config, slots as cap
from tracker import TrackerError, git, step_of, tracker

STAGES = [("serpette:verified", None), ("serpette:in-progress", "verify"), ("serpette:specified", "execute"),
          ("serpette:planned", "specify"), ("serpette:confirmed", "plan"), ("serpette:hypothesis", "investigate")]
PATH_TOKEN = re.compile(r"[\w.-]+(?:/[\w.-]+)*\.[A-Za-z]\w*")
QUEUE_HEADING = re.compile(r"queue|beyond the cap", re.I)
TAKEN = Path(".serpette/taken.json")
SCAN_WORDING = re.compile(r"same-name match|similarity", re.I)


def unreadable(title):
    """Why a person could not read this as the title of a finding, or None."""
    if SCAN_WORDING.search(title):
        return "it is the scan's wording, not a description"
    if len([word for word in title.split() if re.search(r"[A-Za-z]{2}", word)]) < 3:
        return "it is a bare name, path, address or code, not a sentence (fewer than three words)"
    return None


def rejected_in(ledgers):
    """The findings recorded under a ledger's `## Rejected` heading, one per bullet."""
    found = []
    for ledger in ledgers:
        for section in re.split(r"(?m)^(?=## )", ledger["body"]):
            if section.split("\n", 1)[0].strip().lower() == "## rejected":
                for match in re.finditer(r"(?m)^- (.+)$", section):
                    bold = re.match(r"\*\*(.+?)\*\*", match.group(1))
                    found.append({"ledger": ledger["id"], "title": bold.group(1) if bold else match.group(1)[:90]})
    return found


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
                    continue  # written by an earlier version, which opened an issue for every item it took
                bold = re.match(r"\*\*(.+?)\*\*", text)
                title = (bold.group(1) if bold else text.split(". ")[0]).strip(" .")[:90]
                items.append({"ledger": ledger, "number": match.group(1), "title": title, "text": text,
                              "raw": match.group(0)})
    return items


def number_key(ident):
    return (0, int(ident)) if str(ident).isdigit() else (1, str(ident))


def asked_about(where):
    """Ids of the findings some question on the list names, or None when the list cannot be read."""
    import questions
    try:
        asked = {finding for q in questions.load() for finding in q["findings"]}
        published = where.questions() if hasattr(where, "questions") else None
        if published:
            asked |= {finding for q in questions.parse(published[0]) for finding in q["findings"]}
        return asked
    except (SystemExit, Exception):  # a malformed list is the question script's to report, not a reason to plan again
        return None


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
    out["confirmed_not_planned"] = []  # filled below
    out["outside_reach"] = label("serpette:outside-reach")  # confirmed, but part of it is someone else's code
    # Rejected findings live in the ledger. Issues an earlier version closed as rejected still count.
    out["rejected"] = [{"issue": i["id"], "title": i.get("title", "")} for i in issues if "serpette:rejected" in i["labels"]]

    # A finding that waits for a person, has no plan yet and has put no question to anyone waits for nothing:
    # a run whose `ask` phase did not reach them leaves them so. They are planned first, which is where the question gets asked.
    asked = asked_about(where)
    parents = {i.get("parent") for i in issues}
    unasked = set() if asked is None else {
        i["id"] for i in opened if {"serpette:confirmed", "serpette:needs-human"} <= set(i["labels"])
        and not set(i["labels"]) & {"serpette:blocked", "serpette:outside-reach", "serpette:specified", "serpette:planned"}
        and not i.get("parent") and i["id"] not in asked and i["id"] not in parents}
    out["waiting_for_person"] = [w for w in out["waiting_for_person"] if w["issue"] not in unasked]

    resume = []
    for issue in opened:
        if issue["id"] in unasked and cfg["action"] == "full" and not declined & {issue["id"]}:
            resume.append({"issue": issue["id"], "title": issue.get("title", ""), "start_at": "plan"})
            continue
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
            resume.append({"issue": issue["id"], "title": issue.get("title", ""), "start_at": phase,
                           **({"fast_lane": True} if "serpette:fast-lane" in issue["labels"] else {})})
    out["confirmed_not_planned"] = [{"issue": i["id"], "title": i.get("title", "")} for i in opened if i["id"] in unasked]
    order = [p for _, p in STAGES]
    out["in_flight"] = sorted(resume, key=lambda r: (order.index(r["start_at"]), number_key(r["issue"])))

    ledgers = [i for i in opened if "serpette:ledger" in i["labels"]]
    out["ledger"] = [l["id"] for l in ledgers]
    out["rejected"] += rejected_in(ledgers)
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


def taken_now():
    return json.loads(TAKEN.read_text()) if TAKEN.exists() else {"items": [], "resolved": []}


def take(out, cfg, where, entries, run_type, everything=False):
    limit = "all" if everything else cfg["quiet_day_backlog"] if run_type == "backlog" else cfg["max_deep_dives"]
    if "stopped" in out:
        limit = 0
    before = taken_now()
    born = {r[2] for r in before["resolved"] if len(r) > 2 and r[2]}  # the issues this run's own verdicts opened
    # No slot for a fast-lane group, which has a lane of its own, nor for a finding this run confirmed: its
    # slot was counted when it was investigated.
    free = [] if "stopped" in out else [r for r in out["in_flight"] if r.get("fast_lane") or r["issue"] in born]
    rest = [r for r in out["in_flight"] if r not in free]
    # Handed out earlier in this run and not resolved yet: still this run's, and still using its slot.
    held = [e for e in entries if [e["ledger"]["id"], e["number"]] in before["items"]]
    slots = max(cap(limit) - len(before["resolved"]) - len(held), 0)  # what this run already investigated counts
    work = free + rest[:slots]
    new = held + [e for e in entries if e not in held][:max(slots - len(rest[:slots]), 0)]
    for item in new:
        work.append({"item": item["number"], "ledger": item["ledger"]["id"], "title": item["title"],
                     "text": item["text"], "start_at": "investigate"})
    out["queue"] = [q for q, e in zip(out["queue"], entries) if e not in new]
    investigations = sum(w["start_at"] == "investigate" for w in work)
    out.update(run_type=run_type, slots=limit, work=work, investigations=investigations)
    if limit == "all":
        out["note"] = (f"the cap is lifted: {investigations} investigations will start, each a paid model run. "
                       "Say this number before starting.")
    TAKEN.parent.mkdir(exist_ok=True)
    TAKEN.write_text(json.dumps({"date": dt.date.today().isoformat(), "slots": limit, "resolved": before["resolved"],
                                 "items": [[w["ledger"], w["item"]] for w in work if "item" in w]}) + "\n")


def kind_line(signals):
    """`Kind: <kind>` for the scoreboard, from this run's signals; nothing when they cannot be read.
    Two copies of a rule that disagree outrank the rest, then copies that agree."""
    try:
        kinds = {s["kind"] for s in json.loads(Path(".serpette/signals.json").read_text()) if s["id"] in signals}
    except (OSError, ValueError):
        return ""
    order = ["knowledge-drift", "knowledge-duplicate"] + sorted(kinds)
    return f"Kind: {next(k for k in order if k in kinds)}\n\n" if kinds else ""


def resolve(args):
    """Record the verdict on one queue item this run took: an issue when confirmed, a ledger line when rejected."""
    refuse = lambda message: sys.exit(f"backlog.py resolve: {message} Nothing was written.")  # noqa: E731
    cfg, taken = load_config(), taken_now()
    where = tracker(cfg)
    ledgers = [i for i in where.issues() if i.get("state") == "open" and "serpette:ledger" in i["labels"]]
    mine = [i for i in queue(ledgers) if i["number"] == str(args.item) and [i["ledger"]["id"], i["number"]] in taken["items"]]
    if not mine:
        refuse(f"queue item {args.item} is not on this run's work list (`backlog.py take` prints it). "
               "The list is the cap on what one run investigates.")
    item, today = mine[0], dt.date.today().isoformat()
    ledger, signals = item["ledger"], sorted(set(re.findall(r"S-[0-9a-f]{8}", item["text"])))
    if args.verdict == "confirmed":
        title = " ".join((args.title or item["title"]).split())
        why = unreadable(title)
        if why:
            refuse(f"the title `{title}` cannot be used: {why}. Give one a person can read with --title, "
                   "naming what is duplicated or dead and where. The item stays in the ledger.")
        if not args.evidence:
            refuse("a confirmed finding needs --evidence FILE: what was checked and what the single source of truth should be.")
        evidence = Path(args.evidence).read_text().strip()
        ident = where.open_issue(title, f"{kind_line(signals)}{item['text']}\n\n## Investigation\n\n{evidence}\n\nConfirmed from ledger issue "
                                        f"{ledger['id']}, queue item {item['number']}, on {today}.",
                                 ["serpette:confirmed"] + (["serpette:needs-human"] if args.needs_human else []))
        body = ledger["body"].replace(item["raw"], f"{item['number']}. Promoted to issue {ident} on {today}: {title}\n\n", 1)
        result = {"item": item["number"], "verdict": "confirmed", "issue": ident, "title": title}
    else:
        reason = " ".join((args.reason or "").split()).rstrip(".")
        if not reason:
            refuse("a rejected finding needs --reason: one line saying why, so nobody raises it again.")
        line = f"- **{item['title']}**{' (' + ', '.join(signals) + ')' if signals else ''}: {reason}. Rejected on {today}.\n"
        body = ledger["body"].replace(item["raw"], "", 1)
        sections = re.split(r"(?m)^(?=## )", body)
        at = next((n for n, s in enumerate(sections) if s.split("\n", 1)[0].strip().lower() == "## rejected"), None)
        if at is None:
            body = body.rstrip("\n") + "\n\n## Rejected\n\n" + line
        else:
            sections[at] = sections[at].rstrip("\n") + "\n" + line + ("\n" if at < len(sections) - 1 else "")
            body = "".join(sections)
        result = {"item": item["number"], "verdict": "rejected", "ledger": ledger["id"], "title": item["title"]}
    where.replace_in_body(ledger, ledger["body"], body)
    taken["resolved"].append([ledger["id"], item["number"], result.get("issue", "")])
    TAKEN.write_text(json.dumps(taken) + "\n")
    print(json.dumps(result))


def review(args):
    """Record the verifier's verdict on one issue's change, where this run's tracker keeps reviews."""
    refuse = lambda message: sys.exit(f"backlog.py review: {message} Nothing was written.")  # noqa: E731
    where = tracker(load_config())
    issue = next((i for i in where.issues() if i.get("state") == "open" and number_key(i.get("id", "")) == number_key(args.item)), None)
    if issue is None:
        refuse(f"there is no open issue {args.item}.")
    if not args.evidence:
        refuse("a verdict needs --evidence FILE: pass or fail for each check, with the numbers.")
    where.review(issue, args.verdict == "pass", Path(args.evidence).read_text())
    print(json.dumps({"issue": issue["id"], "verdict": args.verdict,
                      "label": "serpette:verified" if args.verdict == "pass" else "serpette:blocked"}))


@contextlib.contextmanager
def one_at_a_time():
    """Investigators finish at the same moment, and each verdict rewrites the ledger and taken.json whole:
    without a turn each, the later one writes back a copy that lacks the earlier one's change."""
    TAKEN.parent.mkdir(exist_ok=True)
    with open(TAKEN.parent / "resolve.lock", "w") as handle:
        try:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
        except ImportError:  # no such lock on this system: one verdict at a time is then the caller's to keep
            pass
        yield


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", choices=["take", "resolve", "review"])
    parser.add_argument("--run-type", choices=["backlog", "incremental", "full"])
    parser.add_argument("--all", action="store_true", help="take: a person asked for the whole queue; lifts the cap for this run")
    parser.add_argument("--item", "--issue", help="resolve: the queue item's number, from the work list; review: the issue's number")
    parser.add_argument("--verdict", choices=["confirmed", "rejected", "pass", "fail"])
    parser.add_argument("--title", help="resolve: a title for the issue, when the queue item's own cannot be used")
    parser.add_argument("--evidence", metavar="FILE", help="resolve: what the investigation found, for a confirmed finding; "
                                                           "review: the verifier's table of checks")
    parser.add_argument("--reason", help="resolve: one line, for a rejected finding")
    parser.add_argument("--needs-human", action="store_true", help="resolve: the fix would change behaviour, so a person decides")
    args = parser.parse_args()
    if args.command == "take" and not args.run_type:
        parser.error("take needs --run-type")
    if args.command == "resolve" and not (args.item and args.verdict in ("confirmed", "rejected")):
        parser.error("resolve needs --item and --verdict confirmed or rejected")
    if args.command == "review" and not (args.item and args.verdict in ("pass", "fail")):
        parser.error("review needs --issue and --verdict pass or fail")
    try:
        if args.command == "review":
            return review(args)
        if args.command == "resolve":
            with one_at_a_time():
                return resolve(args)
        out, cfg, where, entries = survey(write=True)
        if args.command == "take":
            take(out, cfg, where, entries, args.run_type, args.all)
    except TrackerError as problem:
        sys.exit(f"backlog.py: {problem}")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
