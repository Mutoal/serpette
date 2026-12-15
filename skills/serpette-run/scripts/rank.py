#!/usr/bin/env python3
"""Rank what the scan found, so the same signals always give the same order.

  rank.py                 group .serpette/signals.json into candidates, order them,
                          write .serpette/ranking.json and print the list
  rank.py --check FILE    check triage's decisions against that order

Run from the root of the target repository. Nothing here reads a signal's id or its
wording: only its kind, its source, the files it names and whether the scan marked it a lead.

THE RULE (this docstring is the one place it is written down)

Counting. A candidate's files are the files its signals name, leaving out tests and
Markdown unless there is nothing else. A part of the system is a top-level folder.

Grouping. Signals fall into families: knowledge (knowledge-drift, knowledge-duplicate),
copy (duplication, near-duplicate), dead (dead-code, dead-model), and every other kind
on its own. Signals of one family that name exactly the same files are one candidate.
Nothing else is grouped: a candidate inside a larger one may be a separate finding (the
sell-through files all lie inside the net revenue files), and signals of different
families need different fixes. Whether two candidates are one finding is left to triage,
as the skip reason same-finding. Hotspots, co-change pairs and signals the scan marked as a
lead (two definitions that share a name and little else) are never candidates: they only support.

Order. Compare candidates on these, in turn; the first difference decides:
  1. disagree  the copies give different results (a knowledge-drift signal) before the rest
  2. parts     more parts of the system crossed
  3. sources   more independent sources agreeing: the candidate's own sources plus every
               source with a signal whose files all lie inside the candidate's files.
               The whole reading pass counts as one source; each tool is one; git history is one.
  4. files     more files
  5. the file list, alphabetically, so no two candidates tie

Triage takes candidates in this order and may not reorder them. It may pass over one
only for a reason in SKIP_REASONS, and --check refuses anything else. A decision record
saying something is intended is deliberately not one of them: whether the record covers
the case is a judgement, so the candidate is investigated and the investigation rejects it.
"""
import argparse
import json
import re
import sys
from pathlib import Path

from scope import owners, resolve
from serpette_config import is_test, load_config, slots

STATE = Path(".serpette")
SIGNALS = STATE / "signals.json"
RANKING = STATE / "ranking.json"
FAMILIES = {"knowledge-drift": "knowledge", "knowledge-duplicate": "knowledge",
            "duplication": "copy", "near-duplicate": "copy", "dead-code": "dead", "dead-model": "dead"}
SUPPORT_ONLY = {"hotspot", "temporal-coupling"}
IGNORED = {"tooling"}
SKIP_REASONS = {
    "same-finding": "the same finding as a higher-ranked candidate, named in `as`; its evidence goes in that issue",
    "rule-of-three": "two copies that agree, both in use",
    "new-code": "unreferenced code newer than dead_code_min_age_days",
    "weak-evidence": "the evidence can be read two ways (factor of safety)",
    "ledger": "already open, or closed as rejected with the evidence unchanged",
    "outside-reach": "none of its files is in the reach of this run; it belongs to their owner",
}


def files_of(signal):
    paths = sorted({re.sub(r":\d*(\s.*)?$", "", location) for location in signal["locations"]})
    code = [p for p in paths if not p.endswith(".md") and not is_test(p)]
    return frozenset(code or paths)


def source_of(signal):
    return "reading" if signal["source"].startswith("reading:") else signal["source"]


def rank(signals):
    signals = [dict(s, files=files_of(s)) for s in signals if s["kind"] not in IGNORED]
    candidates = {}
    for s in sorted((s for s in signals if s["kind"] not in SUPPORT_ONLY and not s.get("lead") and s["files"]),
                    key=lambda s: (s["kind"], s["source"], s["locations"], s["subject"])):
        family = FAMILIES.get(s["kind"], s["kind"])
        candidates.setdefault((family, s["files"]), {"files": s["files"], "members": []})["members"].append(s)
    out = []
    for c in candidates.values():
        support = [s for s in signals if s["files"] and s["files"] <= c["files"] and s not in c["members"]]
        kinds = sorted({m["kind"] for m in c["members"]})
        lead = c["members"][0]
        out.append({
            "name": lead["subject"] or f"{lead['evidence']}: {', '.join(Path(f).name for f in sorted(c['files']))}",
            "kind": "knowledge-drift" if "knowledge-drift" in kinds else kinds[0],
            "disagree": "knowledge-drift" in kinds,
            "parts": len({f.split("/")[0] if "/" in f else "." for f in c["files"]}),
            "sources": sorted({source_of(s) for s in c["members"] + support}),
            "files": sorted(c["files"]),
            "signals": [m["id"] for m in c["members"]],
            "support": [s["id"] for s in support],
        })
    out.sort(key=lambda c: (not c["disagree"], -c["parts"], -len(c["sources"]), -len(c["files"]), c["files"]))
    return [{"rank": i, **c} for i, c in enumerate(out, start=1)]


def write_ranking():
    ranking = rank(json.loads(SIGNALS.read_text()))
    scope = resolve()
    for c in ranking:  # where this run may change code: all of the candidate, part of it, or none
        outside = [f for f in c["files"] if not scope["reaches"](f)]
        c["reach"] = "inside" if not outside else "crosses" if len(outside) < len(c["files"]) else "outside"
        c["outside"] = [{"file": f, "owners": owners(f, scope["rules"])} for f in outside]
        c["owners"] = {f: owners(f, scope["rules"]) for f in c["files"]} if scope["rules"] else {}
    RANKING.write_text(json.dumps(ranking, indent=1) + "\n")
    print("rank  disagree  parts  sources  files  kind                name")
    for c in ranking:
        print(f"{c['rank']:>4}  {'yes' if c['disagree'] else 'no':8}  {c['parts']:>5}  {len(c['sources']):>7}  "
              f"{len(c['files']):>5}  {c['kind']:18}  {c['name'][:70]}")
    print(f"{len(ranking)} candidates written to {RANKING}")


def check(path):
    """Triage's decisions: a list of {"rank", "decision": "investigate" or "skip", "reason", "as", "note"}."""
    ranking = json.loads(RANKING.read_text())
    limit = load_config()["max_deep_dives"]
    cap = slots(limit)
    decisions = {d.get("rank"): d for d in json.loads(Path(path).read_text())}
    problems, investigated = [], []
    for c in ranking:
        if len(investigated) == cap:
            break
        d = decisions.get(c["rank"])
        if d is None:
            problems.append(f"rank {c['rank']} ({c['name'][:50]}) has no decision; decide every candidate in order "
                            f"until {limit} are investigated")
            break
        if c.get("reach") == "outside" and (d.get("decision"), d.get("reason")) != ("skip", "outside-reach"):
            problems.append(f"rank {c['rank']}: no file of it is in reach; skip it with the reason outside-reach")
        elif d.get("decision") == "investigate":
            investigated.append(c["rank"])
        elif d.get("decision") != "skip" or d.get("reason") not in SKIP_REASONS or not d.get("note"):
            problems.append(f"rank {c['rank']}: a skip needs a reason from {sorted(SKIP_REASONS)} and a note")
        elif d["reason"] == "same-finding" and d.get("as") not in investigated:
            problems.append(f"rank {c['rank']}: same-finding needs `as`, the rank of a candidate being investigated")
    last = investigated[-1] if investigated else 0
    late = sorted(r for r, d in decisions.items() if d.get("decision") == "investigate" and r not in investigated)
    if late:
        problems.append(f"ranks {late} are marked investigate beyond the cap of {limit} or out of order")
    if problems:
        sys.exit("triage decisions refused:\n  " + "\n  ".join(problems))
    print(json.dumps({"investigate": investigated,
                      "skipped": {r: decisions[r]["reason"] for r in sorted(decisions) if r < last and r not in investigated}}))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", metavar="FILE")
    parser.add_argument("--reasons", action="store_true", help="print the reasons a candidate may be passed over")
    args = parser.parse_args()
    if not args.reasons and not Path(".serpette/signals.json").exists():
        sys.exit("no .serpette/signals.json here: run this from the root of the target repository, after scan.py")
    if args.reasons:
        print(json.dumps(SKIP_REASONS, indent=1))
    elif args.check:
        check(args.check)
    else:
        write_ranking()


if __name__ == "__main__":
    main()
