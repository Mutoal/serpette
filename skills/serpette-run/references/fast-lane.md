# The fast lane

`scripts/fast_lane.py` decides which removals skip triage, investigation and planning. No model takes part in the decision. This file says what the script accepts and why.

## Why a separate lane

When `max_deep_dives` is a number, investigation slots go to the largest findings, and those usually need a person because fixing them changes a reported number. The simplest removals never got a slot in four test runs. They are also the safest work there is, if the class is drawn tightly: deleting something nothing refers to cannot produce a plausible wrong number. A wrong deletion fails loudly, at import or at start-up (fail-obvious).

## What is eligible

One signal is never enough. Each kind needs the tool's signal and an independent confirmation, and then has to pass the age rule.

| Kind | First signal | Confirmation | Never, because |
| --- | --- | --- | --- |
| Unused JS/TS file | knip: no file imports it | Its name and every name it exports appear in no other tracked file of any type | Entry points, config files, `.d.ts`, `index` |
| Unused JS/TS export | knip: unused export | The name appears exactly once in the repository, at its definition | The module is imported whole (`* as`, `require`, `import()`); the removal would leave an import or helper unused; the name is used in its own file (then only the word `export` could go, and no line is removed) |
| Unused Python module | vulture: an unused function or class in it | The module name and every top-level name in it appear in no other tracked file of any type | Entry points, scripts, tests, migrations; a package that loads modules by name (`import_module`, `pkgutil`, `entry_points`, directory listing) |
| Unused dependency, `package.json` | `unused_deps.py`: no import | knip reports it too, and the name appears nowhere else in any tracked file, in any letter case | Names in `runtime-only-packages.txt` |
| Unused dependency, `requirements*.txt` | `unused_deps.py`: no import | The name and its import name appear nowhere else in any tracked file, in any letter case | Names in `runtime-only-packages.txt` |

The search of every tracked file is what catches a name used as a string: an adapter listed in a config file, a module named in a Dockerfile, a command in a workflow. It is deliberately crude. A mention in a comment or a document holds the item, which costs a day and risks nothing.

Vulture's 60% confidence is only a lead. The lane takes whole Python modules that nothing imports, and no single function, method or class inside a module that stays: those can be reached through the module object by a name built at run time, which no search sees.

## The age rule

The script finds the last commit older than `dead_code_min_age_days` and asks the same questions there. An item is eligible only if, at that commit, it already existed with the same text and nothing else named it. So code added recently is held as unfinished, and so is old code that lost its last caller recently, since the caller may be on its way back.

## Always held

- **dbt models.** A model builds a table that people and tools can query without the repository knowing. Removing it does not fail: the table goes stale silently. That is the opposite of fail-obvious, so it goes through investigation.
- **Runtime-only dependencies.** A server started from a command line, a database driver picked by a connection string, a plugin found by name. `runtime-only-packages.txt` lists them by pattern; it errs long.
- **Anything a rule cannot settle.** Each held item is written to `.serpette/fast_lane.json` with its reason and stays available to triage.

## Proof where there are no tests

For an unreferenced item the proof is not a test, because no test can exercise code nothing calls. The proof is the reference check, run twice: before the removal (nothing names it, now or `dead_code_min_age_days` ago) and after it (`fast_lane.py --check`: the item is gone, no tracked file names it, no other file changed, no line was added). Where the repository has a test suite, it must give the same result as on the baseline.

## Groups, issues and pull requests

One issue and one pull request per part of the system (top-level folder) and per class (code, dependencies): `frontend-code`, `backend-dependencies`. One commit per item.

- The grouping is a fixed rule, so the same repository always gives the same pull requests. The number of pull requests depends on the shape of the repository, not on how many items were found.
- Each pull request has one owner, one kind of evidence and one sentence about what a mistake would look like. Code and dependencies are kept apart because their residual risk differs: a dependency can be needed by something outside the repository.
- Items in one manifest must travel together or their pull requests conflict.
- A reviewer who doubts one item reverts one commit.
- While a group's branch (`…fast-<group>`) exists, the script proposes nothing more for that group, so unreviewed pull requests do not pile up.

## Controls

`fast_lane: off` turns the lane off. `fast_lane_max_lines` caps the lines removed per run (300 by default); what does not fit waits, in a fixed order. `fast_lane_keep` lists paths or package names never to propose, for when a person has said no.

## The lock

The issue body is written by the script and carries a lock: a hash of the baseline commit and the item list. `--check` prints the lock again from `.serpette/fast_lane.json`; the verifier compares the two. This is the fast lane's frozen-test hash.
