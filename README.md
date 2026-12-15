<p align="center">
  <img src=".claude-plugin/icon.png" alt="serpette logo: a small curved knife" width="200">
</p>

# serpette

**Finds the duplicate code and conflicting rules AI coding agents leave behind, and fixes them in small, tested pull requests.**

An AI coding agent starts every session without knowing what is already there, so it writes again what exists. The same rule ends up in the API, in the front end and in the SQL. The copies drift apart, and no linter reports it, because each copy is valid code.

serpette is ten agent skills and the scripts they call. You run it on demand; a template for running it on a schedule is included.

## What you get

- **One definition where there were several.** A rule written in three places becomes one, in a pull request small enough to review.
- **A question, not a guess.** When two copies disagree and the repository cannot say which is right, serpette asks you, with tick boxes, and records your answer so it is not asked again.
- **Tests that pin the rule.** Behaviour is recorded in tests before anything moves, and the implementer cannot edit those tests.
- **Dead code removed only when a script can prove it.** Unused dependencies, files and exports go without a model's opinion; anything less certain is investigated first.
- **Checked by an agent that did not do the work.** The verifier sees the goal and the diff, not the implementer's reasoning. A person merges; serpette never does.

## Results so far

These are measured on the test repository that ships in `evals/`: a FastAPI service, a React dashboard and dbt models, about 1,200 lines, with 19 known problems and 4 traps (code that looks removable and is not). Three full runs on identical copies, 2026-12-03:

| | Run 1 | Run 2 | Run 3 |
| --- | --- | --- | --- |
| Known problems the scan named | 19 of 19 | 19 of 19 | 19 of 19 |
| Findings investigated | the same three in every run: pack sizes, net revenue, sell-through | | |
| Traps left alone | 4 of 4 | 4 of 4 | 4 of 4 |
| Net production lines removed | 59 | 56 | 55 |
| Tests on every branch | pass | pass | pass |
| Cost | $5.08 | $5.33 | $4.76 |
| Minutes | 26 | 23 | 22 |

Each run left five to seven questions for a person. A question looks like this one, written by `questions.py` for the test repository's unused export and answered by hand (one line left out):

```
## Q-459c24 Does anyone outside this repository still need `backend/app/legacy_export.py`?

- Kind: still-needed
- About: backend/app/legacy_export.py
- Finding: 003
- Why it matters: Nothing in the repository calls it. Removing it takes out 22 lines; if Northmart
  still expects the EDI 852 file, it has been missing since the endpoint was retired.
- Who probably knows: Dana Whitfield (last changed `backend/app/legacy_export.py`, 2026-04-18)

- [ ] A: Yes: keep it
- [x] B: No: remove it
```

The answer becomes a decision record in `docs/decisions/`, which is what stops the next run asking again (shortened here):

```
# 4. Does anyone outside this repository still need `backend/app/legacy_export.py`?

Answers: Q-459c24 still-needed backend/app/legacy_export.py

## Decision

B: No: remove it
```

What these numbers do not show: the runs above predate the changes listed as unreleased in [CHANGELOG.md](CHANGELOG.md), which are checked by script and have no repeated full run yet. And a 1,200-line test repository is not your codebase. Results on a real, public repository will be published here after a public run. The full log, including what went wrong, is [evals/RESULTS.md](evals/RESULTS.md).

## Install

There are three ways in. All give the same ten skills (the nine phases and serpette-settings) and scripts; they differ in what comes with them.

| Route | You get | Tested |
| --- | --- | --- |
| Claude Code plugin | Skills, scripts, and eight sub-agents each limited to the tools its phase needs | Full runs |
| Skills CLI (skills.sh) | Skills and scripts, for any agent the CLI supports | One full run, on Claude Code |
| npm | The plugin as a package, to pin a version in a project or in CI | Install and load |

### Claude Code plugin (recommended)

```
claude plugin marketplace add Mutoal/serpette
claude plugin install serpette@serpette
```

Then, in the repository you want cleaned up, ask Claude Code to set serpette up (the `serpette-settings` skill, a few questions), and after that to run serpette (the `serpette-run` skill).

### Skills CLI

```
npx skills add Mutoal/serpette
```

This copies the skills into your project (for Claude Code, `.claude/skills/`); add `-a <agent>` to pick the agent and `-g` to install for all your projects. The scripts and references travel inside the `serpette-run` skill, so nothing else is needed. Then ask your agent to set serpette up, and to run it.

What differs from the plugin:

- The sub-agent definitions are not installed. Each phase still runs in its own fresh sub-agent, so the verifier never sees the implementer's reasoning, but the agents are not limited to their phase's tools.
- In the one full run through this route the result matched the plugin's (same findings, 59 net production lines removed against 54, no trap touched) and cost about half as much again ($7.42 against $4.85).
- You can commit the installed folder. The scan leaves out agent tooling inside the repo (`.claude/`, `.agents/`, `.cursor/`, `.codex/`); see `ignore_paths` in the config.

### npm

```
npm install --save-dev @mutoal/serpette
claude --plugin-dir node_modules/@mutoal/serpette
```

The package is the plugin itself. Use this route when you want the version pinned in `package.json`, for example for a run in CI.

### Codex and Cursor

The repository follows the open Agent Plugins layout (`plugin.json` and `skills/<name>/SKILL.md`) and carries a Codex marketplace file, so `codex plugin marketplace add Mutoal/serpette` and adding the Git URL as a Cursor plugin should work. Neither has been run. [AGENTS.md](AGENTS.md) is the entry point for agents that read no plugin format.

## How it works

```
serpette-run (orchestrator)
  -> scan.py, fast_lane.py  every mechanical check, no model, same result every run; removals a script can prove safe
  -> serpette-scan         reading pass: the same knowledge defined in several places
  -> fast-lane groups      the proven removals go straight to specify, execute, verify
  -> serpette-triage       signals become named candidates in a ledger, in an order a script decides
  -> serpette-investigate  confirm or reject each one (Chesterton's fence); only a confirmed finding becomes an issue
  -> serpette-plan         Mikado graph of safe steps, characterisation tests first
  -> serpette-specify      spec, locked acceptance criteria and numbered steps, as one comment on the finding's issue
  -> serpette-execute      small reversible steps on a branch, then a pull request
  -> serpette-verify       independent check against the original goal
  -> serpette-docs-sync    docs and names match the code
```

Each phase runs as a separate sub-agent (defined in `agents/`) with only the tools it needs. The goal and acceptance criteria are written before implementation and the implementer cannot change them. The verifier sees the goal and the diff and has no editing tools.

When a verification fails, the finding is labelled `serpette:blocked`, the verifier leaves a review saying which check failed, and the run starts no further changes. Later runs hold back too while that issue is open. Nothing stops a person from merging the pull request anyway or removing the label: the block is a signal to you, not a lock.

A confirmed finding is one issue. Candidates that an investigation rejects stay in one ledger issue, one line each with the reason, so the tracker holds work and not guesses. Each run investigates a few candidates (three by default) and queues the rest.

Anything that can be counted or compared is decided by a script and not by a model: which candidates come first, whether a removal is provably safe, whether a branch stays inside the files it may change, whether it pasted code that already exists or lost tests, net lines, cost.

## What it costs

Measured on the 1,200-line test repository only:

- A full run that investigates every candidate, the default: $14.23 to $15.00 and 48 to 54 minutes over three runs with the Claude Code plugin, for 13 to 15 branches and 11 to 14 questions.
- A full run with `max_deep_dives: 3`: $4.76 to $5.33 and 22 to 26 minutes over three runs. About 60% of that was the most capable model, used for planning and verifying.
- One full run installed through the skills CLI: $7.42, against $4.85 for the plugin on the same day.
- A scan alone, with the reading pass: $0.38.

Cost on large repositories is not measured yet.

What keeps a run from costing more than it should:

- **Change budget.** Small changes carry over to the next day until they cross a threshold (200 lines by default). Below it, the run stops before any model call.
- **Incremental runs.** Only code changed since the last run is read, checked against a cached index of the whole codebase so a new copy of old code is still caught. A full run happens first, on demand, and monthly by default.
- **A cap on investigations, when you set one.** A run investigates every candidate and says how many first. Set `max_deep_dives` to a number and a run takes on no more than that; a script keeps that limit, not the agent's restraint. No new work starts while `max_open_pulls` (5) pull requests wait for a merge.
- **A cost log with prices.** Each phase's tokens are priced from a dated table in `skills/serpette-run/references/prices.json`. A model the table does not know is reported as "price unknown", never as $0.

## Configure

Upgrading from 0.1.0? A run now stops until it is set up; see [CHANGELOG.md](CHANGELOG.md).

Set serpette up before the first run: ask your agent to set serpette up (the `serpette-settings` skill). It looks at the repository, proposes the settings in one message and writes `.serpette/config.yaml` when you agree. Commit that file. A run on a repository that has not been set up stops before it costs anything.

Setup is built for one person or a small team that owns the whole repository. It proposes three things:

- **The whole repository** (`profile: repo`): everything is read, and a change can be proposed anywhere.
- **Findings on GitHub** when the repository is hosted there, otherwise in files on your machine (`platform`).
- **A report first** (`action: report`): the first runs list what they confirm and change nothing. When you have seen a report, `action: full` turns pull requests on: the next run is a full run whatever has changed since, and it starts with the findings already confirmed.

Say so at setup if you want pull requests from the first run, or one of the other profiles:

| `profile` | Reads | May change | For |
| --- | --- | --- | --- |
| `repo` (what setup proposes) | the whole repository | any file; owners are listed on its pull requests | one person or a small team that owns the whole repository |
| `team` | your team's area, and the files that share knowledge with it | your team's area only | a team that owns part of a shared repository |
| `mine` | what you touched lately, plus neighbours | script-proven removals in your files | a developer trying it on their own work |

The whole repository is proposed because one rule copied into several places is only seen, and only fixed, from above. Owners named in `CODEOWNERS` are listed on findings and pull requests, in backticks so serpette notifies nobody; your repository's own code-owner review rules still apply. On any profile, `action: report` gives findings without changes and `action: safe` makes only the removals a script can prove. A team's area is set with `scope` (paths) or `owner` (its names in `CODEOWNERS`); with `owner` set, a run never changes a file `CODEOWNERS` gives to someone else. Several teams can run serpette on one repository without sharing state, each with its own `scope_name`. The rules are in [scope.md](skills/serpette-run/references/scope.md).

Ask your agent to show or change a serpette setting (the `serpette-settings` skill): how many findings a run investigates (`all` lifts the cap), the model for each phase or one model for all of them, thresholds and full-run frequency. A script checks each value before writing it to `.serpette/config.yaml`.

**Running on a schedule.** Start your agent on a schedule and ask it to run serpette: a Claude Code scheduled task, or on GitHub Actions `templates/serpette.yml` copied to `.github/workflows/`, which decides whether there is anything to do before any model starts. No run of that template in Actions is recorded in `evals/RESULTS.md` yet, so treat it as a starting point and watch the first runs.

**Where to see what it has done.** On GitHub, serpette keeps where the last run stopped on a branch named `serpette-state` in your repository, so a run that starts from a fresh checkout carries on from the one before. The branch's `README.md` also holds a scoreboard, counted by script from the tracker, git and the cost log: pull requests merged and opened, rules given one definition, questions answered, findings confirmed and rejected, net lines added or removed, and cost. A line nobody could count says "not recorded". With `platform: local` the same table is `.serpette/scoreboard.md`.

A confirmed finding is one issue, and serpette closes it once you merge its pull request: at the next run, or at once if you also copy `templates/serpette-close.yml` (on the default branch GitHub closes it itself).

When a finding needs a person's decision, it is labelled `serpette:needs-human` and its question goes into one issue labelled `serpette:questions`. Answer by ticking a box there or by commenting `Q-<id>: <answer>`; the next run picks the answer up. With `platform: local` the same list is `.serpette/questions.md`.

Platforms: GitHub and local are supported. On GitLab, issues, merge requests and questions work, but earlier findings are not yet sorted by a script; see [gitlab.md](skills/serpette-run/references/platforms/gitlab.md).

## What serpette runs, reads, writes and sends

A tool that reads your code and opens pull requests should say exactly what it touches.

**Runs.** Python scripts from `skills/serpette-run/scripts/`, with no dependency beyond Python 3: `scan.py`, `build_index.py`, `unused_deps.py`, `fast_lane.py`, `rank.py`, `scope.py`, `backlog.py`, `tracker.py`, `questions.py`, `branch_check.py`, `net_lines.py`, `change_budget.py`, `run_plan.py`, `run_state.py`, `scoreboard.py`, `log_cost.py`, `settings.py` and `serpette_config.py`. They call these outside commands and no others:

| Command | Used for |
| --- | --- |
| `git` | reading history, diffs and tracked files; committing on `serpette/` branches; the `serpette-state` branch |
| `gh` (with `platform: github`) | reading and writing issues and pull requests in your repository |
| `npx --yes knip` | unused files, exports and dependencies in JavaScript and TypeScript |
| `pipx run vulture`, or `uvx vulture` | unused Python code |
| `npx --yes jscpd` | repeated blocks |

`npx`, `pipx` and `uvx` download those three tools from npm and PyPI when they are not cached. A tool that cannot run is recorded as a missing check; the run goes on without it. Your own test command is run by the agents, as your repository defines it.

**Reads.** The files git tracks, inside the area the profile allows, minus `ignore_paths`. Git history. On GitHub, issues and pull requests carrying a `serpette:` label or coming from a `serpette/` branch, and the files other open pull requests change, so it does not collide with them.

**Writes.**

- `.serpette/` in the repository: settings, the index, signals, the cost log, working files. Only `config.yaml` is meant to be committed; the rest is kept out of `git status`.
- Branches named `serpette/...`, one per change, and one named `serpette-state` holding the run state and the scoreboard.
- On GitHub: issues (one per confirmed finding, one ledger, one list of questions), labels starting with `serpette:`, pull requests from its branches, and review comments on them.
- `docs/decisions/` and `.serpette/patterns.md`, on a docs branch, when an answer or a finding is worth recording.

It never merges, never pushes to your base branch, and never closes or merges a pull request. The GitHub token needs `contents`, `issues` and `pull-requests` write, as `templates/serpette.yml` shows, and is used for nothing else.

**Sends.** The scripts make no network call of their own: everything goes through `git`, `gh`, `npx`, `pipx` or `uvx` as listed. The agent that runs the skills sends the code it reads to the model provider you run it with, as any coding agent does. serpette has no server, no telemetry and no account.

## Try it on the test repository

`evals/fixtures/cpg-analytics` is a small sell-through and revenue app for a made-up snack company: a FastAPI service that ingests retailer feeds, a React dashboard, and dbt models. It is the kind of system Mutoal builds for consumer packaged goods companies, with the problems such systems collect: pack sizes defined in four places, net revenue computed four slightly different ways, dead exports and models, and a few things that look removable and are not.

```
python evals/make_fixture_repo.py /tmp/shelfview    # builds it as a git repo with 17 commits of history
```

Then run `serpette-run` there. See [evals/README.md](evals/README.md) for scoring.

## Works alongside

serpette is a maintenance crew, not a build-time assistant. It pairs well with interactive skills you use while building (for example Matt Pocock's skills): those keep quality high at the source; serpette cleans up what slips through.

## Foundations

The vocabulary and method come from Fowler, Feathers, Beck, Ousterhout, Tornhill, the Mikado Method, Brooks, Parnas, Lehman, Naur, and from other engineering fields: lean manufacturing, value engineering, design for assembly and axiomatic design. See [references/glossary.md](skills/serpette-run/references/glossary.md) and [references/sources.md](skills/serpette-run/references/sources.md).

## Name

A serpette is the small curved knife used to prune vines: many small, precise cuts, repeated every season, so the plant puts its energy where it matters.

## License

MIT
