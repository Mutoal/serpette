#!/usr/bin/env python3
"""Print the plan for a run: settings and the ordered phases with agent and model.

The orchestrator follows this output instead of working the order, models and
limits out for itself, so two runs with the same config are set up the same way.
The plan is also written to .serpette/run_plan.json, which log_cost.py check reads.
Run from the root of the target repository. With --run-type backlog the scan and
triage phases are left out: a backlog run works on findings earlier runs already made.
"""
import argparse
import json
from pathlib import Path

from scope import refuse_unusable, resolve
from serpette_config import OFFER, load_config, require_setup
from tracker import SCOPE_LABEL

# What a run may do decides which phases it has. `safe` makes only the removals a script has proved.
# A run that plans nothing still asks: a finding that waits for a person with no question put to anyone
# waits for nothing. In a full run the plan phase asks, so `ask` is only in the others.
REPORT = ["scan", "triage", "investigate", "ask"]
ACTIONS = {"report": REPORT, "safe": REPORT + ["fast-lane specify", "fast-lane execute", "fast-lane verify"]}

PHASES = [
    ("scan", "serpette-scanner", "once, after scripts/scan.py has run: the reading pass"),
    ("fast-lane specify", "serpette-specifier", "once per group printed by scripts/fast_lane.py: open its issue"),
    ("fast-lane execute", "serpette-implementer", "straight after that group's specify"),
    ("fast-lane verify", "serpette-verifier", "a fresh agent; finish one group before starting the next, and all groups before triage"),
    ("triage", "serpette-triager", "once"),
    ("investigate", "serpette-investigator", "once per hypothesis; these may run in parallel"),
    ("ask", "serpette-planner", "once per finding questions.py status lists under needs_human_without_question, one at a time: questions only, no plan"),
    ("plan", "serpette-planner", "once per confirmed finding and once per finding that questions.py status marks replan, one at a time"),
    ("specify", "serpette-specifier", "once per planned issue that is not labelled serpette:needs-human"),
    ("execute", "serpette-implementer", "once per specified issue"),
    ("verify", "serpette-verifier", "once per pull request, always a fresh agent"),
    ("docs-sync", "serpette-docs-syncer", "once, last, on every run that got past triage or worked the backlog"),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-type", choices=["backlog", "incremental", "full"], default="full")
    backlog = parser.parse_args().run_type == "backlog"
    require_setup()
    config = load_config()
    scope = resolve(config)
    refuse_unusable(scope)
    allowed = ACTIONS.get(config["action"])
    count = lambda files: "all" if files is None else len(files)  # noqa: E731
    lane = "off" if str(config["fast_lane"]).lower() in ("off", "false", "no", "0") else "on"
    plan = json.dumps({
        "scripts": str(Path(__file__).resolve().parent),
        "platform": config["platform"],
        "profile": config["profile"], "vision": config["vision"], "action": config["action"],
        "vision_files": count(scope["vision_set"]), "reach_files": count(scope["reach_set"]),
        "scope_label": f"{SCOPE_LABEL}{config['scope_name']}" if config["scope_name"] else "",
        "max_deep_dives": config["quiet_day_backlog"] if backlog else config["max_deep_dives"],
        "dead_code_min_age_days": config["dead_code_min_age_days"],
        "fast_lane": lane,
        "fast_lane_max_lines": config["fast_lane_max_lines"],
        "lenses": config["lenses"],
        **({"next": OFFER} if config["action"] == "report" else {}),
        "phases": [{"phase": phase, "agent": agent, "model": config["models"].get(phase.replace(" ", "-"), config["models"].get({"ask": "plan"}.get(phase, phase.split()[-1]), "sonnet")),
                    "when": when}
                   for phase, agent, when in PHASES
                   if (lane == "on" or not phase.startswith("fast-lane")) and (phase != "ask" if allowed is None else phase in allowed)
                   # a backlog run has no fresh scan, so nothing that depends on one
                   and not (backlog and (phase in ("scan", "triage") or phase.startswith("fast-lane")))],
    }, indent=2)
    Path(".serpette").mkdir(exist_ok=True)
    Path(".serpette/run_plan.json").write_text(plan + "\n")  # log_cost.py check compares the cost log with it
    print(plan)


if __name__ == "__main__":
    main()
