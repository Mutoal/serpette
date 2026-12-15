---
name: serpette-scan
description: Reads a codebase for knowledge that is defined in more than one place (units, metrics, calendar rules, validation, data shapes), thin layers and near copies, after the mechanical scan script has run. Use as the scan phase of a serpette run, or when someone wants to find business rules duplicated across front end, back end and data models.
---

# serpette-scan

The scan has two parts, and you do the second.

1. **Mechanical checks** are done by `../serpette-run/scripts/scan.py` before you start: duplicate code, unused code and dependencies, dead dbt models, stale doc references, hotspots and files that change together. No model is involved, so they come out the same every time. Do not redo them or second-guess them.
2. **The reading pass** is yours: finding the same piece of knowledge written in more than one place. No tool can do this, because the copies share a meaning and not a text: a pack-size table in Python, a CASE statement in SQL and a constant in TypeScript.

## Method

Run `python ../serpette-run/scripts/scan.py --questions` (path relative to this skill) and answer every question, in the order given. The questions are fixed so that two scans of the same code look for the same things.

For each question:

- Search every part of the system: each top-level folder and each language, not only where you first find something. `.serpette/signals.json` has leads: files in different parts that change together, hotspots, and signals marked `"lead": true` (two definitions that share a name and little of their body). A lead says where to look and is never a finding by itself.
- Give one answer per concept. A question can have several: two metrics are two answers.
- List every place the concept is defined or computed, as `path:line`. Put first the definition the others copy or should follow, pointing at the line where it starts: the signal's id is built from the question and that first place, so the same concept keeps its id from run to run however it is worded.
- Decide whether the definitions agree. A field, case or check that one copy has and another lacks is a disagreement, even when everything they share matches. If they differ, find an input where they give different results, and run them if you can. That input is the evidence.
- If the concept is defined once, or the question does not apply to this codebase, still answer, with one place or none. "Checked, defined once" is a result.

When `.serpette/focus_files.txt` exists, the run is about those files only: an incremental run, or a vision narrower than the repository (`../serpette-run/references/scope.md`). Read them first and answer for the concepts they define or use, then search the whole codebase for the other places each of those concepts is written, and list them all. Do not go looking for concepts none of those files states: the person asked for a run about their own work, and the merge leaves such answers out (`outside_vision_left_out`).

If a lens in `../serpette-run/references/lenses/` matches the repo (front end, back end, data), read it for where such knowledge tends to hide in that stack.

Record what is there. Do not decide whether a duplicate is a problem, deliberate or worth fixing, even when a decision record says it is intended. Later phases judge; a scan that filters gives a different answer every time.

## Output

Write `.serpette/reading.json`, a list of answers:

```json
{"question": "units", "concept": "units per case by pack code",
 "places": ["backend/app/units.py:3", "frontend/src/utils/units.ts:2"],
 "agree": false,
 "evidence": "the TypeScript copy has no TRAY12; unknown codes fall back to 24 there and raise an error in Python"}
```

`agree` is true, false, or null when there are fewer than two places.

Then, from the root of the target repository, run `python ../serpette-run/scripts/scan.py --merge-reading .serpette/reading.json`. It refuses if any question has no answer or any place points at a file or line that does not exist; fix those and run it again. If it prints `leads_no_answer_covers`, read those files once more: they are duplicated or change together, and no answer of yours mentions both. Add an answer if they share a rule; leave them if they do not. It adds your findings to `.serpette/signals.json` with stable ids. Report the line it prints.
