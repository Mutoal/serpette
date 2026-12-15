#!/usr/bin/env python3
"""Check scripts/log_cost.py: dollars from the price table, never $0 for an unknown price, and a
log that is short of the run plan is reported. No model is involved.

  test_cost.py
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).parent.parent / "skills/serpette-run"
LOG_COST = ROOT / "scripts/log_cost.py"
failures = []


def expect(what, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + what + (f": {detail}" if detail and not ok else ""))
    if not ok:
        failures.append(what)


def run(*args):
    return subprocess.run([sys.executable, str(LOG_COST), *map(str, args)], capture_output=True, text=True)


def summary(run_id):
    return json.loads(run("summary", "--run", run_id).stdout)


def main():
    table = json.loads((ROOT / "references/prices.json").read_text())
    prices = table["usd_per_million_tokens"]
    expect("the price file says when it was read and that it is a snapshot",
           bool(table.get("read")) and "snapshot" in table.get("note", ""))
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        run("add", "--run", "a", "--phase", "scan", "--model", "sonnet", "--input-tokens", 900000, "--output-tokens", 100000)
        want = round(0.9 * prices["sonnet"]["input"] + 0.1 * prices["sonnet"]["output"], 4)
        got = summary("a")
        expect("known input and output tokens and a known model give the expected dollars",
               got["total"]["usd"] == want and got["by_phase"]["scan"]["usd"] == want and "usd_is" not in got, str(got))

        run("add", "--run", "b", "--phase", "verify", "--model", "claude-opus-5-5", "--tokens", 1000000)
        got = summary("b")
        expect("a full model id is priced as its tier, and a bare total is marked an estimate",
               got["total"]["usd"] == prices["opus"]["input"] and "estimate" in got.get("usd_is", ""), str(got))

        run("add", "--run", "c", "--phase", "scan", "--model", "sonnet", "--tokens", 1000000)
        run("add", "--run", "c", "--phase", "plan", "--model", "some-other-model", "--tokens", 500000)
        got = summary("c")
        expect("an unknown model gives 'price unknown', never 0",
               got["by_phase"]["plan"]["usd"] == "price unknown" and got["total"]["usd"] == "price unknown"
               and got["by_phase"]["scan"]["usd"] == prices["sonnet"]["input"]
               and got["price_unknown_for"] == ["some-other-model"], str(got))
        got = json.loads(run("summary", "--run", "c", "--net-lines", 10).stdout)
        expect("no dollars per line are printed when a price is unknown", "usd_per_net_line" not in got, str(got))

        run("add", "--run", "d", "--phase", "plan", "--model", "some-other-model", "--tokens", 500000, "--usd", 1.25)
        expect("--usd wins over the table", summary("d")["total"]["usd"] == 1.25, str(summary("d")))
        expect("an add with no tokens is refused", run("add", "--run", "d", "--phase", "x").returncode != 0)

        Path("plan.json").write_text(json.dumps({"phases": [{"phase": p} for p in ("scan", "triage", "investigate", "plan", "docs-sync")]}))
        for phase in ("scan", "triage"):
            run("add", "--run", "e", "--phase", phase, "--model", "sonnet", "--tokens", 1000)
        run("add", "--run", "e", "--phase", "plan", "--skipped", "nothing was confirmed")
        short = run("check", "--run", "e", "--plan", "plan.json")
        report = json.loads(short.stdout)
        expect("a log with fewer phases than the plan is reported, naming the missing ones",
               short.returncode == 1 and report["missing"] == ["investigate", "docs-sync"]
               and report["planned_phases"] == 5 and report["phases_logged"] == 3 and "investigate, docs-sync" in short.stderr,
               short.stdout + short.stderr)
        got = summary("e")
        expect("a skipped phase is not counted as a call", got["total"]["calls"] == 2 and "plan" not in got["by_phase"], str(got))
        for phase in ("investigate", "docs-sync"):
            run("add", "--run", "e", "--phase", phase, "--model", "haiku", "--tokens", 1000)
        full = run("check", "--run", "e", "--plan", "plan.json")
        expect("a complete log passes", full.returncode == 0 and json.loads(full.stdout)["missing"] == [], full.stdout + full.stderr)

        # The harness's own records: one orchestrator call written twice as it streamed, one sub-agent call, one call before the run.
        import re
        os.environ["CLAUDE_CONFIG_DIR"] = str(Path(folder) / "claude")
        project = Path(folder) / "claude/projects" / re.sub(r"[^A-Za-z0-9]", "-", str(Path.cwd().resolve()))
        (project / "s1/subagents").mkdir(parents=True)

        def call(ident, when, model, **usage):
            return json.dumps({"type": "assistant", "timestamp": when, "message": {"id": ident, "model": model, "usage": usage}}) + "\n"
        (project / "s1.jsonl").write_text(
            call("m0", "2026-12-01T09:00:00.000Z", "claude-sonnet-5-5", input_tokens=1000000, output_tokens=1000000)
            + call("m1", "2026-12-01T10:00:01.000Z", "claude-sonnet-5-5", input_tokens=100, output_tokens=1, cache_read_input_tokens=1000000)
            + call("m1", "2026-12-01T10:00:02.000Z", "claude-sonnet-5-5", input_tokens=100, output_tokens=100000, cache_read_input_tokens=1000000)
            + "not json\n")
        (project / "s1/subagents/agent-a.jsonl").write_text(
            call("m2", "2026-12-01T10:05:00.000Z", "claude-opus-5-5", input_tokens=0, output_tokens=10000, cache_creation_input_tokens=300000,
                 cache_creation={"ephemeral_5m_input_tokens": 200000, "ephemeral_1h_input_tokens": 100000}))
        Path(".serpette/run_started").write_text("2026-12-01T10:00:00.000Z\n")
        run("add", "--run", "f", "--phase", "scan", "--model", "sonnet", "--tokens", 50000)
        s, o = prices["sonnet"], prices["opus"]
        want = round((100 * s["input"] + 100000 * s["output"] + 1000000 * s["cache_read"]
                      + 10000 * o["output"] + (200000 * 1.25 + 100000 * 2.0) * o["input"]) / 1e6, 4)
        got = json.loads(run("harness", "--run", "f").stdout)
        expect("the harness's records are priced by kind of token, cache included, and a call streamed twice counts once",
               got.get("measured") and got["usd"] == want and got["model_calls"] == 2, f"{got} want {want}")
        expect("the orchestrator's own calls are in it, told apart from the sub-agents'",
               got.get("usd_by", {}).get("orchestrator", 0) > 0 and got["usd_by"]["sub-agents"] > 0, str(got))
        run("harness", "--run", "f")
        got = summary("f")
        expect("a measured run's total is the measurement, once, and the phases are kept as estimates beside it",
               got["total"]["usd"] == want and len(got["measured"]) == 1 and got["total"]["phases_usd"] == 0.1
               and got["usd_is"].startswith("measured"), str(got))
        expect("the measured line is not a phase the plan lacks", run("check", "--run", "e", "--plan", "plan.json").returncode == 0)

        # Two runs on one day share a run id: a report, then the full run once changes are turned on.
        Path(".serpette/run_started").write_text("2026-12-01T11:00:00.000Z\n")
        (project / "s2.jsonl").write_text(call("m3", "2026-12-01T11:05:00.000Z", "claude-sonnet-5-5", input_tokens=0, output_tokens=100000))
        run("add", "--run", "f", "--phase", "plan", "--model", "sonnet", "--tokens", 1000)
        later = round(100000 * s["output"] / 1e6, 4)
        run("harness", "--run", "f")
        sys.path.insert(0, str(LOG_COST.parent))
        import log_cost
        kept = sorted(t["usd"] for key, t in log_cost.run_totals(log_cost.rows_of(None)).items() if key.split()[0] == "f")
        expect("two runs on the same day under one run id are two costs, and neither replaces the other",
               kept == sorted([want, later]), f"{kept} want {[want, later]}")
        got = summary("f")
        expect("the summary of a run id is the run in progress, not the earlier one with the same id",
               got["total"]["usd"] == later and len(got["measured"]) == 1 and list(got["by_phase"]) == ["plan"], str(got))
        os.environ["CLAUDE_CONFIG_DIR"] = str(Path(folder) / "nowhere")
        none = json.loads(run("harness", "--run", "g").stdout)
        expect("a host with no records it can read writes nothing and says the cost stays an estimate",
               none == {"measured": False, "why": none.get("why")} and "estimate" in none["why"] and not run("summary", "--run", "g").stdout.count("harness"))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
