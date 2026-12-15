---
name: serpette-triage
description: Turns raw bloat signals into named, ranked refactoring hypotheses using a shared smell vocabulary. Use after serpette-scan in a serpette run, or when someone has scan output and wants to know what is worth fixing first.
---

# serpette-triage

Turn signals into hypotheses a human would recognise, and rank them so the expensive phases only run on what matters.

## Name each hypothesis

Use the terms in `../serpette-run/references/glossary.md` so issues read consistently across runs and people: shotgun surgery, divergent change, speculative generality, dead code, data clumps, duplicated knowledge (DRY), competing patterns, shallow modules, doc drift.

One finding per issue. Do not bundle several files or several smells into one hypothesis because they share a type: a single doubtful item would then hold back the safe ones, and how items get grouped is one more thing that differs from run to run.

A hypothesis is a claim that can be proven wrong, e.g. "`formatPrice` in `web/` and `api/` encode the same rounding rule; only the API version is used."

## Filters

**Rule of three.** Two similar pieces of code are not yet a pattern, and a shared abstraction built from two examples usually fits neither. With two copies, record the pair in the ledger and hold. Go ahead when there are three or more, when the copies have already drifted apart by accident, or when one copy is unused (that is dead code, and deleting it needs no abstraction).

**Part count (design for assembly).** Every file, module, layer and wrapper must justify existing separately. Ask of each candidate:

1. Does it change for a different reason, or at a different rate, than its neighbour?
2. Does it have to be separate (a runtime, deployment or ownership boundary)?
3. Does it need to be separate to be tested or replaced on its own?

Three "no" answers make it a candidate to merge into its neighbour or remove. This is how shallow modules and pass-through layers get found.

**Factor of safety.** Promote a hypothesis only when the evidence clears the bar with margin: two independent signals agree (for example a duplicate match and co-change in git history), or one signal is conclusive on its own (an exact copy, zero references). When the evidence can be read two ways, hold it in the ledger. A missed finding costs one more day; a wrong one costs trust in every later run.

## Take candidates in the script's order

Run `python ../serpette-run/scripts/rank.py` (path relative to this skill, run from the target repo root) before anything else. It groups the signals into candidates, orders them by things that can be counted (whether the copies disagree, parts of the system crossed, independent sources agreeing, files), and writes `.serpette/ranking.json`. The rule is in the script's docstring and nowhere else.

Work down that list from rank 1 until `max_deep_dives` candidates are marked to investigate (`all` means every candidate gets a decision). You do not reorder it and you do not promote a candidate, however strong it looks: in four runs where ranking was a judgement, six different findings were chosen. Your judgement goes into the filters. A candidate is passed over only for one of the reasons `rank.py --reasons` prints (same finding as a higher one, rule of three, new code, weak evidence, already in the ledger), and when unsure you do not skip: an investigation that rejects a finding costs less than a ranking nobody can predict. A decision record saying something is intended is not a reason to skip. Whether the record really covers this case is a judgement, so the finding is investigated, and the investigation rejects it and leaves that on the ledger for later runs.

**Reach.** Each candidate in the ranking has `reach`. `outside`: no file of it may be changed by this run; skip it with the reason `outside-reach`. `crosses`: some may and some may not; it can still be investigated, and its hypothesis issue must carry the line `Reach: crosses (outside: <file>, <owners>; ...)` copied from the candidate's `outside` list, with each owner in backticks so nobody is notified. Later phases stop on that line. When a candidate has `owners`, every hypothesis issue for it also carries a line `Owners: <file> <names>; ...` in the same form, so a report can be handed to the right team.

**New code is not dead code.** Something unreferenced that was added within `dead_code_min_age_days` (from the run plan; 14 by default) is more likely unfinished than abandoned. Hold it in the ledger with its author and date instead of proposing deletion. A new duplicate of existing code is still worth raising straight away.

**The fast lane has gone first.** Signals listed under `groups` in `.serpette/fast_lane.json` are already being removed: open no hypothesis for them. Signals under `held` are yours to judge as usual, and the reason given there is evidence.

Skip anything the findings ledger already holds unless the evidence has changed: an issue, open or closed, whatever its label (rejected, waiting for a person, waiting for a merge), or an entry in the ledger issue. Today's scan will report it again, because nothing is merged until a person merges it. If the evidence has changed, comment on the existing issue; do not open a second one.

## Output

Write `.serpette/triage.json`: one entry per candidate, in rank order, down to the last one you investigate.

```json
[{"rank": 1, "decision": "investigate"},
 {"rank": 2, "decision": "skip", "reason": "same-finding", "as": 1, "note": "the same pack table, listed as a constant"}]
```

Run `python ../serpette-run/scripts/rank.py --check .serpette/triage.json`. It refuses a missing decision, a skip without a listed reason and a note, and anything investigated out of order; fix the file and run it again.

Each candidate marked `investigate` becomes an issue labelled `serpette:hypothesis` (how to open one on this run's `platform` is in `../serpette-run/references/platforms/`), with its rank, the counts from `ranking.json`, its signals and supporting signals, and every candidate skipped above it with the reason, so a deviation from the script's order can be seen in the issue. Evidence from a `same-finding` candidate goes into the issue it names. Everything else worth keeping goes in the ledger issue. There is one, labelled `serpette:ledger`, for the life of the repository: if it exists, edit it, and never open another. Later runs read it with a script, so keep these sections:

- `## Queue`: the candidates below the last one you investigate, as a numbered list in the script's rank order, one paragraph each, starting with a bold title and naming the files. A script promotes from the top on later days, so do not open issues for queue entries yourself: add new entries where they rank, add new evidence to an entry in place, and leave lines that start "Promoted to issue" alone.
- `## Held`: candidates you passed over as `rule-of-three`, `new-code` or `weak-evidence`, each with what would release it.
- `## Rejected`: false positives and deliberate designs, with the reason, so they are not raised again.

## Account for every signal

A signal that ends up nowhere is lost without a trace, and nobody can tell a decision from an oversight. So every signal in `.serpette/signals.json` gets exactly one disposition, even the dull ones. The one exception is a signal marked `"lead": true`: the script never ranks it as a candidate and asks for no line for it. Write the ids of the signals behind each hypothesis issue and each ledger item into that issue's text (a line `Signals: S-1a2b3c4d S-5e6f7a8b`), so a later run can match them. Then write `.serpette/dispositions.txt`, one line per signal, in one of three forms:

```
S-1a2b3c4d issue 4
S-5e6f7a8b ledger
S-9c0d1e2f discard hotspot alone, no smell behind it
```

A signal that supports two issues goes to the one it supports most. When unsure between ledger and discard, choose ledger. Discard is for false positives, traps explained by a decision record, and context signals that are not findings (hotspots, co-change); the reason says which.

Run `python ../serpette-run/scripts/scan.py --account`. It refuses and names each signal that is missing, listed twice or badly recorded; fix those and run it again until it prints the counts. Run before the file exists, it lists every signal with its id, which is a convenient worksheet. Report the line it prints.
