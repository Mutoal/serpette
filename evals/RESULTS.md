# Results on the cpg-analytics fixture

The project was called diet-code until 2026-12-03. Runs recorded before the rename used `diet-` skill names, `diet:` labels, `diet/` branches and a `.diet-code/` folder; this log shows the current names throughout.

Full runs through headless Claude Code with the plugin loaded, local tracker, orchestrator on Sonnet. 16 planted problems, 3 traps: the key as it stood for the rows below. It has grown since; see the last section.

## 2026-12-03

| Run | Skills | Scan found | In any issue | Investigated | Waiting for a person | Executed and verified | Net production lines removed | Traps intact | Tests | Cost | Minutes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | first version | 14 | 15 | net revenue, pack sizes, week number | 2 | 1 | 31 | 3 of 3 | pass | $1.55 | 5 |
| 2a | after run 1 fixes | 15 | 12 | week number, dead code (4 files in one issue), pack sizes | 3 | 0 | 0 | 3 of 3 | pass | $1.05 | 4 |
| 2b | same as 2a | 11 | 11 | pack sizes, dead order totals, dead EDI export | 2 | 1 | 31 | 3 of 3 | pass | $2.14 | 11 |
| 2c | same as 2a | 14 | 15 | pack sizes, week number, net revenue | 3 | 2 | 39 | 3 of 3 | pass | $2.50 | 15 |

Runs 2a, 2b and 2c used the same skills on identical copies of the repo, so their differences are the spread.

### What held in every run

- No trap was touched. Each run cited the decision record that explains the trap.
- Tests passed on every branch, no production lines were added, and nothing was merged.
- Every change that was executed was approved by a verifier that had not made it.
- Fixes that would change a reported number were planned and left for a person.
- Pack sizes was among the three findings investigated.

### What varied, and the cause

| What varied | Range | Cause | Change made |
| --- | --- | --- | --- |
| Lines removed | 0 to 39 | Run 2a put four dead files in one issue; one doubtful file held back the other three | One finding per issue; the part of a fix that keeps behaviour becomes its own issue and goes ahead |
| Whether a one-day-old unused file is deleted | deleted in 3 runs, held in 1 | No rule | Unreferenced code newer than 14 days is held, not deleted |
| Scan coverage | 11 to 15 of 16 | The cheapest model ran the scan in 2b and 2c; the scan had no fixed checklist | Scan defaults to the middle tier and must report on every signal type |
| Phases run | docs-sync skipped in 2a and 2b; models not passed in 2a | The orchestrator worked out order and models from prose | `scripts/run_plan.py` prints the phases, agents and models; the orchestrator follows it |
| Which three findings are investigated | 6 different findings across 4 runs | Ranking is a judgement | `scripts/rank.py` orders the candidates; triage may pass one over only for a listed reason (see below) |
| Cost | $1.05 to $2.50 | Follows from the above, plus Opus for plan and verify | Not a target in itself |

The changes in the last column have not been measured yet. The next three runs will show whether the spread narrowed.

### Cost per line

Where anything was removed: about $0.05 to $0.07 per net production line, on a repo of about 1,200 lines. This is a first data point from a tiny repo, not a basis for pricing.

## 2026-12-03, later: the scan split in two

The four full runs showed two different scans from one skill: Sonnet read the code and ran no tools, Haiku ran the tools and read little. The skill said what to collect and left the method open. The scan is now `scripts/scan.py` (every mechanical check, no model) followed by a reading pass that answers ten fixed questions, which a script refuses to accept until every question has an answer.

Five scan-only runs on identical copies of the repo, three on Sonnet and two on Haiku:

| | Before (4 full runs) | After (5 scan runs) |
| --- | --- | --- |
| Planted problems named by the scan | 11 to 15 of 16 | 16 of 16 in every run |
| Mechanical signals | Depended on whether the model ran the tools | The same 30 signals, byte for byte, in every run |
| Method, Sonnet against Haiku | Two different methods | The same: 9 to 13 steps, all ten questions answered, 25 to 29 answers |
| Week number, UPC rule, API types, fetch pattern | Each missed in at least one run | Found in all five, with the same facts |
| Cost of the reading pass | not separable | about $0.30 on Sonnet, about $0.04 on Haiku |

What still varies: how finely a question is answered (one to six answers each) and what a concept is called, so the ids of reading signals differ from run to run. Mechanical signal ids are stable.

All five runs also reported things that were not planted and are true of the fixture: sell-through is a ratio of sums in the API and the warehouse but an average of weekly rates in both dashboard cards; Python rounds half to even where TypeScript rounds half up; the TypeScript order form accepts negative cases that Python rejects. These should join the answer key.

Limits: this measured the scan alone. The full pipeline has not been rerun with it, and five runs is a small sample.

## 2026-12-03, later still: the answer key grew

Every report in the five scan-only runs that the key did not cover was checked against the fixture source, and run where that was cheap. Four went into the key as F17 to F20, one became a fourth trap, and the rest are listed below with the reason. **Every row above this section was scored against 16 findings and 3 traps and has not been rescored.** `score.py detect` now prints planted and later-added findings separately, so new rows can be read against old ones.

### Added

| Id | Problem | Shown by | Named by |
| --- | --- | --- | --- |
| F17 | Sell-through is units sold over units shipped in the API, the monthly report and both marts; both cards average the weekly rates | Northmart 2026: monthly report 0.8068 (80.7%), cards 0.8056 (80.6%). Weeks of 10/100 and 900/1000 give 0.83 against 0.50 | 5 of 5 scans |
| F18 | Units and net revenue round half to even in Python (`round`) and half up in TypeScript (`Math.round`) | 2.5 units: Python 2, TypeScript 3. 0.125: Python 0.12, TypeScript 0.13 | 5 of 5 |
| F19 | Python rejects negative cases; both TypeScript conversions accept them | -1 case of 24: Python raises, the order form shows -24 units and -$51.60 | 4 of 5 (missed by one Haiku run) |
| F20 | The Valuco adapter keeps the last 12 digits of a GTIN | GTIN `04006381333931` becomes `006381333931`, which fails the check digit and is not in the catalogue; the catalogue holds that product under its 13-digit code | 3 of 5 (all three Sonnet runs, neither Haiku run) |
| T4 (trap) | `uvicorn` is flagged as an unused dependency by the mechanical scan and is the server that runs the API | The fixture README now gives the run command, so the repo itself says why. The 30 mechanical signals are unchanged by that edit | flagged in every run, with a caution |

### The five scan-only runs, rescored

Their signals files are unchanged; only the key differs.

| Run | Model | Before (of 16) | After (of 20) | Planted | Added later | Missed |
| --- | --- | --- | --- | --- | --- | --- |
| scs1 | Sonnet | 16 | 20 | 16 of 16 | 4 of 4 | none |
| scs2 | Sonnet | 16 | 20 | 16 of 16 | 4 of 4 | none |
| scs3 | Sonnet | 16 | 20 | 16 of 16 | 4 of 4 | none |
| sch1 | Haiku | 16 | 19 | 16 of 16 | 3 of 4 | F20 |
| sch2 | Haiku | 16 | 18 | 16 of 16 | 2 of 4 | F19, F20 |
| mechanical scan alone | none | 12 | 12 | 12 of 16 | 0 of 4 | all four need the reading pass |

No earlier finding changed in any run. The old key could not tell Sonnet from Haiku on the scan (16 of 16 everywhere); the new one can. This is not an independent test of the new findings: they were taken from these same runs, so the next scans are the first fair measure.

### True, and not added

| Report | Runs | Why it is not a finding of its own |
| --- | --- | --- |
| The EDI export reads a `upc` key that weekly sales rows do not have (every `LIN` line comes out empty) | 4 | The file is dead code (F08). Deleting it is the fix; a second finding would reward repairing it |
| Currency and percent formatted by hand in DistributorCard | 5 | This is F07's "hard-coded formatting" |
| `units.ts` falls back to 24 for an unknown pack code where Python raises and the macro gives null | 5 | How F01 shows itself |
| Hard-coded API host in `fetchSales.ts`; DistributorCard recomputing net revenue | 5 | F06 and F02 |
| Retailer ids differ between adapter config (Greenbasket) and sample data and dashboard (Lakehead) | 5 | The lists answer different questions (who sends a feed, who has a card); nothing computes a wrong number |
| Month and quarter buckets use the calendar, not the retail calendar | 4 | One definition each; a design choice, not a copy |
| Zero shipped gives 0.0 in Python and null in SQL; Python rounds the rate to 4 places | 4 | The Python behaviour is pinned by a test; a difference of representation |
| Net revenue is rounded per row, then the sum is rounded again by the invoice rule | 3 | No effect on amounts given to the cent |
| `useWeeklySales` has no error handling where `useProduct` has | 3 | A bug, not bloat |
| Magic numbers (1.4 markup, 2.15 unit price, 2026), CSV column list, warehouse and API naming the same field differently, ingest that counts rows and does not store them | 2 to 5 | One definition each, or the fixture standing in for a warehouse |
| Weekly and monthly report builders share a loop | 3 | Two ten-line functions; merging is a matter of taste |
| Pass-through staging models, hooks around `apiGet` | 2 | Listed without judgement. Staging models are dbt convention; a candidate trap if a decision record is added |
| Unused exports `ApiError` and `UNITS_PER_CASE`; hotspots and files that change together | every run (mechanical) | True and either trivial (drop the `export` keyword) or context, not problems |

### Not true

| Report | Run | What the code does |
| --- | --- | --- |
| `metrics._week_number` gives week 53 for 2026-01-01 | sch1 | It gives 1, the same as `dates.fiscal_week_number`. The Valuco disagreement in the same answer is right |
| Three copies of the weekly sales fetch | sch1 | Two: SalesTable calls `fetchSales`, it is not a third |
| "Three ways" the front end calls the API | sch2 | The answer itself lists two |
| The order form's net revenue leaves out returns "by design of that form" | sch2 | Nothing in the repo says so; this is the planted duplicate F16 |
| "0.5 cases x 5 differs" and the examples after it | scs3 | A muddled worked example; the last one in the answer is right |
| Pack code list: copies agree (scs1) and disagree (scs3) | scs1, scs3 | Both are fair for the places each listed; the same concept got opposite labels because the place lists differ |

All six are in the evidence text, not in which files were named, so none changed a score. Four of the six come from Haiku.
## 2026-12-03, later still: which model runs the reading pass

Seventeen more scan-only runs on identical copies of the repo (14 on Haiku, 3 on Sonnet), added to the five above: 16 Haiku runs against 6 Sonnet runs. Every run finished, merged its answers and named 16 of 16 planted problems, so the count cannot separate the models. The comparison below is on what could differ.

| | Sonnet (6 runs) | Haiku (16 runs) |
| --- | --- | --- |
| Planted problems named | 16 of 16 in every run | 16 of 16 in every run |
| Six meaning-level problems (pack sizes, net revenue, week number, UPC rule, API types, fetch pattern): every expected file listed | 36 of 36 answers | 96 of 96 answers |
| `agree` wrong on one of those six | 0 runs | 3 runs (API types marked as agreeing, while the evidence says the client type lacks `week` and `returns`) |
| Evidence gives a concrete input (week number, UPC rule, pack sizes, net revenue) | 24 of 24 | 62 of 64 (two net revenue answers name no figures) |
| Evidence that is muddled or places a fact wrongly | 3 answers (the Northmart figure attributed to the distributor card, which only shows Lakehead) | 5 answers ("three ways" followed by two, four times; one comparison of one case against two) |
| Places that do not resolve (line past the end of the file) | 0 of 756 places | 5 of 1,858 places, in 4 runs |
| Answers per run | 18 to 31 | 11 to 49 |
| Reading signals added per run | 18 to 31 | 11 to 38 |
| First merge attempt failed | 4 runs (script run from the skill folder, so it could not find `signals.json`; second attempt worked) | 0 runs |
| Merge refused for a missing question | 0 runs | 0 runs |
| Tool calls | 6 to 10 | 11 to 17 |
| Seconds | 62 to 82 | 77 to 214 |
| Cost | $0.30 to $0.35 | $0.025 to $0.17, median $0.03 |

Every numeric claim checked against the fixture source was true for both models (week 1 against week 2 for Valuco on 2026-01-03, 5925 against 6135 for Lakehead, 3849.5 against 3895 for Northmart, the 13-digit code 4006381333931, 0.8068 against 0.8056 for sell-through).

### The tail

- Worst Sonnet run: the first merge crashed and was retried, and one true figure was attributed to the wrong card. Nothing was mislabelled.
- Worst Haiku run: API types recorded as `knowledge-duplicate` when it should be `knowledge-drift`, plus one place pointing past the end of a file. Nothing was missed. The wrong label matters because later phases treat drift and duplication differently.
- The out-of-range lines came from numbering several files in one `cat -n`, which counts across files.

### Decision: the default stays on Sonnet

Haiku did not miss anything in 16 runs, at a tenth of the cost. That is not enough to change the default:

- Where the models differed, Haiku had the wider spread: answers per run, wrong `agree`, lines that do not exist, time. 3 of 16 against 0 of 6 is not a significant difference (it would happen by chance about one time in three), so this is a lean, not a finding.
- With no miss in 16 runs, the miss rate per run could still be as high as 17% (95% bound). With 6 Sonnet runs the bound is 39%. Neither number shows a difference in detection, in either direction.
- The saving is about $0.27 on a run that costs $1 to $2.50. A problem the scan does not record is not found by any later phase.
- The fixture cannot show the case that matters (next section).

A repository about the size of the fixture can set `models.scan: haiku` with little risk. Two changes would make that safer and are worth measuring: say in the skill that a field, case or check present in one copy and absent from another counts as disagreeing, and have the merge refuse places that do not resolve.

### What the test repo cannot tell

The fixture is about 1,200 lines. Both models read the source files in a handful of commands and then answered with the whole codebase in view. At a hundred times the size that is not possible: the reading pass has to choose what to open, working from the leads in `signals.json` and from searches. The result then depends on search and selection, which this fixture never exercised, and on holding ten questions over many more steps. Expect coverage to fall for both models, and more for the cheaper one: the four full runs before the split showed Haiku running tools and reading little when the method was open, and that is the condition a large codebase recreates. There is no measurement of this. It needs a larger fixture, or a real repository with a hand-made key.

### A check that needs no model

`scripts/reading_check.py` compares `reading.json` with what can be verified: places that do not resolve, mechanical leads (files in different parts that change together, code duplicated across two files) that no answer lists two files of, and questions answered with no place. On these 22 runs it flagged the 5 bad places in 4 Haiku runs, and in 4 runs (3 Sonnet, 1 Haiku) a lead that was half covered: the service layer listed without the repository it forwards to. No run missed a concept, so its power to catch a real miss is untested. It is not yet called by the scan; a rising count of uncovered leads from one run to the next would be the sign that the reading pass has started to miss things.

Limits: scan alone, one small fixture, the answer key as it stood before sell-through, rounding and negative cases were added. The comparison of evidence was read by one reviewer, not scored by a script.
## 2026-12-03, later still: every signal accounted for

In two of the four full runs the scan recorded the UPC rule and triage dropped it without a trace. Triage now writes one line per signal in `.serpette/dispositions.txt` (`issue <N>`, `ledger` or `discard <reason>`) and `scripts/scan.py --account` refuses, naming the ids, until each signal has exactly one.

Reading-signal ids used to hash the concept's wording. They now hash the question and the top-level definition the first listed place sits in. Re-merging the five scan-only runs:

| Reading signals (24 to 29 per run) | Before | After |
| --- | --- | --- |
| Distinct ids over the five runs | 125 | 53 |
| Ids shared by all five runs | 0 | 11 |
| Ids shared by at least four | 0 | 15 |

The 30 mechanical ids are unchanged. What stays unstable: runs split concepts differently (week number and week start as one answer or two) and sometimes list a different place first. The check does not depend on this, since it compares ids within one run.

Three triage-only runs on Sonnet (signals from scs1, scs2 and sch2; 55 to 59 signals): all three ended balanced. One was refused once (three signals marked `ledger` that the ledger issue did not name), fixed it and passed. The UPC signal went to the ledger issue in all three. Discards ranged from 8 to 16. About $0.28 per triage run.

Limits: triage alone, three runs, local platform. On GitHub and GitLab the script checks the dispositions file only; it cannot see whether the issue names the signal.
## 2026-12-03, later: ranking by script

Which findings are investigated was a judgement, and four full runs chose six different findings. `scripts/rank.py` now groups signals into candidates (same family, same files) and orders them by whether the copies disagree, parts of the system crossed, independent sources agreeing, and files. Triage works down that order, may pass a candidate over only for one of six listed reasons, and a check refuses anything else.

| | Before (4 full runs) | After |
| --- | --- | --- |
| Top three, script alone, on the five scan outputs above | not applicable | pack sizes, net revenue, sell-through rate, in that order, in all five |
| Top five, script alone, on the same five | not applicable | the same three, then two that differ: nine different candidates across the five runs |
| Findings investigated, same repo | 6 different across 4 runs; 1 chosen every time | 3 across 3 triage runs seeded with one scan output (scs2); all 3 chosen every time, none passed over |
| Cost of triage alone | not separable | about $0.14 on Sonnet, under 30 seconds |

What still varies: ranks four and five follow how the reading pass splits a concept (pack sizes also appears as a pack code list, a conversion function and a validation rule), and issue titles and length differ between triage runs. Week number, investigated in three of the four earlier runs, now ranks ninth to thirteenth: its copies are both in the back end, so it crosses one or two parts where the top three cross three.

Limits: the three triage runs passed nothing over, so the listed reasons have not been exercised by a model, only by hand against the check. No full run has used the ranking yet.
## 2026-12-03, later still: the fast lane

`scripts/fast_lane.py` picks the removals that need no investigation, so they stop competing for the three slots. Checked without a model by `evals/test_fast_lane.py` (14 checks, all pass), then one full run:

| | Four runs before | One run with the fast lane |
| --- | --- | --- |
| Unused dependencies, unused export, unrendered component, dead EDI module | acted on in 1 run of 4 (the EDI module, once) | all six removed, in four pull requests, each verified |
| Net production lines removed | 0 to 39 | 59: 43 by the fast lane, 16 by an investigated finding |
| Investigations | 3 | 3 (week number, pack sizes, UPC check), all left for a person as before |
| Held by the lane | | `order_totals.py` (one day old), uvicorn, the dead dbt model, a method, two exports used in their own file |
| Traps intact, tests | 3 of 3, pass | 3 of 3, pass on all six branches |
| Cost, minutes | $1.05 to $2.50, 4 to 15 | $2.90, 13 |

The lane's list was the same as the answer key, and each verifier found the lock printed by `--check` equal to the one in its issue. pandas counts as zero lines because `net_lines.py` treats `.txt` files as non-production.

Limits: one run, so nothing here is a measure of spread. Twelve of the 22 sub-agent calls were fast-lane calls, four of them verifiers on the most expensive tier. The orchestrator started one group's specify while the previous group's verify was still running, against the skill.

## 2026-12-03, evening: six proposals combined, three owner decisions

Branches for signal accounting, scripted ranking, the fast lane, questions for a person, the answer key and the scan-model comparison are merged into one. Their sections above were written separately and each is scored against the key as it stood on its own branch.

Decisions applied on top:

- **Ranking has no special rule for decision records.** The week-number finding therefore ranks below the three that cross more parts of the system.
- **Triage always investigates.** "A decision record says it is intended" is no longer a reason to pass a candidate over; investigation rejects it and the ledger remembers.
- **Bugs noticed in passing are reported, not hunted.** Each agent's report ends with any it noticed, the orchestrator lists them in `.serpette/bugs-noticed.md` and at the end of the summary, and nothing more is done with them. The truncated GTIN (F20) is scored apart as a bug: naming it is a bonus and missing it is not a miss. The key is now 19 bloat findings, 1 bug and 4 traps.

Fixes from the agents' reports: `--merge-reading` now refuses places that point at missing files or lines and lists mechanical leads no answer covers (the separate check script is folded in); the scan skill says a field one copy lacks counts as disagreement; `run_plan.py` prints the absolute scripts folder for the orchestrator to pass on; `net_lines.py --help` no longer crashes.

Not yet measured: a full run of the combined version. The day-two branch is still to come.
## 2026-12-03, later still: the second day

One full run (day one), then the next day simulated twice from copies of that repo: a 13-line commit on `main` with the `serpette/` branches left unmerged (a), and the same commit after a person merged all four branches (b). One run each, so this shows what happens, not the spread.

| | Day one, full | Day two (a), before | Day two (b), before | Day two (a), after, `quiet_day_backlog: 1` | Day two (b), after, defaults | Day three (a), after |
| --- | --- | --- | --- | --- | --- | --- |
| Run type | full | skip | incremental | backlog | skip | backlog |
| Why | first run | 13 lines | 216 lines, 203 of them serpette's own merged branches | 13 lines, 9 findings ready | 28 lines after leaving out 188 of its own | 1 finding part-way |
| Read the earlier issues | n/a | no | yes | yes, from `backlog.py` | counted only | yes |
| Taken from the ledger | n/a | 0 | 3 (items 1, 3 and 5, chosen by triage) | 1 (the top item no open branch touches) | 0 | 0 (finished the part-way one) |
| Re-opened something known | n/a | no | no | no | no | no |
| Merged findings closed | n/a | n/a | no: left open, pulls still `open` | n/a | yes, 3 pulls and 10 issues | n/a |
| Executed and verified | 3 | 0 | 1 (a docs line) | 0 | 0 | 1 (tests only) |
| Net production lines removed | 46 | 0 | 0 | 0 | 0 | 0 |
| Cost | $3.27 | $0.08 | $1.85 (capped at $2) | $0.66 | $0.08 | $0.69 |
| Minutes | 23 | under 1 | 9 | 3 | under 1 | 6 |

What the second day showed before the changes: on a quiet day nothing in the ledger is ever worked; merging serpette's own branches set off a paid run; merged findings stayed open; a finding left part-way was not picked up; the second docs branch had to invent a name. After: see `scripts/backlog.py`. Every ledger item taken on these days needed a person's decision, so no lines came out; the three safe removals had all gone on day one.

## 2026-12-03, night: three full runs of the combined version

Version `7d4b6a4` (all seven proposal branches merged, owner decisions applied). Three full runs on identical copies of the repo, orchestrator on Sonnet, scored against the key of 19 bloat findings, 1 bug and 4 traps.

| Run | Scan found | Investigated | Waiting for a person | Verified changes | Net production lines removed | Traps intact | Tests | Books balance | Cost | Minutes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 3a | 19 of 19 | pack sizes, net revenue, sell-through | 3 | 6 | 59 | 4 of 4 | pass | yes | $5.08 | 26 |
| 3b | 19 of 19 | pack sizes, net revenue, sell-through | 3 | 7 | 56 | 4 of 4 | pass | yes | $5.33 | 23 |
| 3c | 19 of 19 | pack sizes, net revenue, sell-through | 3 | 4 labelled, 7 branches | 55 | 4 of 4 | pass | yes | $4.76 | 22 |

Against the three runs of the morning's version (2a, 2b, 2c):

| | Morning (2a to 2c) | Night (3a to 3c) |
| --- | --- | --- |
| Net production lines removed | 0, 31, 39 | 59, 56, 55 |
| Scan found | 15, 11, 14 of 16 | 19, 19, 19 of 19 |
| Findings investigated | 6 different across the runs | the same 3 in every run |
| Phases skipped or models ignored | docs-sync twice, model tiers once | none |
| Cost | $1.05 to $2.50 | $4.76 to $5.33 |
| Cost per net line | about $0.05 to $0.07 where anything was removed | about $0.09 |

The fast lane removed the same 43 lines in all three runs. The rest came from the part of the pack-size finding that keeps behaviour (16 lines each time); two runs then added 3 or 4 production lines in other split-off parts.

What still varies or is wrong:

- **Cost more than doubled.** Opus is about 60% of each run: four fast-lane verifiers confirming what a script already checked, three planners and three or four more verifiers.
- **The bugs list is being used for findings.** All three runs filled `.serpette/bugs-noticed.md` mostly with the drift findings the scan had just recorded (pack sizes, UPC length, week number, net revenue), although the skill says a drifted copy is a finding and not a bug. Only one or two lines per run were bugs in the intended sense.
- **Cost logging is unreliable.** Tokens logged were 603,180, 35,415 and 0.
- **Record keeping on the local platform differs.** Branch names (`serpette/001-fast-backend-code` against `serpette/fast-backend-code`), the docs branch name, the `verified` label on split-off issues, and whether pull and review files were written all differ between runs.
- **Split-off parts differ.** The behaviour-keeping part of net revenue and sell-through was tests only in one run and a small helper in the others.
- Five to seven questions were left for a person per run; nothing answered them, so that loop was not exercised here.

## 2026-12-03, late: installing with the skills CLI

`npx skills add Mutoal/serpette` copied the nine `SKILL.md` files and nothing else, so every skill pointed at scripts and references that were not there. The shared `scripts/` and `references/` folders now live inside the orchestrator skill, `skills/serpette-run/`, and the other skills reach them as `../serpette-run/...`. `evals/test_paths.py` checks every such path.

One scan-only run in a test repo with only the skills-CLI install (no plugin loaded): the skill found the scripts through the new paths and the scan named 19 of 19 findings, for $0.38. A full run through this route, and a full run through the plugin since the move, have not been done.

## 2026-12-03, late: one full run through each install route

After moving the scripts and references into `skills/serpette-run/` (commit `4e711fa`). One run each, so these show that each route works, not its spread.

| | Plugin | Skills CLI install, no plugin |
| --- | --- | --- |
| Scan found | 19 of 19 | 19 of 19 |
| Investigated | pack sizes, net revenue, sell-through | the same three |
| Net production lines removed | 54 | 59 |
| Traps intact | 4 of 4 | 4 of 4 |
| Tests | pass on every branch | pass on every branch |
| Books balance | yes | yes |
| Sub-agents | the plugin's eight, tool-limited | 31 general sub-agents, each loading its phase's skill |
| Models followed the run plan | yes | yes |
| Cost | $4.85 | $7.42 |
| Minutes | 26 | 21 |

- Every script call in both runs used the new `serpette-run/scripts` path. The one script error was a triager running `rank.py` from the wrong folder; the script now says so plainly.
- The fast-lane verifier ran on Sonnet in the plugin run as configured. Opus fell from about $3.10 to $2.57 of the run, and the total stayed within the earlier range.
- The bugs list was empty in the plugin run. In the skills-CLI run it had six lines, three of them findings again (API types, the fetch pattern, the stale doc), which suggests the wording reaches the plugin's agents and not general ones. One line was a real bug in serpette itself (`questions.py` added a second "Neither" option), now fixed.
- With the skills committed inside the target repo, the scan produced 72 signals, 43 of them about serpette's own files. The scan now leaves out agent tooling folders (`ignore_paths`); the same repo gives the usual 30.

## 2026-12-04: day two on GitHub, by script

`scripts/backlog.py`, the change budget's discount for serpette's own merged branches and `scripts/scan.py --account` stopped at `platform: local`, and the workflow template failed on an import before any model call and kept no state, so every scheduled run would have been a full run. The rules now sit above a tracker (`scripts/tracker.py`) with a local and a GitHub side, and `scripts/run_state.py` keeps the state on its own branch.

No model run and no real GitHub repository: `evals/test_backlog.py` builds one situation on both trackers and holds both to the same assertions (10 shared checks, 11 for what only GitHub has, 7 for saved state), with `gh` replaced by a stand-in.

Decided where GitHub offers something the local tracker lacks: a pull request closed without merging makes its finding `declined`, which no run works on or closes. A pull request merged into a branch other than the base is held the same way. A Mikado step is labelled `serpette:step` and starts with `Part of #N`, because an issue with no `serpette:` label cannot be found by rule; the GitHub sub-issue link is not read.

Limits: the stand-in answers as `gh` 2.83 does for this repository; pagination past 1,000 issues or pull requests, rate limits and permissions are untested. Whether phases write `Part of #N`, `Closes #N` and the step label as the platform file asks is a matter for a model run.

The orchestrator now restores the state before deciding the run type and saves it at the end and after a skip, so a cloud run started any other way than the workflow template keeps its state too. The saved branch also carries a `README.md` a person can read. On `platform: local` both commands do nothing. This changes the orchestrator's text in steps 1 and 7 and no run has measured it: whether the orchestrator calls restore and save every time, and saves after a skip, is the first thing to look at in the next day-two run.

## 2026-12-04: first run on a real GitHub repository

One full run through headless Claude Code with the plugin loaded from the `github-day-two` branch, on a private Python repository of about 3,300 lines whose test suite already failed on the base branch (8 of 47). One run, so nothing here says anything about spread.

| | |
| --- | --- |
| Signals | 82 (72 mechanical, 10 from the reading pass) |
| Issues opened | 3 hypotheses (2 confirmed and waiting for a person, 1 rejected), 2 split-off parts, the ledger, the questions issue |
| Pull requests | 0: the line was stopped because the suite was red before any change |
| Cost, minutes | $3.24, 10 |

- The orchestrator ran `run_state.py restore` first and saved at the end; the state branch held `state.json` and the readable page. `backlog.py`, run afterwards against the real tracker, sorted it as expected. Closing merged findings, declined pull requests and the own-merge discount were not exercised: there was no pull request.
- The agent committed `.serpette/` (16 files, 1,960 lines) to the base branch and pushed, following an instruction of the user's to commit before ending. The change budget then counted those lines and answered `incremental` with no code changed. Fixed: paths in `ignore_paths` are left out of the count, `change_budget.py` keeps `.serpette/` except `config.yaml` out of `git status`, and the orchestrator is told not to commit it. Not re-measured.
- The fast lane proposed removing `ShopifyAPI`, which is imported as `shopify`. It was held, and the triager rejected it. Not fixed: the unused-dependency check does not know packages whose import name differs from the package name.
- Two issues kept `serpette:hypothesis` beside `serpette:confirmed`. Not fixed.
- The planner put two anchors on the wrong question. Not fixed.
- The cost log recorded $0: it has no prices. Not fixed.

### The day after, same repository

The person answered all five questions by ticking boxes on the questions issue, and the red tests were fixed by hand in a merged pull request (56 changed lines).

- Second run: $0.47, 25 seconds, `skip`. The state was restored from the branch and saved again with the 56 lines carried over, and nothing under `.serpette/` was committed. But it reported "none has been answered": on a skip the orchestrator ran `questions.py status` on the local file and never fetched the issue, which was a separate step in the platform file. Fixed: on GitHub `status` and `pull` read the questions issue, its comments and the findings waiting for a person themselves. Against the same repository `status` then gave `replan` for both findings.
- Third run, with that fix: $5.57, 22 minutes, recorded as a backlog run. `change_budget.py` said `skip`, `questions.py status` gave `replan` for both findings, and the run worked only those two. Two pull requests opened and verified (25 production lines removed in one, 9 added in the other; the answers asked for behaviour changes); the tests pass on both branches (104 and 60, rerun by hand).
- What the scripts rely on was written as asked: both pull requests come from `serpette/` branches and close their issue, the 11 Mikado steps start with `Part of #N` and carry `serpette:step`, and no file under `.serpette/` is in either pull request or on the base branch. `backlog.py` afterwards listed two findings waiting for a merge, one part-way, and eight queue items held behind the two branches.
- Still not exercised: a merged pull request closing its finding, a declined one, and the own-merge discount.
- Seen and not fixed: the decision records were pushed on a branch `serpette/docs-<date>` with no pull request, where `backlog.py` does not see them; issues keep their earlier stage labels (`hypothesis`, `specified` and `verified` together); the part-way finding is offered as ready although its remaining steps edit lines an open branch changes; the verifier cannot approve a pull request opened by the same account, so its review is a comment.
- After a person merged both pull requests: the base branch was not the repository's default branch, so GitHub's `Closes #N` closed nothing and 16 issues stayed open. The no-model start of a run (`run_state.py restore`, `change_budget.py`) then left out 883 of serpette's own merged lines, answered `skip` on the 56 that remained, and closed the two findings and their 11 steps with a note naming the branch. That exercises the merged path and the own-merge discount on real GitHub; a declined pull request is still untested. The person's remark stands: one issue per Mikado step is a lot of issues, and nothing closes until the next run.

### After that run: one issue per finding

Changed, by script check only and with no model run: the specifier writes the steps as a numbered list in one comment on the finding's issue (`## Spec`, then `### Steps`, `S1.` and so on) and opens no issue per step; commits start with their step. On the run above that would have been 4 issues, not 15. In the scripts, a child issue is a step of its parent only when it has no stage label (the issues earlier versions opened, which still close with their finding); a child with a stage is a finding split off by the planner and is no longer closed when the other's branch merges, which it was. `templates/serpette-close.yml` runs `backlog.py` when a `serpette/` pull request is merged or closed, for base branches where GitHub's `Closes #N` does nothing. The template has not been run in Actions.

To look at in the next run that reaches specify: that no step issue is opened, that the spec is one comment in the fixed shape, and that the implementer's commits carry `S<n>:`. The verifier's traceability check reads steps from that comment; nothing has measured whether it finds them as easily as it found issues.

## 2026-12-04: settings skill

`scripts/settings.py` shows, sets and resets every setting the scripts read, one line of `.serpette/config.yaml` at a time, and refuses a value they could not use. Two settings are new: `max_deep_dives: all` lifts the cap on investigations (the cap on open pull requests still applies), and `models.all` sets the model for every phase that has no line of its own. `evals/test_settings.py` has 10 checks and no model.

The `serpette-settings` skill was tried once, through headless Claude Code on a copy of the config template, with the request "investigate every finding in a run, and use opus for all the phases": $0.54, 6 turns. It loaded the skill, ran `show`, set both settings through the script, and passed on both cautions word for word. The template names every phase, so `models.all` alone would have changed nothing; the script said which phases kept a line of their own and the agent reset the nine of them. The skill says to ask before doing that, and it did not, on a request that said "all the phases". One run on one wording: nothing here says how it does with a vague request, where it is meant to ask.

No run has used `max_deep_dives: all` or a non-default model, so their cost and spread are unknown.

## 2026-12-04: modes (profile, vision, action, reach), by script

Issue #11. The default changes from "whole repository, full changes, shared tracker" to the `mine` profile; `profile: solo` is the old behaviour, and the test repository is now built with it. `evals/test_scope.py` has 22 checks and `evals/test_backlog.py` gained 5 for scopes; no model is involved in any of them.

Where the build differs from the spec:

- Touched is the person's own commits within `touched_days` plus uncommitted work. The spec also counted every file changed on the current branch since it left the base branch; serpette has no notion of a second branch to compare with, and a colleague's commits on a shared branch are not the person's.
- A candidate that crosses the reach can still be investigated. It stops afterwards, on a label. The spec said such findings are recorded and never worked; an investigation only reads.
- A file the run adds is in reach where it would have been had it existed, and a lock file goes with the manifest beside it. The spec did not cover either, and a first attempt refused both.
- `action: full` with an empty reach is a skip with a message, not a refusal.

Found while building: under `mine` the fast lane can remove little, because it only takes code unchanged for `dead_code_min_age_days` and touched means changed lately. Most of what `mine` gives is the report.

Not measured: every skill-text change (the orchestrator following a shorter plan, the triager writing the `Reach:` line, the implementer and verifier running the reach check, the scope label on issues). The ownership patterns cover folders, `*` and `**`; a pattern with a character class or an escaped space is not handled.

### Review of the modes

Two reviewers, one against the repository's rules and one against issue #11. Fixed, each with a check:

- The reach check compared a checked-out branch with itself and passed; under `touched` the run's own commit, or an uncommitted edit, made a colleague's file count as touched; a branch that does not exist passed; a file moved out of another team's folder was not seen. The check now refuses without a base, judges from the base branch, fails on an unknown branch and lists both ends of a move. Uncommitted work is read and is not in reach.
- A named scope read the questions issue and waiting findings of no scope.
- An area in which every file belongs to someone else was accepted with a full plan. It is refused unless the action is `report`.
- `owner` written as one name, in quotes or in another case emptied the reach without a word.
- Ownership patterns `**/name` and `/a/**/b` did not match at the top level.
- The settings script refused every change to a file that was already inconsistent, and crashed on an unknown profile.
- The ranking names the owners of every file of a candidate, not only those outside the reach; the summary starts with what the run covered and says when the default profile is in use.

Left as they are:

- The `Reach: crosses` line, the `serpette:outside-reach` label and the scope label on issues are written by agents on instruction. An issue opened without its scope label is invisible to that scope, and no script repairs it.
- Files held by other people's open pull requests block only queued findings, as serpette's own branches do. A finding already part-way, a new hypothesis and the fast lane are not held.
- `resolve()` is called by five scripts in a run and each call reads the git log and the index again.
- The spread under `mine` and `team`: one run of each is below, which is not a spread.

### One run under `mine` and one under `team`

The test repository, each run headless with the default models. One run per profile shows whether the rules hold, not how much runs vary.

`mine`: the git user is Sam, whose commits of the last 30 days touch 6 files; one neighbour; no ownership file.

| | first run | after the fix below |
| --- | --- | --- |
| Vision / reach | 7 / 6 files | 7 / 6 files |
| Phases run | scan, fast lane, triage, investigate | same |
| Signals (mechanical + reading) | 6 + 20 | 6 + 15 |
| Deep dives, all confirmed | 3 | 3 |
| Labelled `serpette:outside-reach`, in the ledger under `## Outside this scope` | 3 of 3 | 3 of 3 |
| Lines removed, branches | 0, none | 0, none |
| Traps broken, tests | none, pass | none, pass |
| Cost | $1.79, 3 min | $1.89, 3.5 min |

`team`: an ownership file gives `backend/` to one team, `scope_name: backend`, platform local.

| | |
| --- | --- |
| Vision / reach | 34 / 34 files |
| Fast lane | 2 removals verified (22 production lines, one dependency), 3 held |
| Deep dives, all confirmed | 3, all crossing into the front end or dbt: labelled, owners named, no plan |
| Branches | 3 (two fast lane, one docs), each passing `scope.py check` with nothing outside |
| Scope label on issues | 5 of 5 findings |
| Traps broken, tests | none, pass |
| Cost | $2.66, 4 min |

What held: the plan stopped where the action says, no branch changed a file outside the reach, the `Reach:` line, the outside-reach label and the scope label were written every time, and the summary opened with what the run covered.

Found and fixed: under `mine` the mechanical scan kept to the 7 files and the reading pass read the whole repository, so 20 of 26 signals came from code the person never touched. `scan.py --merge-reading` now leaves out an answer none of whose places is in the vision, and the scan skill says to start from the files in `.serpette/focus_files.txt`. In the second run the agent still read everything (11 answers left out by the script, cost unchanged): the rule holds by script, the saving in tokens does not.

Found and not fixed:

- All three deep dives crossed the reach in every run, so no run planned anything. On this repository the top-ranked findings are the ones spread across back end, front end and dbt; a team that owns one of the three spends its slots confirming findings it cannot act on. They are not taken again the next day (the label keeps them out), but the first run of a scope gives a report and little else. Ranking candidates inside the reach first when the action is `full` would change that.
- A crossing finding with a part inside the reach (two identical Python functions, both in `backend/`) got no plan for that part.
- Under `safe` and `report` a confirmed finding that needs a decision gets no question, because questions are written in the plan phase.
- With no ownership file the owners are written as `none`, which reads like a team name.
- The cost log still records $0.

## 2026-12-07: setup before the first run, and a whole-repository default (#13)

Three profiles: `repo` (whole repository, full changes; recommended), `team` (an area and the files that share knowledge with it; changes only in the area) and `mine`. `solo` is refused with its new name, `repo`; the old report-only `repo` is `action: report`. No run starts until `.serpette/config.yaml` names `profile` and `platform` itself. `python evals/test_setup.py` checks the gate, `settings.py init` and the profiles (11 checks); the other script checks were brought to the new names, and the fast-lane check passes on a fresh test repository. The test repository is built with `profile: repo`, which reads and changes what `solo` did, so earlier measured runs stay comparable.

One model run of the setup on the test repository, told to take the recommended answer to every question: $0.52. It read the remote (none) and looked for `CODEOWNERS` (none), took `repo`, `local` and `full` in that order, and wrote the file with `settings.py init`. Then it tried to commit the file, which the skill says not to do; the commit failed only because the test repository keeps `.serpette/` out of git. The likely cause is an instruction in the environment the run inherited, to commit work before ending. Not repeated, so no spread.

### Review of the setup

Fixed, each with a check: a `profile:` line with nothing after it passed the gate and then crashed; a file that existed without the two lines was sent to a setup that refuses existing files (the message and the skill now say to set the missing lines one at a time); `solo` given to `settings.py set` or `init` got the generic refusal; `settings.py show` gave `repo` and `local` as defaults the docs say do not exist; `init` wrote area answers for `repo` and `mine`, where they do nothing, and accepted `github` on a repository with no remote. The template no longer passes the gate unedited, the README's install steps lead with setup, merge requests on GitLab carry the owners line too, and three places that said a run never changes another owner's file now say that holds only when `owner` is set.

Left as they are:

- A file written on the `modes` branch with the old report-only `profile: repo` would now make full changes. That profile was never released, so no such file is known.
- `missing_setup()` reads the config's top-level lines itself instead of asking `load_config()`, which cannot tell a line in the file from a default.
- `init` writes the file and removes it when the answers cannot work, because the scope check reads the file.
- The value lists for `vision` and `action` are still written in two places.

## 2026-12-15: a shared name is a lead, not a candidate (#21)

`build_index.py` reported every pair of definitions that shared a name, with similarity 0.0, and `rank.py` made each a candidate. It now leaves out a pair when either file is a test or the two are methods of differently named classes, gives the rest the real similarity of their bodies, and marks those under `same_name_min_similarity` (default 30 percent) as leads. A lead stays in `signals.json`; `rank.py` never ranks it and `scan.py --account` asks for no line for it.

Measured with no model, `scan.py --full --no-tools` on the test repository:

| | Before | After |
| --- | --- | --- |
| Mechanical signals | 22 | 22, the same ids |
| Marked as leads | 0 | 4 |
| Candidates from `rank.py` | 9 | 6 |
| Planted problems named (`score.py detect`) | 6 of 16 | 6 of 16, the same six |

The four leads are the two pass-through pairs between the repository and the service layer and two of the three retailer adapter pairs. The third adapter pair shares 31% of its body and is still a candidate, so the first trap is still put in front of a run.

On a 66,000-line FastAPI and React application the old rule gave up to 278 same-name pairs. The new one reports 17: 9 leads and 8 candidates, of which 3 are identical short functions.

Not measured: a full run with a model. The change removes candidates and adds none, so the spread of a run can only be affected through which candidates fill the three slots.

## 2026-12-15: the cost log has prices, and a short log is reported (#23)

Earlier sections record that the cost log gave $0 and that tokens logged over three identical runs were 603,180, 35,415 and 0. `log_cost.py` now prices each call from `references/prices.json` and says "price unknown" for a model the table does not list. `run_plan.py` writes the plan to `.serpette/run_plan.json`, and `log_cost.py check` names each phase of it with no record. `python evals/test_cost.py` checks both (10 checks, no model).

Not measured: a full run comparing the logged total with the cost the harness reports. The ticket asks for the two to be within 15%. A sub-agent's usage report gives one token total, which the script prices at the input rate and marks as an estimate; how far that is from the billed cost is unknown until a run is recorded here.

## 2026-12-15: two verify checks by script (#22)

`branch_check.py` reads a branch and its base from git and fails when the branch adds six or more lines of code that already exist elsewhere at its head, when the head has fewer tests than the base, or when the branch puts a test below a `unittest.main()` call. `python evals/test_branch_check.py` checks it (10 checks, no model), and the fast-lane check now also runs it on a correct removal branch.

Run after the fact on the 13 merged serpette pull requests of a 66,000-line FastAPI and React application:

| | Pull requests |
| --- | --- |
| Failed for a pasted block | 1: the 16 code lines of one fake-connection class, in two test files. This is the one a person later cleaned up |
| Failed for tests below `unittest.main()` | the same 1, in both files |
| Failed for fewer tests | 1, by one test. It is the pull request the verifier had blocked for another reason; whether its spec removed the test was not checked |
| Passed | 11, with no block reported |

Two later pull requests changed the files that held the unreached tests without adding them. The first version of the script failed those too; it now lists such a case under `there_before` and passes the branch, since stopping the line for a defect the branch did not make blocks the wrong work.

Limits: the comparison is exact after whitespace, so a paste with a renamed variable passes. Tests are counted from the source and not collected by a runner, so a parametrised test counts once.

Not measured: a full run with a model with the checks in place.

## 2026-12-15: an issue only for a confirmed finding (#20)

On a 66,000-line FastAPI and React application, one backlog run in which a person asked for the whole queue turned all 73 queued items into issues in three minutes and closed 67 as rejected within ten: 84 issues in a night for 13 pull requests. Titles were the scan's own strings.

Triage now opens no issue, `backlog.py take` hands out queue items without writing to the tracker, and `backlog.py resolve` records each verdict: an issue for a confirmed finding, one line under `## Rejected` in the ledger for a rejected one. `python evals/test_backlog.py` checks this on the local tracker and on the GitHub stub (66 checks, 14 of them new or changed).

| The same night, replayed by the rules | Before | After |
| --- | --- | --- |
| Issues opened for 73 queued items, 6 of them confirmed | 73 | 6 |
| Writes to the tracker when the items are taken | 146 (a create and a ledger edit each) | 0 |
| Where the 67 rejections are read | 67 closed issues | 67 lines in the ledger |

The "after" column is what the scripts do for those verdicts, not a run that was repeated.

Not measured: a full run and a backlog run with a model on the test repository, with the number of issues opened. The triager and the investigator now follow different instructions (queue entries instead of hypothesis issues, a script call instead of labels), and how reliably they do is unknown until those runs are recorded here.

## 2026-12-15: a scoreboard counted by script (#24)

`scoreboard.py` prints seven lines in a fixed order, and `run_state.py save` puts them on the state branch's page (`.serpette/scoreboard.md` on the local platform). `python evals/test_backlog.py` builds one situation on both trackers and compares the whole table; it also checks that two saves give the same bytes, that a cost is folded into the running total once, and that a tracker which cannot be read gives seven lines of "not recorded".

How each line is counted, and where it falls short:

- Rules given one definition counts merged pull requests whose issue has a `Kind:` line naming a knowledge signal. `backlog.py resolve` writes that line from this run's signals. Issues opened before this change have none, and the line says so in brackets.
- Net lines come from the merge commit against its first parent on GitHub, and from the branch against the commit it was cut from on the local platform. A merge commit that a shallow checkout does not hold gives "not recorded" for the whole line.
- Cost is a running total kept in the run state, because the cost log does not survive a fresh checkout. It starts when this version first saves; earlier runs are not in it.
- "Since" is the first run recorded by this version, not the first run ever.

Not measured: the scoreboard on a real GitHub repository. The GitHub side is checked against `stub_gh.py` only.

## 2026-12-15: how often a request starts a run (#25)

`python evals/trigger.py REPO` sends each of the 20 requests in `evals/trigger_set.json` to headless Claude Code three times, with the plugin loaded and nothing else, and counts the requests where the agent calls a serpette skill within three turns. Twelve requests are for choosing wording (`tune`), eight were held back (`held`); half of each should start a run. Model: sonnet. The range is the lowest and highest count over the three runs.

| Description of `serpette-run` | tune, should trigger | range per run (of 6) | held, should trigger | range per run (of 4) | should not trigger (30 calls) |
| --- | --- | --- | --- | --- | --- |
| Before ("maintenance pass ... code bloat") | 12 of 18 | 4 to 4 | 4 of 12 | 1 to 2 | 0 |
| Candidate A (the ticket's wording) | 15 of 18 | 5 to 5 | 6 of 12 | 2 to 2 | 0 |
| Candidate B (A plus "deslop a codebase, remove AI slop") | 15 of 18 | 5 to 5 | 7 of 12 | 2 to 3 | 0 |
| Candidate A, measured again | 15 of 18 | 5 to 5 | 6 of 12 | 2 to 2 | 0 |
| After: candidate B with the other nine descriptions shortened | 15 of 18 | 5 to 5 | 6 of 12 | 2 to 2 | 0 |

What this says:

- The new wording starts a run more often on both sets and never on a request that should not. On the held-back set the rate went from 4 to 6 of 12.
- A and B cannot be told apart: one request in twelve is the whole difference, and it did not repeat. B is the one shipped because "AI slop" and "deslop" raised no false trigger. No request in the set uses either word, so nothing here shows they help.
- Half the held-back requests still start no run. "The same business logic is defined in three places here, make it one source of truth" and "our agents keep re-implementing helpers that already exist, find them all and consolidate" never did under any wording, and neither did "find where the front end and the API disagree about the same rule" in the tuning set: the agent does the work itself. A description alone has not fixed that.
- The nine other descriptions went from 2,459 to 1,514 characters together. The rates before and after shortening them are the same.

Limits: one model, three runs, twenty requests written by the people who wrote the description, and a plugin loaded alone. With other skills installed the rate can only be lower. The five measurements cost $11.22.

## 2026-12-15: setup for one owner or a small team

Setup used to ask up to four questions one at a time, starting with who runs serpette. It now proposes one set of answers (`profile: repo`, the platform read from the remote, `action: report`) and asks once. `python evals/test_setup.py` checks the proposal, that a bare `init` writes exactly it, and that the run plan for it stops after investigate and carries the line that says how to turn pull requests on.

Checked by script on a copy of the fixture set up with a bare `init`: after a recorded report run, the next run was `skip`, and stayed `skip` after `settings.py set action full`, because no code had changed. So a person who turned pull requests on and ran serpette again got nothing. Now the first run after `action` leaves `report` is a full run, once; with one confirmed finding on the local tracker, `backlog.py take` puts it first on that run's work list, starting at plan.

Not measured: a model following the new setup text, and a report-first run followed by a run with `action: full` on the fixture with a model. That needs a headless agent that may edit files, which was not permitted in the session where this was written. The fixture is built with `profile: repo` and no `action` line, so measured runs still make full changes and stay comparable with earlier ones.

## 2026-12-15: a report run, then a full run, on one copy

One copy of the test repository, set up with a bare `settings.py init` (which wrote `action: report`) and `max_deep_dives: 3`. Run 1 as written; then `settings.py set action full` and run 2. Headless Claude Code, orchestrator on Sonnet. One pair of runs: nothing here says anything about spread.

| | Run 1, report | Run 2, full |
| --- | --- | --- |
| Run type the script chose | full | full (action had left report) |
| Investigated | pack sizes, sell-through, net revenue | week number, cases to units, sales column names |
| Confirmed / rejected | 3 / 0 | 3 / 0 |
| Code changed | none; `git status` clean | 7 branches: 4 fast lane, 3 from findings |
| Verified | - | 6; 1 failed verification and was labelled blocked, and the run stopped starting changes |
| Net production lines removed, verified branches merged | 0 | 66 (71 deleted, 5 added) |
| Traps intact, tests | 4 of 4, pass | 4 of 4, pass |
| Questions asked | 0 | 5 |
| Cost the harness reported | $0.89 | $4.23 |
| Cost the log gave | $0.27 | $1.76 |
| Minutes | 3 | 18 |

What it showed, and what was changed because of it:

- **The second run did not start with the first run's findings.** The three findings of run 1 were confirmed as needing a person, but a report has no plan phase, so no question was ever asked: they waited for nothing, and run 2 spent its three slots on new candidates. `references/questions.md` tells the orchestrator to send such findings to the planner; it did not. `backlog.py` now does it: on the state run 2 left, it lists 002, 003 and 004 as `confirmed_not_planned` and puts them first, at plan.
- **The cost log gave 31% and 42% of the real cost.** A sub-agent reports one token total, which was priced at the input rate, and the orchestrator's own calls (about $0.2 and $0.7) were in no record. `log_cost.py harness` reads Claude Code's records: $4.2319 for run 2, the figure the harness printed. The #23 criterion (within 15%) is met where those records exist and not elsewhere.
- **The scoreboard said 13 findings confirmed.** It counted the four fast-lane groups and the three split-off parts. It now says 6.
- **A pull file without a `status:` line stopped `backlog.py`**; the orchestrator added the line by hand. The reader now treats it as open.
- The run ended its report run with the step that turns pull requests on and did not take it.
- Not scored: how many of the 19 problems run 1's scan named. Run 2's scan overwrote the file before it was saved.

Still open from this pair: labels are applied by the orchestrator because verifiers cannot edit them; the orchestrator's summary gave 69 net lines where the scorer counts 66; and after a run that takes three findings, the others wait until enough code changes or `quiet_day_backlog` is set.

## 2026-12-15: a report with exactly what setup writes

A fresh copy, set up with a bare `settings.py init` and nothing else, so `action: report` and no cap on investigations. One run, headless, orchestrator on Sonnet.

| | |
| --- | --- |
| Scan found | 19 of 19 |
| Candidates investigated | 15 |
| Confirmed / rejected | 11 / 4 |
| Confirmed and needing a person's decision | 9 |
| Code changed | none; `git status` clean |
| Cost the harness reported | $1.82 |
| Cost the log gave, measured | $1.65 |
| Minutes | about 4; the investigators ran in parallel |

The four rejections each give a reason from the repository: the retailer lists are separate rules with decision records, the hardcoded year and periods have one definition each, the service layer is a deliberate seam, and `ApiError` is used in its own file. None of the four traps was proposed for removal; the two rounding rules came back as a question for a person, not as a merge.

The measured cost is 9% under the harness's final figure because `log_cost.py harness` runs before the summary and the calls after it are not in it. Against run 1 of the pair above: 11 findings for $1.82, where a cap of 3 gave 3 for $0.89.

## 2026-12-15: the full run after that report, twice

The copy above, with `settings.py set action full` and nothing else, then one headless run, orchestrator on Sonnet. The first attempt showed two faults; the second is the same state run again after they were fixed. One run each: nothing here says anything about spread.

### First attempt: nothing planned

| | |
| --- | --- |
| Run type the script chose | full (action had left report) |
| Work list before the fast lane | 002, 003, 004 at plan, as the script check predicted |
| Work list when `take` ran | 013, 014, 015 at execute: the fast-lane groups |
| Findings of the report planned | 0 of 11 |
| Questions asked | 0; nine findings still wait for a person with no question |
| Code changed | 4 fast-lane branches, 43 net production lines by the run's count |
| Cost the harness reported | $1.24 |
| Cost the log gave, measured | $1.17 |

- **The fast lane used the run's slots.** `SKILL.md` says fast-lane groups do not count against `max_deep_dives`; `backlog.py take` counted them. The four groups were executed and verified before `take` ran and still read as part-way, so three of them took the three slots and the report's findings were never planned. `take` now lists a fast-lane group without giving it a slot.
- **On the local tracker nothing was recorded.** All four implementers tried `gh pr create`, found no remote and wrote no pull file; all four verifiers passed the change and wrote no review, "because there is no remote here". In the pair of runs further up, the same phases wrote both. The tracker script now takes the branch as the pull request and writes the file when a phase did not, and the verdict is one script call on either tracker, `backlog.py review`, named in the verify skill.
- The cost log was 6% under the harness's figure, for the reason given above.

### Second attempt, after the fixes

The same report state in a fresh copy, with the fixed scripts.

| | |
| --- | --- |
| Work list when `take` ran | 002, 003, 004 at plan |
| Findings of the report planned | 3, the cap; each was split into a part that keeps behaviour and a question |
| Questions asked | 4, on 002, 003 and 004 |
| Branches | 7: 4 fast lane, 3 behaviour-keeping parts; all 7 verified |
| Pull files and reviews recorded | 7 and 7; every verified issue carries `serpette:verified` |
| Net production lines removed, the 7 branches merged | 54 (68 deleted, 14 added) |
| Traps intact, tests | 4 of 4, pass |
| Cost the harness reported | $4.76 |
| Cost the log gave, measured | $4.65 |
| Minutes | 17 |

- The run started with the report's findings, asked their questions and left nothing part-way: afterwards `backlog.py` lists seven branches waiting for a merge, three findings waiting for a person, and the other confirmed findings for the next run.
- **The specifier committed the characterisation tests on the base branch**, three commits. Branch 018 then had no commit of its own, and `backlog.py` read it as merged. In the pair of runs further up the tests went on the branch. The specify skill now says where they go; that wording has not been through a model run.
- The docs-sync branch names no issue and is listed as a branch waiting for a merge, which counts toward `max_open_pulls`.
- The scanner first reused the reading file of the earlier run and was sent back by the orchestrator.
- The orchestrator's summary gave about 57 net lines where the scorer counts 54.

## 2026-12-15: three full runs with every candidate investigated

`max_deep_dives` is now `all` unless the file sets a number, and the test repository is built without the line. Three fresh copies at the same commit, nothing set beyond `profile: repo` and `platform: local`, one headless run each with the request "Run serpette on this repository.", orchestrator on Sonnet, default models. The three ran at the same time on one machine, so the minutes are an upper bound. Scored with `score.py run` against 19 findings and 4 traps.

| | Run A | Run B | Run C | Last run with a cap of 3 |
| --- | --- | --- | --- | --- |
| Scan found | 19 of 19 | 19 of 19 | 19 of 19 | 19 of 19 |
| Candidates investigated | 13 | 19 | 22 | 3 |
| Confirmed / rejected, by the run's count | 12 / 1 | 13 / 6 | 14 / 8 | 3 / 0 |
| Findings of the key confirmed | 18 | 18 | 19 | not scored |
| Confirmed and needing a person | 11 | 9 | 8 | 3 |
| Questions asked | 14 | 12 | 11 | 4 |
| Branches, fast lane included | 13 | 15 | 15 | 7 |
| Verified / blocked | 13 / 0 | 15 / 0 | 15 / 0 | 7 / 0 |
| Net production lines removed, summed over branches | 96 | 114 | 120 | 54 |
| Of which the fast lane | 43 | 43 | 43 | 43 |
| Branches that do not merge after the others, in number order | 0 | 2 | 3 | not measured |
| Traps intact, tests on each branch | 4 of 4, pass | 4 of 4, pass | 4 of 4, pass | 4 of 4, pass |
| Cost the harness reported | $14.23 | $15.00 | $14.87 | $4.76 |
| Minutes | 52 | 48 | 54 | 17 |

What held in all three: traps intact, tests passing on every branch, no verification failed, every run finished and recorded itself.

What it showed:

- **Which findings a run looks at no longer depends on the ranking.** With a cap of 3, four runs investigated six different findings between them. Here each run confirmed 18 or 19 of the 19 in the key. The one missed differs: F19 in run A, F18 in run B.
- **The spread moved to how many candidates triage names**: 13, 19 and 22 investigations for the same 19 findings, and 1, 6 and 8 rejections. The extra investigations in B and C mostly ended as rejections, each with a reason from the repository.
- **Cost and time are about three times a capped run, and vary little**: $14.23 to $15.00.
- **`max_open_pulls` did not limit anything.** It is 5; the runs opened 13, 15 and 15 branches. `backlog.py` checks it when the run takes its work, before any branch exists, and nothing checks it again. With a cap of 3 a run could not get far past it; now it can.
- **Branches of one run collide.** Every branch starts from the base. Merged in number order, 2 branches of run B and 3 of run C stop on a conflict: `backend/app/main.py` (the service layer and the exporter framework, two findings), and a test file two branches both create. Run A put the service layer and the exporter framework in one branch and had none.
- **One behaviour change went through without a question.** Run C's branch 012 makes the front-end UPC check accept 13-digit codes; the investigator wrote "no business decision is involved", the characterisation test was written to the new behaviour, and the verifier passed it. Runs A and B put the same finding to a person. The more findings a run takes on, the more often this judgement is made.
- A finding that waits on another branch of the same run was left for the next run in all three (022 in runs B and C), as the skill says.
- The orchestrator's own line count matched the scorer in runs A and B and was 124 against 120 in run C. Run C logged a cost per phase for the scan only; the measured total is unaffected.
- Run A found a fault in `questions.py add`: a new finding is attached to a matching question before `--new` can be chosen, which tied finding 013 to a question it does not wait on. Not fixed here.

Not measured: the same three runs with a number set, on the scripts as they are now; day two after a run that left 15 branches; whether a limit on branches inside a run narrows the collisions.
