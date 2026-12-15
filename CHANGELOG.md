# Changelog

## Unreleased

### Changed

- **Every candidate is investigated unless you set a number.** `max_deep_dives` is `all` by default on every run, not only on a report. With a cap of 3, which findings a run looked at depended on the ranking, and the others stayed unchecked. A number in the file still wins, and `max_open_pulls` still stops new work. The test repository is built without the line, so measured runs use the default. Three full runs on it cost $14.23 to $15.00 and took 48 to 54 minutes, against $4.76 and 17 minutes for the last run with a cap of 3; see `evals/RESULTS.md` for what they showed, including 13 to 15 branches opened in one run.

## 0.3.0

### Added

- **A measured cost.** `log_cost.py harness` adds up every call Claude Code recorded since the run started, the orchestrator's and the cache included, and records one line that becomes the run's cost. On the test repository it gave $4.2319 where the harness reported $4.2319; the sub-agents' token totals alone gave $1.76. On another host it writes nothing and the cost stays a labelled estimate. The scoreboard says how many runs are estimates.
- **Cost in dollars.** `log_cost.py` prices each call from `references/prices.json`, a dated snapshot of list prices per model tier. A model the table does not list is reported as "price unknown", never as $0, and `--usd` still wins when the harness reports a cost.
- **A check that every phase was logged.** `log_cost.py check` compares the cost log with the run plan and names each phase with no record. A phase that had nothing to do is logged with `--skipped` and a reason.
- **A scoreboard.** `run_state.py save` writes what serpette has done for the repository so far to the page on the `serpette-state` branch, or to `.serpette/scoreboard.md` on the local platform: pull requests merged and opened, rules given one definition, questions answered, findings confirmed and rejected, net lines with their sign, and cost. `scoreboard.py` counts each from the tracker, git or the cost log; a line it cannot count says "not recorded".
- **Two verify checks by script.** `branch_check.py` fails a branch that adds a block of code that already exists elsewhere or adds one twice, that has fewer tests than its base, or that puts a test below a `unittest.main()` call. The implementer runs it before opening a pull request and the verifier runs it independently.
- **A recorded verdict.** `backlog.py review --issue N --verdict pass|fail --evidence FILE` records the verifier's verdict on either tracker: the review (a file on the local tracker, a pull request review on GitHub) and the label, `serpette:verified` or `serpette:blocked`. In one run on the local tracker no verifier wrote its review, and every verified change read as unfinished.
- **A trigger measurement.** `evals/trigger.py` and `evals/trigger_set.json` measure how often a request starts a serpette run, for the current description or a candidate.

### Fixed

- The scoreboard's running cost missed a call logged in the same second as the last one counted.
- Two runs on the same day replaced each other's cost, because the run id is the date. A run is now its id and the time it started.
- Fast-lane groups left part-way used the run's slots, so a full run after a report could spend all three on them and plan none of the report's findings. They are on the work list and use no slot.
- On the local tracker a branch without a pull file read as a change nobody had made. The branch is the pull request: the tracker script writes the file from the branch when a phase did not.
- Investigators that recorded a verdict at the same moment could lose one. `backlog.py resolve` takes a lock.
- The specify skill did not say where the characterisation tests are committed, and one run put them on the base branch. They go on the finding's branch.
- A second `take` in one run could drop an item the first had handed out, and its verdict was then refused.
- A run that was cut short left `.serpette/taken.json` behind, and the next run got no slots. The file is removed when a run starts.
- On a GitHub repository without the `serpette:confirmed` or `serpette:needs-human` label, opening a confirmed finding failed. The script creates the labels it needs.
- The scoreboard counted fast-lane groups and parts a planner split off as confirmed findings.
- A pull file written without a `status:` line stopped `backlog.py`.
- The local tracker opens its first issue when the `.serpette/issues` folder does not exist yet.

### Changed

- **The README is rewritten** around what was measured: the pitch, what you get, results on the test repository only, what a run costs, and a new section listing everything serpette runs, reads, writes and sends. It no longer says serpette runs every weekday (the schedule template has no recorded run in Actions) or that a failed verification locks anything (it labels the finding and stops the run's further changes; a person can override it).
- **Setup proposes and asks once.** serpette is set up for one person or a small team that owns the whole repository. `settings.py propose` prints the settings to start with (the whole repository, GitHub when the repository is hosted there, a report first), the setup skill shows them in one message, and `settings.py init` with no arguments writes them. The `team` and `mine` profiles are still there as other answers.
- **A new setup starts with a report.** Setup writes `action: report` for `repo` and `team`, so the first runs change nothing. The run's summary ends with how to turn pull requests on (`action: full`). The run after that change is a full run even when the code has not moved, and it starts with the findings already confirmed. A settings file written by an earlier setup is read as before: `repo` without an `action` line still means full changes.
- **A report investigates every candidate.** While `action` is `report` and the file sets no `max_deep_dives`, the cap is `all`: nothing follows an investigation in a report, so there is nothing for the cap to protect. The run says how many investigations that is before it starts them. A run that may change code keeps to 3 unless the file says otherwise.
- **Findings a report confirmed are planned first.** A confirmed finding that waits for a person but has no plan and no question on the list was waiting for nothing. `backlog.py` now lists these as `confirmed_not_planned` and, on a run that may change code, puts them first on the work list at the plan phase, where the question is asked.
- **Descriptions.** `serpette-run` is described in the words people type (duplicate code, dead code, tech debt, AI-generated or vibe-coded code) instead of "maintenance pass" and "bloat". Measured on 20 requests, three times each: 15 of 18 against 12 of 18 on the requests used to choose the wording, 6 of 12 against 4 of 12 on the ones held back, and no run started by a request that should not start one. The other nine descriptions are shorter, since the orchestrator loads them and a person's words do not. `evals/trigger.py` repeats the measurement.
- **The pitch.** Every manifest and marketplace file now says: "Finds the duplicate code and conflicting rules AI coding agents leave behind, and fixes them in small, tested pull requests." Keywords gain `tech-debt`, `duplicate-code`, `ai-slop` and `claude-code-plugin`, and lose `codex` and `cursor` until a run on each is recorded. The Claude Code manifest gains `icon`, `documentationUrl` and `supportUrl`.
- **A confirmed finding is one issue, and nothing else is.** Triage writes its candidates into the ledger's queue and opens no issue. `backlog.py take` hands out queue items without opening anything; `backlog.py resolve` opens an issue for a finding the investigation confirmed and moves a rejected one to the ledger's `## Rejected` section as one line. Issues that earlier versions labelled `serpette:hypothesis` or `serpette:rejected` are still read.
- **The cap on investigations is kept by the script.** A verdict on an item that is not on the run's work list is refused, and a second `take` in one run counts what the first already resolved. `take --all`, for a person who asks for the whole queue, says how many investigations that starts.
- **Titles a person can read.** `backlog.py resolve` refuses a title of fewer than three words or in the scan's wording, and leaves the item in the ledger.

- **A shared name is a lead, not a finding.** Two definitions that share a name and less than `same_name_min_similarity` (default 30 percent) of their body are kept as a lead for the reading pass and are never ranked as a candidate. A name shared with a test file, or by methods of two differently named classes, is not reported at all. On one large application 39 of 41 queued findings of this form were unrelated code.

## 0.2.1

### Changed

- The scan runs vulture through `uvx` when `pipx` is missing or fails, so a machine that has uv and no pipx still gets its unused Python code checked.

### Fixed

- The scan reads knip's report when a config file knip loads prints lines of its own first (a `console.info` in `vite.config.ts`, for example). It used to record that knip could not run.

## 0.2.0

### Upgrading from 0.1.0

A run now stops before it costs anything until `.serpette/config.yaml` names a `profile` and a `platform` itself. Ask your agent to set serpette up (the `serpette-settings` skill): it asks a few questions and writes the file. If you already have a file, add the two lines, for example:

```yaml
profile: repo      # the whole repository, full changes: what 0.1.0 did
platform: github   # or local
```

Commit the file: a scheduled run in GitHub Actions stops at the budget step without it.

### Added

- **Setup before the first run.** The settings skill looks at the repository and asks who runs serpette, where findings go and whether to propose changes or only report, each with a recommended answer, then writes the file through a script.
- **Profiles.** `repo` (recommended: the whole repository, full changes), `team` (one area and the files that share knowledge with it; changes only in the area) and `mine` (your own recent work; script-proven removals only).
- **Vision, action and reach.** Where a run reads, what it may do (`report`, `safe`, `full`) and where it may change code, each decided by a script. `scope.py check` fails a branch that changes a file outside the reach, and the implementer and verifier both run it.
- **Owners.** Owners from `CODEOWNERS` are listed on findings and pull requests, without notifying anyone. With `owner` set, a run never changes another team's file.
- **Several teams on one repository.** With `scope_name`, each team keeps its own run state, ledger and questions, and its issues carry `serpette:scope/<name>`. Files held by anyone's open pull request are not started on.
- **A settings skill.** Show and change any setting through a script that refuses values the run could not use. `max_deep_dives: all` lifts the cap on investigations; `models.all` sets one model for every phase.
- **Day two on GitHub.** Run state is kept on a `serpette-state` branch, with a page a person can read, so a run from a fresh checkout carries on. Merged pull requests close their findings; pull requests closed without merging are left to the person who closed them. Lines from serpette's own merges do not trigger the next run. Answers ticked or commented on the questions issue are picked up.
- **One issue per finding.** The spec and its numbered steps are one comment on the finding's issue, and commits name their step. `templates/serpette-close.yml` closes the issue when its pull request is merged.

### Changed

- `solo` is now called `repo`, and is refused with the new name. Report-only is `action: report` on any profile.
- The reading pass keeps to the run's vision.
- serpette's working files under `.serpette/` are kept out of commits and out of the change count; only `config.yaml` is meant to be committed.

## 0.1.0

First release: the pipeline from scan to docs-sync, the fast lane, the local tracker and the GitHub platform, installable as a Claude Code plugin, with the skills CLI, or from npm as `@mutoal/serpette`.
