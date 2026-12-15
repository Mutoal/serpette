# Platform: GitHub

Skills speak in abstract operations. This file maps them to the `gh` CLI. An MCP server for GitHub works too if available.

| Operation | Command |
| --- | --- |
| List findings | `python scripts/backlog.py` (in the `serpette-run` skill's folder): the tracker sorted into blocked, waiting for a person, waiting for a merge, declined, part-way, rejected and queued. It calls `gh` itself, and `gh api` where the host refuses the `gh` commands |
| Open issue | Only a confirmed finding is an issue, and `python scripts/backlog.py resolve` opens it, creating its labels when the repository lacks them. For the ledger, a fast-lane group or a split: `gh issue create --title ... --body-file ... --label <its label>`, and `--label <scope_label>` when the run plan prints one (create the label first if the repository lacks it: `gh label create <scope_label> --force`) |
| Split a finding | A new issue whose body starts with the line `Part of #N`, with a stage label of its own. Only the planner does this, for the part of a finding that need not wait for a person. Steps of a spec are never issues |
| Comment | `gh issue comment N --body-file ...` |
| Change label | `gh issue edit N --add-label serpette:specified --remove-label serpette:confirmed` |
| Open PR | Push a branch `serpette/<N>-<slug>`, then `gh pr create --title ... --body-file ... --label serpette` (and the scope label, as for issues), with a line `Closes #N` in the body naming the one issue it implements, and a line `Owners:` listing what `python scripts/scope.py owners <changed files>` prints, in backticks so nobody is notified by serpette (GitHub requests code-owner reviews itself where the repository asks for them) |
| Review | `python scripts/backlog.py review --issue N --verdict pass\|fail --evidence <file>`: it reviews the pull request that closes the issue (as a comment when GitHub takes no verdict from the account that opened it) and sets `serpette:verified` or `serpette:blocked` |

## When `gh` refuses GraphQL

Some hosts allow `gh api` and refuse the other `gh` commands with a message naming GraphQL (a Claude Code cloud session does). The scripts notice and use REST themselves. For a command in the table above that is refused that way, use its line here; do not use these otherwise, so that runs on one host go the same way.

| Refused command | Use |
| --- | --- |
| `gh issue create` | `gh api repos/{owner}/{repo}/issues -f title=... -F body=@<file> -f "labels[]=<label>"`; the number is `number` in the answer |
| `gh label create` | `gh api repos/{owner}/{repo}/labels -f name=<label>`; "already exists" is fine |
| `gh issue comment N` | `gh api repos/{owner}/{repo}/issues/N/comments -F body=@<file>` |
| `gh issue edit N --add-label A --remove-label B` | `gh api repos/{owner}/{repo}/issues/N/labels -f "labels[]=A"`, then `gh api -X DELETE repos/{owner}/{repo}/issues/N/labels/B` |
| `gh issue edit N --body-file` | `gh api -X PATCH repos/{owner}/{repo}/issues/N -F body=@<file>` |
| `gh pr create` | `gh api repos/{owner}/{repo}/pulls -f title=... -F body=@<file> -f head=<branch> -f base=<base branch>`, then its labels as for an issue, with the pull request's number |

Write `{owner}/{repo}` as it is: `gh` fills it in from the remote. REST knows only the `Closes #N` line in a pull request's body, never an issue linked by hand.

## What the scripts rely on

`scripts/backlog.py`, the change budget and `scripts/scan.py --account` read GitHub by fixed rules, so that every run sorts earlier findings the same way. Three things written by a phase make that possible, and a finding that lacks one is invisible to later runs:

- Every issue carries a `serpette:` label. One finding is one issue: its spec and its steps are a comment on it.
- A pull request comes from a branch whose name starts with `serpette/`, and its body closes its issue (`Closes #N`). One that names no issue is reported as a problem and holds its files.
- Every entry in the ledger issue names its signals (`Signals: S-...`), and a confirmed finding's issue carries its entry's text.

When a person merges the pull request, the next run closes the issue. On the repository's default branch GitHub closes it at once, because the body says `Closes #N`; on any other base branch nothing closes until a run, unless `templates/serpette-close.yml` is installed, which runs the same script when a `serpette/` pull request is merged or closed. When a person closes it without merging, the finding is listed as `declined` and no run touches it again; what happens to it is theirs to decide. Never merge a `serpette/` pull request and never close one.

A run in the cloud starts from a fresh checkout, so `.serpette/state.json` is kept on a branch named `serpette-state` by `scripts/run_state.py` (`restore` before the run type is decided, `save` at the end, after a skip too). The orchestrator calls both. `templates/serpette.yml` calls them as well, because it decides the run type before any model starts. The branch also holds a `README.md` that says the same thing for a person, with the scoreboard of what serpette has done so far (`scripts/scoreboard.py`); never edit or merge the branch.

## Questions for a person

The list (`../questions.md`) is the body of the one open issue labelled `serpette:questions`. People answer by ticking a box in the issue or by commenting `Q-<id>: <answer>`.

- `python scripts/questions.py status` reads that issue, its comments and the open findings labelled `serpette:needs-human` through `gh` itself, every time it is run. Nothing has to be fetched first; a run once skipped with five answers waiting because that step was a separate one.
- Just before writing back, run `python scripts/questions.py pull`, so a tick made during the run is not lost.
- End of run: `gh issue edit N --body-file .serpette/questions.md`, or `gh issue create --title "serpette: questions for a person" --label serpette:questions --body-file .serpette/questions.md` when there is no such issue and the file has a question.

## Labels (state machine)

`serpette:confirmed` -> `serpette:specified` -> `serpette:in-progress` -> `serpette:verified` | `serpette:blocked`

A finding is an issue from the moment an investigation confirms it, never before. A rejected finding is a line in the ledger's `## Rejected` section. `serpette:hypothesis` and `serpette:rejected` are labels of earlier versions, which opened an issue for every item investigated; the scripts still read both.

`serpette:blocked` means verification failed. No new execute work starts while a blocked issue is open.

`serpette:fast-lane` marks an issue opened from `scripts/fast_lane.py`. It starts at `serpette:specified` and follows the same path from there.

`serpette:outside-reach` goes on a confirmed finding that needs a change to code this run may not change (`../scope.md`). No run works on it.

`serpette:needs-human` goes alongside `serpette:confirmed` when the fix would change what the system does or reports. It gets a plan and then waits for a person.

## Permissions per phase

- scan, triage, investigate: read code, write issues. No push.
- execute: push a branch, open a PR. Cannot merge or edit acceptance criteria.
- verify: comment and review. A human merges (branch protection).

The agent files in `agents/` limit each phase's tools, which prevents accidental edits. They are not a security boundary: an agent with a shell can still write files. The guarantees that hold are the token permissions above, the frozen-test hash checked by the verifier, and branch protection.
