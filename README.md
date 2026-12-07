<p align="center">
  <img src=".claude-plugin/icon.png" alt="serpette logo: a curved pruning knife" width="200">
</p>

# serpette

Agent skills that prune your codebase.

A serpette is the small curved knife used to prune vines: many small, precise cuts, repeated every season, so the plant puts its energy where it matters.

AI coding agents add code far more readily than they delete it. Each session starts from scratch, so agents re-implement helpers that already exist, introduce a second way of doing something, and leave dead code behind. Across a team using different agents, this compounds fast. A bigger, less consistent codebase then makes every future agent session slower and less accurate.

serpette is a set of skills that runs on a schedule (every weekday in the GitHub Actions template) and works the other way: it finds bloat, proves it, plans the removal, does it in small safe steps, and checks the result with an agent that did not do the work.

> Status: early. The pipeline runs end to end on a test repo (see `evals/RESULTS.md`); it has not been run on a production codebase yet.

## How it works

```
serpette-run (orchestrator)
  -> scan.py, fast_lane.py  every mechanical check, no model, same result every run; removals a script can prove safe
  -> serpette-scan         reading pass: the same knowledge defined in several places
  -> fast-lane groups      the proven removals go straight to specify, execute, verify
  -> serpette-triage       signals become named hypotheses, ranked by value
  -> serpette-investigate  confirm or reject each hypothesis (Chesterton's fence)
  -> serpette-plan         Mikado graph of safe steps, characterisation tests first
  -> serpette-specify      spec, locked acceptance criteria and numbered steps, as one comment on the finding's issue
  -> serpette-execute      small reversible steps, net production lines removed
  -> serpette-verify       independent check against the original goal
  -> serpette-docs-sync    docs and names match the code
```

Each phase runs as a separate sub-agent (defined in `agents/`) with only the tools it needs. The goal and acceptance criteria are written before implementation and the implementer cannot change them. The verifier sees the goal and the diff, has no editing tools, and a failed verification stops further changes until it is cleared. Metrics come from scripts, not from an agent's own report: net production lines removed, duplicates found, and cost per phase.

### Keeping it cheap

- **Full run**: first run, on demand, and periodically (monthly by default) to catch slow drift.
- **Incremental run**: only code changed since the last run, checked against a cached index of the whole codebase so new duplicates of old code are still caught.
- **Change budget**: small changes carry over to the next day until they cross a threshold. Below it, the run stops before any model call.
- **Backlog**: each run investigates a few findings and queues the rest in a ledger. Later runs take from the queue before finding anything new to do. Whether a quiet day also works the queue is a setting (`quiet_day_backlog`, off by default).

Scripts make the cheap decisions; the model is used for judgement.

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

Then, in the repository you want pruned, ask Claude Code to set serpette up (the `serpette-settings` skill, a few questions), and after that to run serpette (the `serpette-run` skill).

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

Available once version 0.1.0 is published.

```
npm install --save-dev @mutoal/serpette
claude --plugin-dir node_modules/@mutoal/serpette
```

The package is the plugin itself. Use this route when you want the version pinned in `package.json`, for example for a scheduled run in CI.

### Codex and Cursor

The repository follows the open Agent Plugins layout (`plugin.json` and `skills/<name>/SKILL.md`) and carries a Codex marketplace file, so `codex plugin marketplace add Mutoal/serpette` and adding the Git URL as a Cursor plugin should work. Neither has been run. [AGENTS.md](AGENTS.md) is the entry point for agents that read no plugin format.

## Configure

Upgrading from 0.1.0? A run now stops until it is set up; see [CHANGELOG.md](CHANGELOG.md).

Set serpette up before the first run: ask your agent to set serpette up (the `serpette-settings` skill). It looks at the repository, asks who runs serpette, where findings go and whether to propose changes or only report, each with a recommended answer, and writes `.serpette/config.yaml`. Commit that file. A run on a repository that has not been set up stops before it costs anything.

| `profile` | Reads | May change | For |
| --- | --- | --- | --- |
| `repo` (recommended) | the whole repository | any file; owners are listed on its pull requests | a refactoring or platform group; the owner of a small repository |
| `team` | your team's area, and the files that share knowledge with it | your team's area only | a team that cleans its own area |
| `mine` | what you touched lately, plus neighbours | script-proven removals in your files | a developer trying it on their own work |

The whole repository is recommended because large clean-ups are done from above: one rule copied into several teams' code is only seen, and only fixed, from there. Owners named in `CODEOWNERS` are listed on findings and pull requests, in backticks so serpette notifies nobody; your repository's own code-owner review rules still apply. On any profile, `action: report` gives findings without changes and `action: safe` makes only the removals a script can prove. A team's area is set with `scope` (paths) or `owner` (its names in `CODEOWNERS`); with `owner` set, a run never changes a file `CODEOWNERS` gives to someone else. Several teams can run serpette on one repository without sharing state, each with its own `scope_name`. The rules are in [scope.md](skills/serpette-run/references/scope.md).

Ask your agent to show or change a serpette setting (the `serpette-settings` skill): how many findings a run investigates (`all` lifts the cap), the model for each phase or one model for all of them, thresholds and full-run frequency. A script checks each value before writing it to `.serpette/config.yaml`. To run on a schedule, start your agent on one and ask it to run serpette: a Claude Code scheduled task, or on GitHub Actions `templates/serpette.yml` copied to `.github/workflows/`, which decides whether there is anything to do before any model starts. On GitHub, serpette keeps where the last run stopped on a branch named `serpette-state` in your repository, with a `README.md` you can read, so a run that starts from a fresh checkout carries on from the one before. A finding is one issue, and serpette closes it once you merge its pull request: at the next run, or at once if you also copy `templates/serpette-close.yml` (on the default branch GitHub closes it itself).

When a finding needs a person's decision, it is labelled `serpette:needs-human` and its question goes into one issue labelled `serpette:questions`. Answer by ticking a box there or by commenting `Q-<id>: <answer>`; the next run picks the answer up. With `platform: local` the same list is `.serpette/questions.md`.

Platforms: GitHub and local are supported. On GitLab, issues, merge requests and questions work, but earlier findings are not yet sorted by a script; see [gitlab.md](skills/serpette-run/references/platforms/gitlab.md).

## Example: a CPG analytics stack

`evals/fixtures/cpg-analytics` is a small sell-through and revenue app for a made-up snack company: a FastAPI service that ingests retailer feeds, a React dashboard, and dbt marts. It is the kind of system Mutoal builds for consumer packaged goods companies, and it carries the bloat such systems collect: pack sizes defined in four places, net revenue computed four slightly different ways, dead exports and models, and a few things that look removable and are not.

```
python evals/make_fixture_repo.py /tmp/shelfview    # builds it as a git repo with 17 commits of history
```

Then run `serpette-run` there. See [evals/README.md](evals/README.md) for scoring.

## Works alongside

serpette is a maintenance crew, not a build-time assistant. It pairs well with interactive skills you use while building (for example Matt Pocock's skills): those keep quality high at the source; serpette cleans up what slips through.

## Foundations

The vocabulary and method come from Fowler, Feathers, Beck, Ousterhout, Tornhill, the Mikado Method, Brooks, Parnas, Lehman, Naur, and from other engineering fields: lean manufacturing, value engineering, design for assembly and axiomatic design. See [references/glossary.md](skills/serpette-run/references/glossary.md) and [references/sources.md](skills/serpette-run/references/sources.md).

## License

MIT
