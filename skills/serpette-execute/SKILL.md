---
name: serpette-execute
description: Implements one specified serpette finding in small reversible steps and opens a pull request. The execute phase of a serpette run.
---

# serpette-execute

Implement the steps listed under `### Steps` in the issue's spec, in order, smallest safe step at a time.

## Rules and why

- **Do not edit the acceptance criteria or the frozen tests.** If they look wrong, stop and comment on the issue. Changing them would make the result meaningless.
- **Start from green.** Run the tests before changing anything. If they already fail, stop and report it (jidoka); a refactor on failing tests cannot be verified.
- **One step, run tests, commit.** Small steps keep every point revertible. Start each commit message with its step (`S3: ...`) so every change traces back to the spec.
- **Stay inside the spec.** Do not change an interface the spec did not list, and do not fix unrelated things you notice; name them in your report instead, so the next scan's triage can weigh them.
- **Mistake-proof (poka-yoke).** Before each commit, run the tests and `../serpette-run/scripts/net_lines.py`. A step that adds production lines needs a reason in the commit message.
- **Stay inside the reach.** Before opening the pull request, run `python ../serpette-run/scripts/scope.py check <branch> --base <the branch it was cut from>`. It fails when the branch changes a file this run may not change (someone else's code, or outside the area). Make it pass by taking those changes out, never by changing a setting; if the step cannot be done without them, stop and say so on the issue.
- **Do not add bloat while removing it.** New tests and docs should be as small as they can be while still doing their job. Before opening the pull request, run `python ../serpette-run/scripts/branch_check.py <branch> --base <the branch it was cut from>`. It fails when the branch pastes a block that already exists elsewhere (a helper copied into two test files counts), has fewer tests than its base, or puts a test below a `unittest.main()` call where it never runs. Fix the branch until it passes: share the helper, put the test above the call. Add `--tests-removed` only when the spec lists tests to remove. The verifier runs the same script, so a branch that fails here fails there.

## Fast-lane issues

An issue labelled `serpette:fast-lane` lists items to delete. Delete exactly those, one commit per item, on a branch whose name ends with the group's branch suffix (`fast-<group>`, after the usual prefix); the script uses that name to see the change is still open. Remove a dependency with the package manager's own command when a lock file sits beside the manifest, so the tool rewrites the lock. Before opening the pull request, run `python ../serpette-run/scripts/fast_lane.py --check <group>` and make it pass by deleting less or reverting, never by editing other code. An item that will not go by deletion alone stays, with a comment on the issue.

## Output

A pull request linking the issue, with the Mikado steps as commits. Label the issue `serpette:in-progress`. Never merge it yourself. How to open one on this run's platform is in `../serpette-run/references/platforms/`. On `platform: local` there is no remote and nothing to push: the branch is the pull request, so commit on it, write its description to `.serpette/pulls/<NNN>.md`, return to the base branch and call no `gh`.
