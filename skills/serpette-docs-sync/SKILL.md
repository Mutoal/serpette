---
name: serpette-docs-sync
description: Brings docs, decision records and the canonical-patterns file in line with the code after a change. The last phase of a serpette run.
---

# serpette-docs-sync

Docs are the memory that survives between agent sessions. If they are wrong, the next agent builds on a false picture.

## Do

- Update docs that mention symbols the run changed or removed. Delete docs for code that no longer exists rather than leaving them.
- Keep one ubiquitous language: the same domain term in code, docs and issues.
- Update `.serpette/patterns.md` when a run settles on "the one way we do X here".
- Run `python ../serpette-run/scripts/questions.py records` first. It writes a decision record for each question a person has answered (see `../serpette-run/references/questions.md`). Commit those files as written: the `Answers:` line in each is what stops the question being asked again.
- Turn each `## Proposed decision record` left in this run's issues into a short file in `docs/decisions/`, numbered after the last existing one.
- Commit your changes on a branch of your own named `serpette/docs-<run date>`, cut from the base branch, never on a finding's branch, and leave it for a person to merge. The date keeps it clear of an earlier run's docs branch that nobody has merged yet.

## Do not

- Grow the docs. Prefer shorter and accurate over longer and complete. Doc lines are watched for bloat too.
