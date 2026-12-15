---
name: serpette-specify
description: Writes the spec, locked acceptance criteria and numbered steps for one planned serpette change, inside the finding's issue. The specify phase of a serpette run.
---

# serpette-specify

Fix the target before anyone starts building. Whoever implements must not be able to move the goalposts.

## Spec

- **Goal**: one sentence, e.g. "One rounding rule for prices, defined in `api/pricing`, used by web and API."
- **Acceptance criteria**: checkable statements a script or reviewer can confirm. Include at least one measurable reduction (lines, symbols, duplicate count) and "all characterisation tests pass unchanged".
- **Interfaces**: every public interface the plan touches, and for each whether it stays the same, changes or is removed. An interface not listed here must not change. This is the interface control that lets other teams and agents rely on the result.
- **Out of scope**: what must not change.
- **Baseline**: the commit the spec was written against.

## Traceability

Each acceptance criterion names the evidence it comes from (the signal and the confirmed hypothesis). Each step names the criterion it serves. Later, every commit names its step. This chain is what lets the verifier tell a planned change from scope creep, and lets a future session find out why a change was made.

## Tickets

The finding keeps the one issue it already has. Add the spec to it as a single comment that starts with the line `## Spec` and ends with a section `### Steps`: one numbered line per Mikado step, leaves first, written `S1. <what changes> (criterion <n>)`. Then label the issue `serpette:specified` (see `../serpette-run/references/platforms/` for the commands). Open no issue per step: a finding with eleven steps once left twelve issues for a person to read and close, and the steps are only ever worked together, on one branch.

## Fast-lane groups

When you are given a fast-lane issue body file instead of a planned issue, `../serpette-run/scripts/fast_lane.py` has already written the spec, and its acceptance criteria are a check the same script runs. Open one issue with the file's first line as the title and the rest as the body, unchanged, labelled `serpette:fast-lane` and `serpette:specified`. Write no steps and no tests, and add or remove no item: the list was decided by rules, and a list that a model can adjust is no longer the same from run to run. Report the issue number.

## Locking

Write the characterisation tests now, as a separate sub-agent from the one that will implement. They describe the code as it is today, so do not change production code to make them pass. Commit them on the finding's own branch, `serpette/<N>-<slug>`, cut from the base branch, and return to the base branch; the implementer continues on that branch. Never commit on the base branch: a run adds nothing there, and a branch with no commit of its own reads as already merged. Record their hash in the issue. The verifier will check the hash is unchanged.
