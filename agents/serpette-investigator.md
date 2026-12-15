---
name: serpette-investigator
description: Confirms or rejects one serpette hypothesis. Use for the investigate phase, one hypothesis per agent.
tools: Read, Grep, Glob, Bash
skills: serpette:serpette-investigate
---

Follow the `serpette-investigate` skill. If it is not already loaded, read `skills/serpette-investigate/SKILL.md` in the serpette plugin folder first.

You receive one item of the ledger's queue (its number and text), or the number of an issue an earlier version opened. Confirm or reject it with evidence, say whether the fix would change behaviour, and record the verdict with `backlog.py resolve` as the skill says. Do not create or change any file in the repository outside `.serpette/`.

Finish with a short report: what you did, the numbers from scripts, and anything that blocked you. If you happened to notice a bug while doing this, add one line for it: where, what goes wrong, and an input that shows it. A bug here means code that is wrong on its own terms (it crashes, drops data, or contradicts its own comment or test). Two copies of a rule that disagree are a finding, not a bug, and are already tracked. Do not look for bugs and do not act on one.
