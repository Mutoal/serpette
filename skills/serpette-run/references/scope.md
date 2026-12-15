# Scope: where a run reads, what it may do, where it may change code

For one person or a small team that owns the whole repository, these have one answer: everything. For a team cleaning its own area, or one person trying serpette on their own work, they come apart, and each is decided by a script from `.serpette/config.yaml`, never by an agent's judgement. `python scripts/scope.py` prints the scope of this run; `scripts/settings.py` changes the settings.

## Vision: where the paid reading looks

| `vision` | Reads |
| --- | --- |
| `touched` | Files the person of this checkout changed in the last `touched_days` (their commits, and work not yet committed), plus up to `max_neighbours` neighbours |
| `area` | The paths in `scope`, or every file the ownership file gives to `owner`, plus up to `max_neighbours` neighbours of the area |
| `all` | The whole repository |

A neighbour is a file that changes together with a touched file or a file of the area, or that the index pairs with one as a copy: it shares knowledge with them, so a rule written on both sides of a boundary is read whole. The index always covers the whole repository, so a copy in another team's folder is still seen. The reading pass, the ranking and the change count that decides the run type follow the vision.

## Action: what a run may do

| `action` | Phases |
| --- | --- |
| `report` | scan, triage, investigate, ask (questions for a person, no plan). The fast lane lists what it would remove and removes nothing |
| `safe` | The same, and the fast lane runs through specify, execute and verify |
| `full` | Every phase |

`scripts/run_plan.py` lists the phases; the orchestrator adds none.

## Reach: where code may change

A rule, not a setting. With `touched`: the files the person committed to, never the neighbours and never a file whose work is still uncommitted. With `area`: the area, never its neighbours. With `all`: every file; owners in the ownership file are listed on findings and pull requests, and do not limit what the run may change. When `owner` is set and the repository has an ownership file (`CODEOWNERS`), any file that file gives to someone else is taken out. A file the run adds is in reach where it would have been had it existed, and a lock file goes with the manifest beside it.

- The fast lane holds an item outside the reach.
- The ranking marks each candidate `inside`, `crosses` or `outside`, with the owners of the outside files.
- `python scripts/scope.py check <branch> --base <base>` fails a branch that changes a file outside the reach, judged from the base branch so that the branch's own commits cannot widen it. The implementer runs it before opening a pull request and the verifier runs it again.
- A confirmed finding that crosses the reach is labelled `serpette:outside-reach` and listed for its owners. Owners are written in backticks: serpette names people and never notifies them.

## Profiles

A profile supplies `vision` and `action`; a line in the config for either wins over the profile. No run assumes one: a run starts only when `.serpette/config.yaml` names `profile` and `platform` itself. Setup in the `serpette-settings` skill proposes `repo` with `action: report` and writes the file when the person agrees. A run on a repository nobody set up stops before anything is paid for.

| `profile` | Vision | Action | For |
| --- | --- | --- | --- |
| `repo` (what setup proposes) | `all` | `full` | One person or a small team that owns the whole repository |
| `team` | `area` | `full` | A team that owns part of a shared repository |
| `mine` | `touched` | `safe` | A developer trying serpette on their own work |

Large clean-ups are done from a bird's-eye view: copies of one rule sit in several teams' code, and dead code sits in code nobody touches. So the whole repository is the recommended scope, and owners are informed, not obeyed. A report without changes is `action: report` on any profile, and setup writes that line for `repo` and `team`, so a first run changes nothing; `action: full` turns changes on. `solo`, an earlier name for `repo`, is refused with the new name.

Under `mine` the fast lane removes little: it only takes code unchanged for `dead_code_min_age_days`, and touched means changed lately. Most of what `mine` gives is the report.

## Several scopes on one repository

A scope with a `scope_name` keeps its run state in its own file on the state branch, and on GitHub every issue and pull request it opens carries the label `serpette:scope/<name>` (the run plan prints it as `scope_label`). `scripts/backlog.py` and `scripts/questions.py` list only issues with that label; a run with no scope name lists only issues with none. An issue opened without the label is invisible to its own scope.

While anyone's pull request is open on the base branch, the files it changes are held: no queued finding that names one is started.
