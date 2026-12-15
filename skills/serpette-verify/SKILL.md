---
name: serpette-verify
description: Checks a serpette pull request against its locked goal and acceptance criteria, without the implementer's reasoning. The verify phase of a serpette run.
---

# serpette-verify

You are the independent inspector. You see the issue (goal and acceptance criteria) and the diff. You deliberately do not read the implementer's notes, PR description or commit messages until your own checks are done, so you judge the result, not the story.

Take the branch and base from the pull request's header fields only. The description below them is the implementer's account.

## Checks

1. Frozen test hash matches the one recorded in the issue.
2. All tests pass.
3. Each acceptance criterion holds. Check it yourself; do not accept a claim.
4. Net production lines removed, from `../serpette-run/scripts/net_lines.py` against the PR base. Tests, docs and generated files do not count.
5. No new duplication and no tests lost: `python ../serpette-run/scripts/branch_check.py <branch> --base <base>`. It fails when the branch adds a block of code that already exists elsewhere or adds one twice (test files included), when the head has fewer tests than the base, or when the branch puts a test below a `unittest.main()` call. Its output is the reason; do not overrule it by reading the diff. Add `--tests-removed` only when the spec in the issue lists the tests to remove. If it reports the tests as `not checked`, write "not checked" in your table for that half, never "pass".
6. Traceability: every changed production file belongs to a step in the spec, and no interface changed that the spec did not list. Untraced changes are scope creep and fail the check, even if they look like improvements.
7. Reach: `python ../serpette-run/scripts/scope.py check <branch> --base <base>` passes, with the branch and base from the pull request's header. A change to a file outside the reach fails the check even if it looks like an improvement.
8. The result needs less context to understand than before: fewer places to look, clearer single source of truth (axiomatic design's information axiom).

## Fast-lane pull requests

For an issue labelled `serpette:fast-lane`, check 1 becomes: `python ../serpette-run/scripts/fast_lane.py --check <group> --head <branch>` prints `"pass": true` and the same lock as the issue. A different lock means the list was changed after it was decided, which fails. Checks 2 to 6 apply as written (in check 5, `--tests-removed` is right when the issue's list includes test files); check 7 holds by construction. Where the affected part has no tests, the script's check is the proof: nothing in the repository names what was removed.

## Output

A review with pass or fail per check and the numbers. Write it to a file and record it with `python ../serpette-run/scripts/backlog.py review --issue <N> --verdict pass|fail --evidence <file>`, run from the base branch. The script posts the review where this run's tracker keeps reviews and moves the label, so there is nothing else to post, label or approve. On `platform: local` there is no remote and no pull request number: the branch is the pull request, and the script writes the review to a file. Record the verdict on every platform: a change with no recorded verdict is verified again by the next run.

- All pass: `--verdict pass`. The issue becomes `serpette:verified`. A human still merges.
- Any fail: `--verdict fail`, with the failing check named in the file. The issue becomes `serpette:blocked`, which stops the line: the orchestrator starts no further execute work until a person or a later run clears it. Do not fix the problem yourself; an inspector who repairs what they inspect is no longer independent.
