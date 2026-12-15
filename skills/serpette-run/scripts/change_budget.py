#!/usr/bin/env python3
"""Decide the run type for a serpette pass without any model call.

Run from the root of the target repository. Prints one of: skip, backlog, incremental, full
and writes the list of changed files to .serpette/changed_files.txt. `backlog` replaces
`skip` when `quiet_day_backlog` is above zero and backlog.py finds earlier findings to work on.
After a finished run, call it again with --record backlog|incremental|full.

Reads .serpette/state.json (created if missing) and .serpette/config.yaml (optional).
"""
import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

from scope import in_vision, refuse_unusable, resolve
from serpette_config import ignored, load_config, require_setup
from tracker import TrackerError, Unsupported, tracker

STATE_DIR = Path(".serpette")
STATE = STATE_DIR / "state.json"


def git(*args, check=True):
    return subprocess.run(["git", *args], check=check, capture_output=True, text=True)


def keep_working_files_out_of_commits():
    """serpette's working files are not the team's code. Committed to the base branch they reach
    every pull request; only the config is the team's to commit."""
    exclude = Path(git("rev-parse", "--git-path", "info/exclude").stdout.strip())
    have = exclude.read_text() if exclude.exists() else ""
    if not {".serpette/", ".serpette/*"} & {line.strip() for line in have.splitlines()}:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        exclude.write_text(have + ("" if have.endswith("\n") or not have else "\n") + ".serpette/*\n!.serpette/config.yaml\n")


def own_merged_lines(cfg, since):
    """Lines that came from serpette/ branches merged since the last run. A tracker that cannot be
    read counts as none: one paid run too many is the safe side."""
    try:
        return tracker(cfg).own_merged_lines(since)
    except TrackerError as problem:
        print(f"own merged lines not left out: {problem}", file=sys.stderr)
        return 0


def backlog_waiting(cfg):
    """Close what a person merged, count earlier findings ready to be worked, and say so even on a skip."""
    import backlog
    try:
        available = backlog.survey(write=True)[0]["available"]
    except Unsupported:
        return False
    except TrackerError as problem:  # a quiet day decided without the tracker would be a guess
        sys.exit(f"change_budget.py: {problem}")
    print(f"backlog_available={available} quiet_day_backlog={cfg['quiet_day_backlog']}", file=sys.stderr)
    return available > 0 and cfg["quiet_day_backlog"] > 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--full", action="store_true", help="force a full run")
    parser.add_argument("--record", choices=["backlog", "incremental", "full"],
                        help="after a finished run: save it to state so the next run starts from here")
    args = parser.parse_args()

    require_setup()  # before anything is recorded or paid for
    cfg = load_config()
    scope = resolve(cfg)
    refuse_unusable(scope)  # settings that cannot work together: say so before anything is paid for
    keep_working_files_out_of_commits()
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    head = git("rev-parse", "HEAD").stdout.strip()
    branch = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if branch.startswith("serpette/"):
        sys.exit(f"on {branch}: check out the base branch first, a run is decided and recorded there")
    today = dt.date.today()

    if args.record:
        state.update(last_run_date=today.isoformat(), last_run_type=args.record, last_run_action=cfg["action"])
        state.setdefault("first_run_date", today.isoformat())  # the scoreboard's "Since"
        if args.record != "backlog":  # a backlog run scanned nothing, so the changes still carry over
            state["last_run_commit"] = head
            state.pop("carried_over", None)
        if args.record == "full":
            state["last_full_run_date"] = today.isoformat()
        STATE_DIR.mkdir(exist_ok=True)
        STATE.write_text(json.dumps(state, indent=2) + "\n")
        (STATE_DIR / "taken.json").unlink(missing_ok=True)  # the run is over: the next one gets its own slots
        print(f"recorded {args.record} run at {head[:7]}")
        return

    STATE_DIR.mkdir(exist_ok=True)
    # When this run began: log_cost.py harness counts the harness's calls from here.
    (STATE_DIR / "run_started").write_text(dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z") + "\n")
    # A run that was cut short never recorded itself: what it took must not count against this run's slots.
    (STATE_DIR / "taken.json").unlink(missing_ok=True)
    last_commit = state.get("last_run_commit")
    last_full = state.get("last_full_run_date")
    # The last run only reported and this one may change code: do it now, in full. Waiting for the
    # code to move would leave a person who has just turned changes on with a run that does nothing.
    widened = state.get("last_run_action") == "report" and cfg["action"] != "report"
    if widened:
        print(f"action was report at the last run and is {cfg['action']} now: a full run", file=sys.stderr)
    full_due = (
        args.full
        or widened
        or not last_commit
        or not last_full
        or (today - dt.date.fromisoformat(last_full)).days >= cfg["full_run_every_days"]
    )

    STATE_DIR.mkdir(exist_ok=True)
    if cfg["vision"] == "touched" and not scope["touched"]:
        print(f"nothing touched by you in the last {cfg['touched_days']} days: nothing for this run to read", file=sys.stderr)
        print("skip")
        return
    if full_due:
        Path(STATE_DIR / "changed_files.txt").write_text("")
        print("full")
        return

    numstat = git("diff", "--numstat", f"{last_commit}..{head}").stdout
    changed, total = [], 0
    for row in numstat.splitlines():
        added, deleted, path = row.split("\t", 2)
        if added == "-" or ignored(path, cfg) or not in_vision(path, scope):
            continue  # binary, a path the scan leaves out, or outside where this run reads: not work for it
        changed.append(path)
        total += int(added) + int(deleted)

    (STATE_DIR / "changed_files.txt").write_text("\n".join(changed))
    own = own_merged_lines(cfg, last_commit)
    total = max(total - own, 0)  # a person merging serpette's branches is not new work to scan
    if total < cfg["change_threshold_lines"]:
        # Carry over: do not move last_run_commit, so changes accumulate until the threshold.
        state["carried_over"] = {"lines": total, "checked": today.isoformat()}
        STATE.write_text(json.dumps(state, indent=2) + "\n")
        print("backlog" if backlog_waiting(cfg) else "skip")
    else:
        print("incremental")
    print(f"changed_lines={total} files={len(changed)} own_merged_lines_left_out={own}", file=sys.stderr)


if __name__ == "__main__":
    main()
