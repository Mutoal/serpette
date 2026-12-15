#!/usr/bin/env python3
"""Record what each phase of a run cost, and summarise cost per net line removed.

Run from the root of the target repository. Records go to .serpette/cost_log.jsonl.

  log_cost.py add --run 2026-12-03 --phase scan --model haiku --tokens 18000 [--seconds 40]
                  [--input-tokens N --output-tokens N] [--usd 0.02]
  log_cost.py add --run 2026-12-03 --phase plan --skipped "nothing was confirmed"
  log_cost.py summary [--run 2026-12-03] [--net-lines 120]
  log_cost.py check --run 2026-12-03 --plan .serpette/run_plan.json

Token counts come from the sub-agent's usage report. Dollars come from the price table in
references/prices.json: a model tier (haiku, sonnet, opus, fable) or a full id that names one
(claude-sonnet-...). With --input-tokens and --output-tokens each is priced at its own rate.
With only --tokens the total is priced at the input rate and the record is marked an estimate:
an agent's tokens are mostly context it reads, but output costs five times as much and cached
reads cost less, so the figure can be off either way. --usd, when the harness reports a cost,
always wins. A model the table does not list gives "price unknown", never 0.

`check` compares the log with the phases the run plan printed (the output of run_plan.py saved
to a file) and exits 1 naming each phase with no record. A phase that had nothing to do is
recorded with --skipped and a reason, so a gap in the log always means a call nobody logged.
"""
import argparse
import datetime as dt
import json
import sys
from collections import defaultdict
from pathlib import Path

LOG = Path(".serpette/cost_log.jsonl")
PRICES = Path(__file__).resolve().parent.parent / "references" / "prices.json"
UNKNOWN = "price unknown"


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


def add(args):
    if not args.skipped and args.tokens is None and (args.input_tokens is None or args.output_tokens is None):
        sys.exit("log_cost.py add: give --tokens, or --input-tokens and --output-tokens, or --skipped with a reason")
    tokens = args.tokens if args.tokens is not None else (args.input_tokens or 0) + (args.output_tokens or 0)
    LOG.parent.mkdir(exist_ok=True)
    record = {
        "time": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "run": args.run, "phase": args.phase, "model": args.model,
        "tokens": 0 if args.skipped else tokens, "seconds": args.seconds, "usd": args.usd,
    }
    if args.input_tokens is not None and args.output_tokens is not None:
        record.update(input_tokens=args.input_tokens, output_tokens=args.output_tokens)
    if args.skipped:
        record["skipped"] = args.skipped
    with LOG.open("a") as handle:
        handle.write(json.dumps(record) + "\n")


def rows_of(run):
    rows = [json.loads(line) for line in LOG.read_text().splitlines() if line.strip()] if LOG.exists() else []
    return [r for r in rows if not run or r["run"] == run]


def summary(args):
    rows = rows_of(args.run)
    phases = defaultdict(lambda: {"tokens": 0, "seconds": 0, "usd": 0.0, "calls": 0})
    unknown, estimated = set(), False
    for r in rows:
        if r.get("skipped"):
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
    if estimated:
        result["usd_is"] = "an estimate: calls logged with a token total only are priced at the input rate"
    if args.net_lines is not None:
        result["net_production_lines_removed"] = args.net_lines
        if args.net_lines > 0:
            result["tokens_per_net_line"] = round(total["tokens"] / args.net_lines)
            if total["usd"] != UNKNOWN and total["calls"]:
                result["usd_per_net_line"] = round(total["usd"] / args.net_lines, 4)
    print(json.dumps(result, indent=2))


def check(args):
    planned = [p["phase"] for p in json.loads(Path(args.plan).read_text())["phases"]]
    logged = {r["phase"] for r in rows_of(args.run)}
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
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
