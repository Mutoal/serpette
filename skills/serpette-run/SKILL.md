---
name: serpette-run
description: "Runs a serpette cleanup pass on a repository: finds duplicate code, dead code and the same rule defined in several places in AI-generated code, and fixes them in small verified pull requests. Use when asked to clean up AI-generated or vibe-coded code, deslop a codebase, remove AI slop, remove duplicate or dead code, refactor duplicated logic to a single source of truth, reduce tech debt, or run serpette, even if the skill is not named."
---

# serpette-run

You coordinate one maintenance pass. You decide whether to run at all, which kind of run it is, and which phases to dispatch. You do not do the phases' work yourself.

The scripts and references every phase uses are in this skill's folder, under `scripts/` and `references/`. Script paths below are relative to this skill's folder. Run them from the target repo root. `run_plan.py` prints the absolute path of the scripts folder as `scripts`: give that path to every agent you dispatch, because a relative path from a skill does not resolve from the repository they work in.

## Why this exists

Software that is used keeps growing in complexity unless someone works to reduce it (Lehman). Agents speed that up because each session starts without the team's accumulated understanding (Naur: the program's "theory" lives in people's heads, and agents leave after every session). This pass is the small, continuous improvement (kaizen) that pushes back, and the place where that theory gets written down.

## 1. Decide the run type (no model judgement needed)

Run `python scripts/run_state.py restore`, then `python scripts/change_budget.py`. The first fetches the state the last run saved, because an agent in the cloud starts from a fresh checkout and would otherwise take every run for a first run. Saved state replaces the file on disk; with nothing saved, the file on disk is used. Never commit anything under `.serpette/` but `config.yaml`, even when told to commit your work before ending: those are this pass's working files, the script keeps them out of `git status`, and on the base branch they would ride along in every pull request. The second reads `.serpette/state.json` and `.serpette/config.yaml` and prints one of the words below. If it refuses because serpette is not set up (exit code 3), stop: say that the repository needs setting up and that the `serpette-settings` skill does it. When a person is in the conversation, offer to run that setup now; in a scheduled or headless run, end there. If it refuses because the settings cannot work together, report what it says to set and stop. Do not write a setting yourself in either case: which profile and platform a repository has is its people's choice.

- `skip`: changes since the last run are under the threshold. The script records them as carried over. Stop here, unless `python scripts/questions.py status` gives a finding the action `close` or `replan`: a person's answer is worth a run even when the code has not moved. In that case do step 2 and step 3, then only plan and the later phases for those findings, and docs-sync. Otherwise run `python scripts/run_state.py save`, since the lines carried over are part of the state, and stop. Stopping costs nothing, which is the point.
- `backlog`: a quiet day too, but earlier findings are waiting and `quiet_day_backlog` allows working some of them. Leave out step 4 (the scan and the fast lane) and the scan and triage phases, and do the rest.
- `incremental`: run the pipeline on the changed files only.
- `full`: first run, a full run is due, or the user asked for one (`--full`).

## 2. Load memory

Read what earlier sessions left so you do not start from zero:

- Issues with `serpette:` labels on the tracker, open and closed: the findings ledger. Run `python scripts/backlog.py` instead of reading them yourself: it closes findings whose branch a person has merged and prints what is blocked, confirmed but not planned yet (`confirmed_not_planned`: a report run leaves findings so, and a run that may change code plans them first), waiting for a person, waiting for a merge, declined, part-way, rejected and queued. Yesterday's findings are only memory if every run sorts them the same way. It reads the local tracker and GitHub. If it refuses because the platform is not one of those, do what that platform's file in `references/platforms/` says; if it refuses for any other reason, stop and report its message, and do not sort the issues by hand.
- `docs/decisions/` (architecture decision records) if present.
- `.serpette/patterns.md`: the canonical way this repo does things.
- Answers from people: run `python scripts/questions.py status` and carry out the action it gives for each waiting finding (`close`, `replan` or `wait`), as set out in `references/questions.md`. An answer is the one thing a person has told this pass directly, so act on it before looking for anything new.

## 3. Stop the line if something is already broken (jidoka)

Do not start new execute work when any of these is true. Scan, triage and investigate may still run, since they change nothing.

- An issue is labelled `serpette:blocked` and still open.
- The test suite fails on the base branch before you touch anything.

Say so at the top of your summary. A defect passed downstream costs more than a paused run, and a refactor on top of failing tests cannot be verified.

## 4. Run the mechanical scan

Run `python scripts/scan.py`, with `--full` on a full run. It runs every mechanical check in a fixed order (duplicate code, unused code and dependencies, dead dbt models, stale doc references, hotspots, co-change), updates the codebase index, and writes `.serpette/signals.json`. No model is involved, so this half of the scan is the same on every run and cannot be skipped or done differently.

Then run `python scripts/fast_lane.py`. It picks, by fixed rules, the removals that need no investigation (unused dependencies, unreferenced files and exports; see `references/fast-lane.md`) and prints them in groups, each with a ready issue body. Without this, such removals compete with the largest findings for the `max_deep_dives` slots and lose every time. You do not add to, drop from or regroup its list; with `fast_lane: off` it prints no groups.

## 5. Dispatch phases as separate sub-agents

Run `python scripts/run_plan.py --run-type <type>`. It prints the settings and the ordered phases, each with its agent and model. Follow that output exactly: same order, the model it names for each agent, and no phase skipped unless its `when` says so. When the plan lists docs-sync, it runs last on every run that got past triage, even when nothing was executed. The plan comes from a script so that two runs with the same config are set up the same way.

The plan also says what this run covers: `vision` is where it reads, `action` what it may do, and `reach_files` how many files it may change (`references/scope.md`). The phases it lists are the only ones this run has. With `action: report` there is no change at all, and with `safe` only the fast lane changes code: do not add a phase the plan leaves out, however easy a fix looks, because the person chose how far a run may go before it started.

Once triage has finished (straight away on a backlog run), run `python scripts/backlog.py take --run-type <type>`. Its `work` list is the whole of this run's work from investigate onward: those issues, each starting at the phase it names, plus any issue the planner splits off from one of them, and no others. It fills the run's slots with findings an earlier run left part-way, then the ledger queue from the top, where triage put this run's candidates. An entry marked `fast_lane` is a fast-lane group that still lacks a phase; it uses no slot, and when this run has just put that group through execute and verify it means the verdict was not recorded (see below). A queue item has no issue: the investigator records its verdict with `backlog.py resolve`, which opens an issue only for a confirmed finding and prints its number, and moves a rejected one to the ledger's `## Rejected` section. The script keeps the cap: it refuses a verdict on an item that is not on this run's work list. When a person in the conversation asks for the whole queue, add `--all`; the output's `note` says how many investigations that starts, and you say that number to the person before dispatching any. Never add `--all` on your own, and never in a scheduled or headless run. A finding that already has a branch waiting for a merge is finished as far as a run is concerned: do not reopen it, redo it or build on its branch. The same goes for one whose pull request a person closed without merging (`declined`): that was a person's answer. If `work` is empty, say why (the output's `stopped`) and go to docs-sync.

Separation is what makes the result trustworthy: nobody grades their own work. Give each agent only these inputs:

| Phase | Receives |
| --- | --- |
| scan (the reading pass) | run type, changed files |
| fast-lane specify | one group's issue body file and its `branch_suffix` |
| fast-lane execute, verify | as execute and verify below |
| triage | signals file, findings ledger, `.serpette/fast_lane.json` |
| investigate | one work item: a ledger queue item (its number and text), or an issue number when the work list gives one |
| ask | one confirmed issue labelled `serpette:needs-human`, and that the phase is `ask` |
| plan | one confirmed issue |
| specify | one planned issue |
| execute | one specified issue |
| verify | issue number and PR number only |
| docs-sync | files and symbols the run changed, issues from this run |

After triage, run `python scripts/scan.py --account` yourself. It checks that every signal ended in exactly one place: the ledger issue, an issue an earlier run opened, or a discard with a reason. If it refuses, send its output back to the triager to fix, and check again. Do not dispatch investigate until it passes; if it still refuses after two rounds, stop there and report the signal ids it names.

In Claude Code the agents ship with the plugin, each limited to the tools its phase needs. In other tools, start a fresh session per phase with the same inputs. The verifier must never share a session with the implementer.

A confirmed finding whose issue has a line `Reach: crosses` touches code this run may not change: label it `serpette:outside-reach`, give it no plan, and add it to the ledger under `## Outside this scope` with the owners named on that line.

A finding labelled `serpette:needs-human` is not specified or executed: its fix changes behaviour, and that is a person's call. The planner splits off any part that keeps behaviour as its own issue without that label, and that issue goes through specify, execute and verify like any other. The planner puts what a person must settle on the questions list.

Fast-lane groups run one at a time, each through specify, execute and verify, before triage starts: they are the surest gain, and nothing else may be reading the working folder while a branch is checked out. They do not count against `max_deep_dives`.

Investigations may run in parallel. Everything from plan onward runs one finding at a time, because those phases switch branches in a shared working folder.

The verifier records its own verdict with `python scripts/backlog.py review --issue <N> --verdict pass|fail --evidence <file>`, which posts the review and sets `serpette:verified` or `serpette:blocked`. If its report gives a verdict and does not show that command's output, run the command yourself with the report as the evidence: an unrecorded verdict leaves the change part-way, and every later run would verify it again.

If verification fails: stop dispatching execute work for the rest of this run, and report it. Do not ask the implementer to argue with the verifier.

## 6. Record cost after each phase

The run's cost is measured where the host allows it, and estimated otherwise. Log each phase first: `python scripts/log_cost.py add --run <date> --phase <phase> --model <model> --tokens <n> --seconds <s>` after every sub-agent returns, using the usage it reported and the phase name exactly as the run plan prints it. Give `--input-tokens` and `--output-tokens` when the report has them, and `--usd` when the harness reports a cost. A phase in the plan that had nothing to do is logged too: `--phase <phase> --skipped "<why>"`. The script turns tokens into dollars from a price table; never work out or write a dollar figure yourself.

Before the summary, run `python scripts/log_cost.py harness --run <date>`. On Claude Code it adds up every call the harness recorded since the run started, the orchestrator's included, and that becomes the run's cost; a sub-agent's token total alone gave a third of the real figure when measured. If it answers `"measured": false`, say in the summary that the cost is an estimate and a low one.

Then run `python scripts/log_cost.py check --run <date> --plan .serpette/run_plan.json`. It names every phase of the plan with no record. Log the ones you can still account for and run it again; whatever it still names goes in the summary as "cost not recorded for: ...". A run whose cost nobody can state cannot be judged, and a missing figure must not read as a small one.

## 7. Record the run

`python scripts/questions.py publish`, so the questions are where people answer them; then `python scripts/change_budget.py --record backlog|incremental|full`, then `python scripts/run_state.py save`. The save also writes the scoreboard: what serpette has done for this repository so far (pull requests merged, rules given one definition, questions answered, findings confirmed and rejected, net lines, cost), counted by `scripts/scoreboard.py` from the tracker, git and the cost log. It is on the `serpette-state` branch's page, or in `.serpette/scoreboard.md` on the local platform. Say where it is at the end of the summary and do not retype or recompute its numbers. If the save fails, say so in the summary with its message: the run stands, but the next one will not know about it. Every investigated item must have a verdict recorded with `backlog.py resolve` by now, so the next run does not take it again.

## Output

Start with one line from the run plan: profile, vision and its number of files, action, files in reach, and the scope name if there is one; then the plan's `note` if it has one. "Nothing found" means nothing found there.

When the plan has a `next` line (the run only reports), end the summary with it, worded as the plan prints it. When a person is in the conversation, offer to make that change with the `serpette-settings` skill; do not make it unasked, because it is the step from a report to pull requests in their repository.

Run `python scripts/questions.py status` again. Next come its open questions, each as id, question and finding, worded as the script prints them, and say where to answer (`answer_in`, as `questions.py publish` printed it). Then say which answers this run picked up and what it did with each.

Then a short summary: run type, what the fast lane removed and what it held (from `.serpette/fast_lane.json`), findings waiting for a person and branches waiting for a merge (from `backlog.py`), findings outside the reach with their owners (from `backlog.py` and the fast lane's held list), findings confirmed (the issues opened) and findings rejected (the ledger lines added), PRs opened, anything blocked or carried over, net production lines removed (`scripts/net_lines.py`) and cost (`scripts/log_cost.py summary --run <date> --net-lines <n>`). Report the cost as the script prints it: "price unknown" stays "price unknown", an estimate is called an estimate, and neither is ever written as $0.

End with bugs noticed in passing, if any (see below).

## Bugs noticed in passing

serpette removes bloat; it does not hunt for bugs. But an agent reading code closely will sometimes see one, and the reading is already paid for. Each agent's report, except the scanner's, ends with any it noticed. A bug here means code that is wrong on its own terms: it crashes, drops data, or contradicts its own comment or test. Append each to `.serpette/bugs-noticed.md` as one line, `path:line | what goes wrong | an input that shows it | phase`, skipping any whose path and line are already there, and list this run's new ones at the end of the summary.

That is all that happens to them. Nobody looks for bugs, investigates one further, fixes one or spends an investigation slot on one. Two copies of a rule that disagree are a finding, not a bug: they are already in the signals and go through triage as usual, so do not list them here. In the first three runs with this list, most of its lines were findings repeated.
