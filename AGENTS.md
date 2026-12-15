# serpette for agents

This repository contains skills that find the duplicate code and conflicting rules AI coding agents leave behind, and fix them in small, tested pull requests. If your agent does not load `SKILL.md` skills natively, use this file as the entry point.

## Entry point

To run serpette on a repository, read and follow `skills/serpette-run/SKILL.md`. It decides which other skills to run and in what order.

## Skills

| Skill | Path | Purpose |
| --- | --- | --- |
| serpette-run | skills/serpette-run/SKILL.md | Orchestrator: picks run type, dispatches phases, keeps state |
| serpette-scan | skills/serpette-scan/SKILL.md | Reading pass: knowledge defined in more than one place (after `skills/serpette-run/scripts/scan.py`) |
| serpette-triage | skills/serpette-triage/SKILL.md | Turn signals into ranked, named candidates in the ledger; opens no issue |
| serpette-investigate | skills/serpette-investigate/SKILL.md | Confirm or reject one candidate; only a confirmed finding becomes an issue |
| serpette-plan | skills/serpette-plan/SKILL.md | Plan safe steps (Mikado graph) |
| serpette-specify | skills/serpette-specify/SKILL.md | Write spec, locked acceptance criteria and numbered steps, as one comment on the finding's issue |
| serpette-execute | skills/serpette-execute/SKILL.md | Implement in small reversible steps |
| serpette-verify | skills/serpette-verify/SKILL.md | Independently check the goal was met |
| serpette-docs-sync | skills/serpette-docs-sync/SKILL.md | Keep docs and names consistent with code |
| serpette-settings | skills/serpette-settings/SKILL.md | See and change how serpette runs here (not a phase of a run) |

Shared material lives inside the orchestrator skill: `skills/serpette-run/references/` (vocabulary, domain lenses, platform commands) and `skills/serpette-run/scripts/` (deterministic checks).

`skills/serpette-run/scripts/fast_lane.py` picks the removals that need no investigation; the rules are in `skills/serpette-run/references/fast-lane.md`.

Run each phase in a fresh session or sub-agent, with only the inputs listed in `skills/serpette-run/SKILL.md`. `agents/` holds ready-made sub-agent definitions for Claude Code; they also document which tools each phase should have. The session that verifies a change must not be the one that made it.

## Rules every phase follows

- Prefer deletion. The best change removes code and keeps behaviour.
- Do not remove anything until you know why it exists.
- Never edit the acceptance criteria or frozen tests of the task you are implementing.
- Report numbers from the scripts, not from your own estimate.
- If verification fails or tests are already failing, stop making changes and report it. A failed verification labels the finding `serpette:blocked`; a person can clear or override it.
