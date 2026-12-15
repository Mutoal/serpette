#!/usr/bin/env python3
"""Record what each phase of a run cost, and summarise cost per net line removed.

Run from the root of the target repository. Records go to .serpette/cost_log.jsonl.

  log_cost.py add --run 2026-12-03 --phase scan --model haiku --tokens 18000 [--seconds 40]
                  [--input-tokens N --output-tokens N] [--usd 0.02]
  log_cost.py add --run 2026-12-03 --phase plan --skipped "nothing was confirmed"
  log_cost.py summary [--run 2026-12-03] [--net-lines 120]
  log_cost.py check --run 2026-12-03 --plan .serpette/run_plan.json
  log_cost.py harness --run 2026-12-03 [--since TIME]

Token counts come from the sub-agent's usage report. Dollars come from the price table in
references/prices.json: a model tier (haiku, sonnet, opus, fable) or a full id that names one
(claude-sonnet-...). With --input-tokens and --output-tokens each is priced at its own rate.
With only --tokens the total is priced at the input rate and the record is marked an estimate:
an agent's tokens are mostly context it reads, but output costs five times as much and cached
reads cost less, so the figure can be off either way. --usd, when the harness reports a cost,
always wins. A model the table does not list gives "price unknown", never 0.

`harness` replaces the estimate with a measurement where it can. A sub-agent reports one token
total, and the orchestrator's own calls are in no report at all: on the test repository the log
came to a third of what a run cost. Claude Code keeps every call of a session, sub-agents
included, with its input, output and cache tokens. `harness` adds up the calls made since the run
started (.serpette/run_started, written by change_budget.py) and records one line for the run.
When that line is there, it is the run's cost, and the per-phase figures only show where the
tokens went. On a host whose records it cannot find it writes nothing and says so.

A run is its id and the time it started: every record carries both, so a report and the full run
that follows it on the same day are two runs with two costs, and neither replaces the other.

`check` compares the log with the phases the run plan printed (the output of run_plan.py saved
to a file) and exits 1 naming each phase with no record. A phase that had nothing to do is
recorded with --skipped and a reason, so a gap in the log always means a call nobody logged.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

LOG = Path(".serpette/cost_log.jsonl")
PRICES = Path(__file__).resolve().parent.parent / "references" / "prices.json"
UNKNOWN = "price unknown"
STARTED = Path(".serpette/run_started")
HARNESS = "harness"  # the phase name of the one measured line a run can have


def rates(model):
    """The table's rates for a model, or None. A full id is matched on the tier it names."""
    table = json.loads(PRICES.read_text())["usd_per_million_tokens"]
    name = (model or "").lower()
    if name in table:
        return table[name]
    return next((table[tier] for tier in sorted(table) if name.startswith("claude-") and tier in name.split("-")), None)


def price(record):
    """(dollars or None, how it was worked out) for one record."""
    if record.get("skipped"):
        return 0.0, "skipped"
    if record.get("usd") is not None:
        return record["usd"], "reported"
    rate = rates(record.get("model"))
    if rate is None:
        return None, UNKNOWN
    if record.get("input_tokens") is not None and record.get("output_tokens") is not None:
        return (record["input_tokens"] * rate["input"] + record["output_tokens"] * rate["output"]) / 1e6, "priced"
    return (record.get("tokens") or 0) * rate["input"] / 1e6, "estimate"


def started():
    """When the run in progress began, as change_budget.py wrote it, or ""."""
    return STARTED.read_text().strip() if STARTED.exists() else ""


def run_key(record):
    """What tells one run from another. The run id is usually the date, and two runs can share a day
    (a report, then a full run once changes are turned on): the start time keeps their costs apart."""
    return f"{record['run']} {record['started']}" if record.get("started") else record["run"]


def add(args):
    if not args.skipped and args.tokens is None and (args.input_tokens is None or args.output_tokens is None):
        sys.exit("log_cost.py add: give --tokens, or --input-tokens and --output-tokens, or --skipped with a reason")
    tokens = args.tokens if args.tokens is not None else (args.input_tokens or 0) + (args.output_tokens or 0)
    LOG.parent.mkdir(exist_ok=True)
    record = {
        "time": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "run": args.run, "phase": args.phase, "model": args.model,
        "tokens": 0 if args.skipped else tokens, "seconds": args.seconds, "usd": args.usd,
        **({"started": started()} if started() else {}),
    }
    if args.input_tokens is not None and args.output_tokens is not None:
        record.update(input_tokens=args.input_tokens, output_tokens=args.output_tokens)
    if args.skipped:
        record["skipped"] = args.skipped
    with LOG.open("a") as handle:
        handle.write(json.dumps(record) + "\n")


def transcripts():
    """Claude Code's records for sessions in this folder: the main file of each and its sub-agents'."""
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    folder = home / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(Path.cwd().resolve()))
    return sorted(folder.glob("*.jsonl")) + sorted(folder.glob("*/subagents/*.jsonl"))


def measured(since):
    """What the harness recorded since a time: tokens by kind, dollars, and the models with no price. None when it kept nothing."""
    calls = {}  # one model call is written several times as it streams; the last has the full output count
    for path in transcripts():
        who = "sub-agents" if path.parent.name == "subagents" else "orchestrator"
        for line in path.read_text(errors="replace").splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            message = entry.get("message") if isinstance(entry, dict) else None
            if entry.get("type") != "assistant" or not isinstance(message, dict) or "usage" not in message:
                continue
            if (entry.get("timestamp") or "") < since:
                continue
            usage, written = message["usage"], message["usage"].get("cache_creation") or {}
            call = {"who": who, "model": message.get("model") or "",
                    "input": usage.get("input_tokens") or 0, "output": usage.get("output_tokens") or 0,
                    "cache_read": usage.get("cache_read_input_tokens") or 0,
                    "cache_1h": written.get("ephemeral_1h_input_tokens") or 0}
            call["cache_5m"] = written.get("ephemeral_5m_input_tokens", (usage.get("cache_creation_input_tokens") or 0) - call["cache_1h"])
            key = message.get("id") or (str(path), len(calls))
            if key not in calls or call["output"] >= calls[key]["output"]:
                calls[key] = call
    if not calls:
        return None
    times = json.loads(PRICES.read_text())["cache_write_times_input"]
    out = {"usd": 0.0, "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0,
           "model_calls": len(calls), "usd_by": {"orchestrator": 0.0, "sub-agents": 0.0}}
    unknown = set()
    for call in calls.values():
        out["input_tokens"] += call["input"]
        out["output_tokens"] += call["output"]
        out["cache_read_tokens"] += call["cache_read"]
        out["cache_write_tokens"] += call["cache_5m"] + call["cache_1h"]
        rate = rates(call["model"])
        if rate is None or "cache_read" not in rate:
            unknown.add(call["model"] or "(no model given)")
            continue
        dollars = (call["input"] * rate["input"] + call["output"] * rate["output"] + call["cache_read"] * rate["cache_read"]
                   + (call["cache_5m"] * times["5m"] + call["cache_1h"] * times["1h"]) * rate["input"]) / 1e6
        out["usd"] += dollars
        out["usd_by"][call["who"]] += dollars
    out["usd"] = None if unknown else round(out["usd"], 4)
    out["usd_by"] = {who: round(value, 4) for who, value in out["usd_by"].items()}
    out["tokens"] = out["input_tokens"] + out["output_tokens"] + out["cache_read_tokens"] + out["cache_write_tokens"]
    if unknown:
        out["price_unknown_for"] = sorted(unknown)
    return out


def harness(args):
    since = args.since or started()
    if not since:
        print(json.dumps({"measured": False, "why": f"no start time: {STARTED} is written by change_budget.py at the start of a run"}))
        return
    found = measured(since)
    if found is None:
        print(json.dumps({"measured": False, "why": "this host keeps no record this script can read (it reads Claude Code's); "
                                                    "the cost stays an estimate from the sub-agents' token totals"}))
        return
    record = {"time": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "run": args.run, "phase": HARNESS,
              "model": "", "seconds": 0, "since": since, **({"started": started()} if started() else {}), **found}
    others = [r for r in rows_of(None) if not (run_key(r) == run_key(record) and r["phase"] == HARNESS)]  # measured again: one line a run
    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text("".join(json.dumps(r) + "\n" for r in others + [record]))
    print(json.dumps({"measured": True, **found}, indent=2))


def run_totals(rows):
    """{run: usd (None when unknown), tokens, calls, unpriced_calls, source}: the harness's line when a run has one, else its phases.
    A run is its id and its start time, so two runs on one day are two entries."""
    runs = {}
    for r in rows:
        if r.get("skipped"):
            continue
        run = runs.setdefault(run_key(r), {"usd": 0.0, "tokens": 0, "calls": 0, "unpriced_calls": 0, "source": "estimate", "seen": None})
        if r["phase"] == HARNESS:
            run["seen"] = r
            continue
        dollars, how = price(r)
        run["tokens"] += r.get("tokens") or 0
        run["calls"] += 1
        run["unpriced_calls"] += dollars is None
        run["usd"] += dollars or 0.0
        if how == "estimate":
            run["estimated"] = True
    for run in runs.values():
        seen = run.pop("seen")
        if not run.pop("estimated", False) and not seen:
            run["source"] = "priced"
        if seen:
            run.update(usd=seen["usd"] or 0.0, tokens=seen["tokens"], source=HARNESS,
                       unpriced_calls=0 if seen["usd"] is not None else max(run["calls"], 1), calls=max(run["calls"], 1))
        run["usd"] = round(run["usd"], 4)
    return runs


def rows_of(run):
    """The log's records, all of them or one run's. When the run in progress has records under that id,
    they are the run: an earlier run with the same id, the same day, is another run."""
    rows = [json.loads(line) for line in LOG.read_text().splitlines() if line.strip()] if LOG.exists() else []
    if not run:
        return rows
    rows = [r for r in rows if r["run"] == run]
    mine = [r for r in rows if started() and r.get("started") == started()]
    return mine or rows


def summary(args):
    rows = rows_of(args.run)
    phases = defaultdict(lambda: {"tokens": 0, "seconds": 0, "usd": 0.0, "calls": 0})
    unknown, estimated = set(), False
    for r in rows:
        if r.get("skipped") or r["phase"] == HARNESS:
            continue
        p = phases[r["phase"]]
        dollars, how = price(r)
        p["tokens"] += r["tokens"] or 0
        p["seconds"] += r["seconds"] or 0
        p["calls"] += 1
        if dollars is None:
            p["unpriced"] = True
            unknown.add(r.get("model") or "(no model given)")
        else:
            p["usd"] += dollars
        estimated = estimated or how == "estimate"
    total = {key: sum(p[key] for p in phases.values()) for key in ("tokens", "seconds", "usd", "calls")}
    for p in list(phases.values()) + [total]:
        p["usd"] = round(p["usd"], 4)
    for p in phases.values():  # a phase with a call nobody could price has no dollar figure, never a low one
        if p.pop("unpriced", False):
            p["usd"] = UNKNOWN
    if unknown:
        total["usd"] = UNKNOWN
    result = {"runs": sorted({r["run"] for r in rows}), "by_phase": dict(phases), "total": total}
    if unknown:
        result["price_unknown_for"] = sorted(unknown)
    runs = run_totals(rows)
    if any(run["source"] == HARNESS for run in runs.values()):
        # The measured line is the run's cost: it has the orchestrator's calls and the cache, which no phase's report has.
        total["phases_usd"] = total["usd"]
        total["usd"] = UNKNOWN if any(run["unpriced_calls"] for run in runs.values()) else round(sum(run["usd"] for run in runs.values()), 4)
        total["tokens"] = sum(run["tokens"] for run in runs.values())
        result["measured"] = [r for r in rows if r["phase"] == HARNESS]
        result["usd_is"] = ("measured: the harness's record of every call since the run started, the orchestrator's included. "
                            "The figures by phase are estimates of where it went and do not add up to it."
                            + (" Runs with no measured line are counted at their estimate." if any(run["source"] != HARNESS for run in runs.values()) else ""))
    elif estimated:
        result["usd_is"] = ("an estimate, and a low one: calls logged with a token total only are priced at the input rate, "
                            "and the orchestrator's own calls are not in it. `log_cost.py harness` measures the run where it can.")
    if args.net_lines is not None:
        result["net_production_lines_removed"] = args.net_lines
        if args.net_lines > 0:
            result["tokens_per_net_line"] = round(total["tokens"] / args.net_lines)
            if total["usd"] != UNKNOWN and total["calls"]:
                result["usd_per_net_line"] = round(total["usd"] / args.net_lines, 4)
    print(json.dumps(result, indent=2))


def check(args):
    planned = [p["phase"] for p in json.loads(Path(args.plan).read_text())["phases"]]
    logged = {r["phase"] for r in rows_of(args.run)} - {HARNESS}
    missing = [phase for phase in planned if phase not in logged]
    print(json.dumps({"run": args.run, "planned_phases": len(planned), "phases_logged": len(planned) - len(missing),
                      "missing": missing}))
    if missing:
        print(f"cost log incomplete for run {args.run}: no record for {', '.join(missing)}. Log each call with "
              "`log_cost.py add`, or a phase that had nothing to do with --skipped and the reason.", file=sys.stderr)
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    a = sub.add_parser("add")
    a.add_argument("--run", required=True, help="run id, e.g. the date")
    a.add_argument("--phase", required=True)
    a.add_argument("--model", default="")
    a.add_argument("--tokens", type=int)
    a.add_argument("--input-tokens", type=int)
    a.add_argument("--output-tokens", type=int)
    a.add_argument("--seconds", type=float, default=0)
    a.add_argument("--usd", type=float, default=None)
    a.add_argument("--skipped", metavar="REASON", help="the phase had nothing to do in this run")
    a.set_defaults(func=add)
    s = sub.add_parser("summary")
    s.add_argument("--run")
    s.add_argument("--net-lines", type=int)
    s.set_defaults(func=summary)
    c = sub.add_parser("check")
    c.add_argument("--run", required=True)
    c.add_argument("--plan", required=True, help="the output of run_plan.py, saved to a file")
    c.set_defaults(func=check)
    h = sub.add_parser("harness")
    h.add_argument("--run", required=True)
    h.add_argument("--since", help="an ISO time in UTC; default: the start change_budget.py recorded")
    h.set_defaults(func=harness)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
