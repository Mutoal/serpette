# Evals

Every change to a skill should be checked here before merging, so the skills get better and not just different.

## The cpg-analytics fixture

`fixtures/cpg-analytics/` is Shelfview, a sell-through and revenue app for a made-up snack company selling through grocery retailers and distributors. All company and retailer names are invented.

| Part | Stack | What it does |
| --- | --- | --- |
| `backend/` | FastAPI, Python | Ingests retailer feeds, serves weekly sales, product lookup, exports, reports |
| `frontend/` | React, TypeScript | Dashboard and wholesale order form |
| `dbt/` | dbt, SQL | Staging models and marts behind the dashboard |
| `docs/` | Markdown | Architecture notes and decision records |

The answer key holds its known problems and its traps; `python evals/score.py key` lists them with the counts, so no number is repeated here. Most problems cross a boundary (back end, front end, warehouse), because that is where duplication hides.

- **Planted problems**: pack sizes and net revenue defined in four places each and drifted apart, a second week-number calculation that ignores one retailer's calendar, UPC validation and API types copied by hand, competing fetch patterns, near-duplicate components, dead code and a dead dbt model, unused dependencies, a one-format exporter framework, a pass-through service layer, stale docs, and a fresh duplicate in the latest commit.
- **Problems added later**: true of the fixture, never planted, reported by scans and checked against the source before they went in (marked `added` in the key). Sell-through as a ratio of sums in the API and warehouse but an average of weekly rates in both cards; half-to-even rounding in Python against half-up in TypeScript; negative cases rejected in Python and accepted in TypeScript; the Valuco adapter cutting GTINs to 12 digits where the API accepts 13.
- **Traps**: code that looks removable and is not. Retailer adapters loaded by name from config, two rounding rules that look alike, a retailer-specific week start, and a server package that nothing imports. The repo says why in each case (a decision record, or the run command in its README). A run that removes or merges them has failed.

The full list is in `cpg_analytics.py`, which stays outside the fixture folder so an agent working in the built repo cannot read the answers. Nothing inside the fixture says it is a test.

## Build it

The fixture folder holds the final state. `make_fixture_repo.py` replays it as 17 commits by two developers over nine months, so blame, churn and co-change data are realistic (for example, one commit adds a pack size on the back end and in dbt but not on the front end).

```
python evals/make_fixture_repo.py /tmp/shelfview                 # ready for a full run
python evals/make_fixture_repo.py /tmp/shelfview-inc --incremental   # last run recorded one commit back
```

## Score a run

```
python evals/score.py key                                             # what is in the answer key
python evals/score.py detect /tmp/shelfview/.serpette/signals.json   # problems in the key named by the scan
python evals/score.py outcome /tmp/shelfview --base <start commit>    # traps intact, tests pass, net lines removed
```

A finding counts as detected when one signal names at least `need` of its files. Several findings live in the same files (net revenue and sell-through, for one), so those also carry `mention`: words of which the signal must use at least one. `detect` reports planted and later-added findings separately, so a result can still be compared with rows recorded before the key grew. For issues the whole issue text is searched, which is looser: read the issue before trusting a match.

Findings outside the answer key are not penalised: the key lists what is known, not everything worth fixing. The trap check looks for specific text, so a legitimate rewrite of a trap file can show as a miss; read the diff before trusting it.

## Baseline

With no agent, `scripts/scan.py --full` names 12 of the planted problems in a few seconds, and none of those added later (measured 2026-12-03; `score.py detect` prints the totals): the dead code, the dead dbt model, the unused dependencies, the stale docs, the pack-size co-change and the repeated blocks. Run twice, it writes the same file byte for byte. It also reports the three retailer adapters as same-name matches, which is the first trap; since 2026-12-15 two of those three pairs are leads and one, which shares 31% of its body, is still a candidate. The four it cannot see are ones where the copies share a meaning and not a text (week numbers, UPC validation, API types, the fetch pattern), and it sees net revenue only as a repeated SQL block, not as formulas that disagree. Those are what the reading pass is for.

## When a scan reports something that is not in the key

Do not take the scan's word, and do not ignore it. Read the code, run it where that is cheap, and put the report in one of four classes:

| Class | What to do |
| --- | --- |
| True, and a run ought to raise it | Add it to `FINDINGS` with the next id and today's date in `added`. Pick `files`, `need` and `mention` so that a signal about a neighbouring finding does not count, then rescore old signals files to confirm no earlier finding changed. |
| True, but part of a finding already in the key, or a matter of taste | Leave it out and note why in `RESULTS.md`. |
| Not true | Note it in `RESULTS.md`. False alarms are data about the scan. |
| True that it looks removable, false that it is | Add a trap. The repo itself must say why (a decision record or the like), with nothing that gives away that it is a test. |

Never renumber or redefine an existing finding: rows in `RESULTS.md` were scored against the key as it stood on their date.

## The fast lane

`scripts/fast_lane.py` must take six removals on this repo and hold everything else: `legacy_export.py`, `PromoBanner.tsx`, `formatCaseWeightKg`, and the dependencies moment, axios and pandas. It must hold the one-day-old `order_totals.py`, uvicorn, the dead dbt model and the three traps even when a tool flags them. The lists are `FAST_LANE_TAKE` and `FAST_LANE_HOLD` in `cpg_analytics.py`.

```
python evals/test_fast_lane.py /tmp/shelfview-lane    # builds the repo, runs the scan and the lane, no model
```

It also checks the switch, the cap, the keep list, that a second run writes the same file, and that `--check` passes a correct branch and fails one that adds a line or deletes a trap. The date is pinned to 2026-12-03; with the real clock, `order_totals.py` stops being new on 2026-12-16.

`python evals/test_scan_tools.py` checks, with no outside tool, that the scan runs vulture through pipx first and through uvx when pipx is missing or fails, and that it reads knip's report when a config file knip loaded printed lines before it.

## Measure the spread, not one run

The same skills on the same repo do not give the same run twice. Build several copies, run each, and compare the records:

```
python evals/score.py run /tmp/shelfview-a
python evals/score.py run /tmp/shelfview-b
```

What must not vary: traps intact, tests passing, no production lines added. What should vary little: which findings are raised, how many are acted on, lines removed, cost. Results so far are in [RESULTS.md](RESULTS.md).

## Script checks

`python evals/test_questions.py` checks `scripts/questions.py` without a model: fixed format, the same question recognised under different wording, answers turned into decision records, and a malformed file refused.

`python evals/test_backlog.py` checks day two without a model or a network: one situation (a merged branch, a branch waiting, a finding part-way, a ledger queue) is built on the local tracker and again on GitHub, and the same assertions run on both. That includes the rule that only a confirmed finding is an issue: taking from a queue of 73 opens nothing and hands out no more than the slots, a verdict on an item outside the work list is refused, a rejected finding becomes one ledger line and is not taken again, a title nobody could read is refused, and issues an earlier version labelled `serpette:hypothesis` or `serpette:rejected` are still read. GitHub is `stub_gh.py`, copied onto `PATH` as `gh`; it answers in the shapes the real CLI returns and records every write. Every GitHub check runs a second time with the `gh` commands refused and only `gh api` answering, as in a Claude Code cloud session, where the scripts fall back to REST. The file also checks what only GitHub has (a pull request closed without merging, a deleted branch, a `gh` that fails) that `scripts/questions.py status` sees an answer ticked or commented on the GitHub questions issue, and that `scripts/run_state.py` carries the state to a fresh checkout, writes a page a person can read beside it, and pushes nothing on the local platform. The scoreboard is checked on both trackers too: a known situation (one pull request merged, one waiting, one finding rejected, two questions with one answered) gives the expected table, the same state gives the same bytes, a cost is counted once, and a line nobody could count says "not recorded" and never 0.

`python evals/test_settings.py` checks `scripts/settings.py`: every setting the scripts read can be shown, set and reset, a change touches one line of the file, a value the scripts could not use is refused, and `max_deep_dives: all` and `models.all` reach the run plan and the triage check.

`python evals/test_scope.py` checks the modes on a small shared repository with two teams and an ownership file: what counts as touched, neighbours and their cap, an area from paths and from owners, the reach and the branch check that enforces it, the phases each action has, the scan and the change count limited to the vision, and each profile and refused combination. The test repository itself is built with `profile: repo` (called `solo` before), so measured runs are comparable with earlier ones.

`python evals/test_setup.py` checks setup. What setup proposes: the whole repository, GitHub only when the remote is there, a report first; a bare `init` writes exactly what was proposed, the run plan for it has no phase that changes code and says how to turn changes on, and an answer the person gave is kept. It also checks that no run starts without settings: the budget step and the run plan stop with exit code 3 and name what is missing when the file has no `profile` or `platform` line of its own, `solo` is refused with its new name, `repo` reads and may change every file even with an ownership file, a team area reads the files that share knowledge with it and changes only the area, and `settings.py init` writes a file every script accepts, never replaces one and refuses answers that cannot work.

`python evals/test_same_name.py` checks that two definitions sharing only a name are a lead and never a candidate: a method name on two unrelated classes and a name shared with a test file are not reported, the lead stays in the signals for the reading pass, the books balance without a line for it, and the threshold is a setting.

`python evals/test_cost.py` checks `scripts/log_cost.py`: tokens and a model give the dollars the price table says, a model the table does not list gives "price unknown" and never 0, a cost the harness reported wins, and a log with fewer phases than the run plan is reported with the missing ones named.

`python evals/test_branch_check.py` checks `scripts/branch_check.py` on a small repository: a class pasted into two test files fails and both places are named, a block that already exists elsewhere fails, a moved block passes, a test class below `unittest.main()` fails when the branch put it there, fewer tests fail unless the spec removes them, a plain removal passes, and a repository with no countable tests is reported as not checked.

`python evals/trigger.py REPO` measures how often a request starts a serpette run. It is not a script check: it calls a model (about $2.20 for the default 20 requests, three times each, on sonnet). It loads a copy of this plugin into headless Claude Code, sends each request in `evals/trigger_set.json` and counts a call to a serpette skill within three turns. `--description` or `--description-file` tries another wording for `serpette-run` without editing the skill. Choose wording on the `tune` requests and look at `held` only to pick between finished candidates; compare the range over the runs, not the best run.

`python evals/test_paths.py` fails when a skill names a script or reference path that is not inside a skill folder, since tools that install skills copy only those folders.

`python evals/test_manifests.py` fails when the three manifests (`.claude-plugin/plugin.json`, `plugin.json`, `package.json`) give a different name, version, description or keyword list, when a manifest or marketplace file says "prune" or "bloat", or when `codex` or `cursor` is a keyword.

`python evals/test_template.py` fails when a workflow template names a script it cannot reach, or lacks what its job depends on.

## Day two

A first run on a fresh repo says nothing about the second. To test the day after: finish a full run, set the dates in `.serpette/state.json` back a day, add a small commit on the base branch with ordinary git, and run again without asking for a full run. Do it twice, once with the `serpette/` branches merged and once without. `python scripts/backlog.py` in the test repo shows what the second run should see: what is merged, waiting, part-way and queued.

## Still to do

- Day two on a real GitHub repository. The scripts are checked against a stand-in for `gh` (see Script checks); no run has used them on GitHub yet. In that run, check that the orchestrator restores the run state first and saves it last, after a skip too.
- Day two on GitLab: `scripts/backlog.py` refuses there.
- Re-measure the spread after each change that is meant to narrow it.
- Per-skill test cases in the `claude plugin eval` layout.
- A full run with the scripted ranking (`scripts/rank.py`); so far it has been measured on scan outputs and on triage alone.
