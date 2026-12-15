#!/usr/bin/env python3
"""What serpette has done for this repository so far, counted by script.

  scoreboard.py          print the scoreboard
  scoreboard.py --json   the same numbers as JSON

run_state.py puts it on the page of the `serpette-state` branch at every save, and on
`platform: local` writes it to .serpette/scoreboard.md. Run from the root of the target
repository, on the base branch.

Every line comes from the tracker, git or a log, never from an agent's summary, and the lines
are always these, in this order. Merges and rules lead, because a pull request a person merged
is the one outcome nobody has to take on trust. Net lines keep their sign: a codebase that grew
says so. A line whose source cannot be read says "not recorded", never 0: a number nobody
counted must not look like a result.

Cost is the one thing no tracker holds. `fold_cost` adds the calls in .serpette/cost_log.jsonl
that it has not seen before to a running total in the run state, which run_state.py saves, so
the total survives a fresh checkout.
"""
import json
import subprocess
import sys
from pathlib import Path

import log_cost
from backlog import rejected_in
from net_lines import is_production
from serpette_config import is_test, load_config
from tracker import STAGE_LABELS, TrackerError, git, tracker

STATE = Path(".serpette/state.json")
MISSING = "not recorded"
KIND = "Kind: "
RULES = ("knowledge-drift", "knowledge-duplicate")
DOCS = (".md", ".mdx", ".rst", ".txt")


def fold_cost(state):
    """Put each run in the cost log into the state's totals, by run id, so a run is counted once however often
    this is called. The log does not survive a fresh checkout; the totals in the state do. Returns the state."""
    cost = state.get("cost") or {}
    runs = cost.get("runs")
    if runs is None:  # a total kept before runs were told apart
        runs = {"earlier": {k: cost[k] for k in ("usd", "tokens", "calls", "unpriced_calls")}} if cost.get("calls") else {}
    runs.update(log_cost.run_totals(log_cost.rows_of(None)))
    if runs:
        state["cost"] = {"usd": round(sum(r["usd"] for r in runs.values()), 4), "runs": runs,
                         **{key: sum(r[key] for r in runs.values()) for key in ("tokens", "calls", "unpriced_calls")},
                         "measured_runs": sum(r.get("source") == log_cost.HARNESS for r in runs.values())}
    return state


def signed(n):
    return f"{n:+d}" if n else "0"


def net_lines(pulls):
    """Lines added minus lines deleted over merged pulls, split three ways, or None when a diff cannot be read."""
    net = {"production": 0, "tests": 0, "docs": 0}
    for pull in pulls:
        if pull.get("commit"):  # GitHub: the merge or squash commit against its first parent
            spec = [f"{pull['commit']}^1", pull["commit"]]
        elif pull.get("base_commit"):  # local: the branch against the commit it was cut from
            spec = [pull["base_commit"], pull.get("branch", "")]
        else:
            return None
        diff = git("diff", "--numstat", *spec)
        if diff.returncode != 0:
            return None
        for row in diff.stdout.splitlines():
            added, deleted, path = row.split("\t", 2)
            if added == "-" or path.startswith(".serpette/"):
                continue
            kind = "docs" if path.lower().endswith(DOCS) or path.startswith("docs/") else \
                "tests" if is_test(path) else "production" if is_production(path) else None
            if kind:
                net[kind] += int(added) - int(deleted)
    return net


def questions():
    done = subprocess.run([sys.executable, str(Path(__file__).parent / "questions.py"), "status"], capture_output=True, text=True)
    try:
        out = json.loads(done.stdout)
    except ValueError:
        return None
    return len(out["answered"]), len(out["answered"]) + len(out["open"]) + len(out["unclear"])


def collect():
    """The numbers, each None when its source cannot be read."""
    config = load_config()
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    board = dict.fromkeys(["merged", "opened", "rules", "rules_unknown", "answered", "asked", "confirmed", "rejected", "net", "cost", "since"])
    board["since"] = state.get("first_run_date")
    board["cost"] = state.get("cost")
    try:
        where = tracker(config)
        base = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        issues, pulls = where.issues(), where.pulls(base)
    except TrackerError:
        return board
    merged = [p for p in pulls if p["status"] == "merged"]
    board["merged"], board["opened"] = len(merged), len(pulls)
    by_id = {i["id"]: i for i in issues}
    kinds = [next((line[len(KIND):].strip() for line in by_id.get(p["issue"], {}).get("body", "").splitlines()
                   if line.startswith(KIND)), None) for p in merged]
    board["rules"] = sum(kind in RULES for kind in kinds) if any(kinds) or not merged else None
    board["rules_unknown"] = sum(kind is None for kind in kinds)
    # A finding is an issue an investigation confirmed: not a fast-lane group, and not a part the planner split off.
    findings = [i for i in issues if set(i["labels"]) & (set(STAGE_LABELS) - {"serpette:hypothesis"})
                and "serpette:fast-lane" not in i["labels"] and not i.get("parent")]
    ledgers = [i for i in issues if "serpette:ledger" in i["labels"]]
    board["confirmed"] = len(findings)
    board["rejected"] = len([i for i in issues if "serpette:rejected" in i["labels"]]) + len(rejected_in(ledgers))
    board["net"] = net_lines(merged)
    asked = questions()
    if asked:
        board["answered"], board["asked"] = asked
    return board


def render(board):
    """The fixed lines. The same numbers always give the same text."""
    pair = lambda a, b: MISSING if board[a] is None or board[b] is None else f"{board[a]} / {board[b]}"  # noqa: E731
    if board["rules"] is None:
        rules = MISSING
    else:
        rules = str(board["rules"]) + (f" ({board['rules_unknown']} merged findings have no kind recorded)" if board["rules_unknown"] else "")
    net, cost = board["net"], board["cost"]
    lines = MISSING if net is None else f"production {signed(net['production'])}, tests {signed(net['tests'])}, docs {signed(net['docs'])}"
    if not cost:
        spent = MISSING
    elif cost["unpriced_calls"]:
        spent = f"{log_cost.UNKNOWN} for {cost['unpriced_calls']} of {cost['calls']} calls; ${cost['usd']:.2f} for the rest"
    else:
        each = f"${cost['usd'] / board['merged']:.2f} per merged pull request" if board["merged"] else "no pull request merged yet"
        runs = cost.get("runs") or {}
        guessed = len(runs) - cost.get("measured_runs", 0)
        low = f" (an estimate for {guessed} of {len(runs)} runs, and a low one)" if guessed else ""
        spent = f"${cost['usd']:.2f} in total{low}, {each}"
    rows = [("Pull requests merged / opened", pair("merged", "opened")),
            ("Rules given one definition", rules),
            ("Questions answered / asked", pair("answered", "asked")),
            ("Findings confirmed / rejected", pair("confirmed", "rejected")),
            ("Net lines added (+) or removed (-)", lines),
            ("Cost", spent),
            ("Since", board["since"] or MISSING)]
    return "\n".join(["| | |", "| --- | --- |"] + [f"| {name} | {value} |" for name, value in rows]) + "\n"


def text():
    """The scoreboard, for a caller that must not fail because of it: saving the run state matters more."""
    try:
        return render(collect())
    except Exception as problem:  # noqa: BLE001
        print(f"scoreboard.py: could not count ({problem}); every line says {MISSING}", file=sys.stderr)
        return render(dict.fromkeys(["merged", "opened", "rules", "rules_unknown", "answered", "asked", "confirmed", "rejected",
                                     "net", "cost", "since"]))


def main():
    board = collect()
    print(json.dumps(board, indent=1) if "--json" in sys.argv[1:] else render(board), end="" if "--json" not in sys.argv[1:] else "\n")


if __name__ == "__main__":
    main()
