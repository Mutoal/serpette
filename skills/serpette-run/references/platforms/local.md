# Platform: local files

For repositories with no issue tracker, for dry runs, and for evals. Nothing leaves the machine: no issues, pull requests or pushes are created anywhere. Do not call `gh` or `glab` on this platform.

Everything lives under `.serpette/` in the target repo. Keep that folder out of commits, so the ledger stays visible whichever branch is checked out; `scripts/change_budget.py` adds it to `.git/info/exclude` on every platform, leaving only `config.yaml` for the team to commit.

| Operation | How |
| --- | --- |
| List findings | `python scripts/backlog.py` (in the `serpette-run` skill's folder): the tracker sorted into blocked, waiting for a person, waiting for a merge, part-way, rejected and queued |
| Ledger issue | The one issue file with `labels: [serpette:ledger]`, kept for the life of the repository, with `## Queue`, `## Held` and `## Rejected` sections |
| Open issue | Only a confirmed finding is an issue. `python scripts/backlog.py resolve` writes `.serpette/issues/<NNN>-<slug>.md` for it; the ledger, a fast-lane group and a split are written by hand in the same form, numbered from 001 |
| Split a finding | A new issue file with `parent: <NNN>` and a stage label of its own. Steps of a spec are never issue files |
| Comment | Append under `## Comments` with a `### <phase>, <date>` heading |
| Change label | Edit the `labels` line |
| Close | Set `state: closed` and say why in a comment |
| Open PR | Commit on a branch `serpette/<NNN>-<slug>` cut from the base branch, then write `.serpette/pulls/<NNN>.md`. The branch is the pull request: `backlog.py` writes the file from the branch when a phase did not, without a description |
| Questions for a person | `.serpette/questions.md`, written by `scripts/questions.py` (see `../questions.md`). A person answers by editing the file |
| Scoreboard | `.serpette/scoreboard.md`, written by `python scripts/run_state.py save` at the end of a run: what serpette has done so far, counted by script |
| Review | `python scripts/backlog.py review --issue <NNN> --verdict pass\|fail --evidence <file>` writes `.serpette/reviews/<NNN>.md` (pass or fail per check, then `approved` or `changes requested`) and sets the label |

Phases without editing tools (the verifier) make these changes with a shell command that writes the one file or rewrites the one line, never with a broader edit.

The review is a separate file so the verifier never has to open the implementer's description. The verifier takes the branch and base commit from the pull file's header (the lines between the `---` markers) and reads nothing below it until its own checks are done.

## Issue file

```
---
id: 004
title: Net revenue is computed four ways
labels: [serpette:confirmed]
state: open
parent:
---

Body: the claim, the evidence, then whatever each phase adds.

## Comments
```

## Pull file

```
---
issue: 004
branch: serpette/004-net-revenue
base: main
base_commit: <sha the branch was cut from>
status: open
---

What changed, step by step, with the commit for each step.
```

Pull `status` is `open` until a person merges the branch; `backlog.py` then sets it to `merged` and closes the issue. An ordinary merge and a squash merge are both recognised.

Never merge a `serpette/` branch and never delete one. Return to the base branch when a phase finishes, so the next phase starts from a known place. A person reviews the branches and merges what they want.

Labels and the rule that a blocked issue stops further execute work are the same as in `github.md`.
