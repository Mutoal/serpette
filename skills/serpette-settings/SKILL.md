---
name: serpette-settings
description: "Sets serpette up on a repository before its first run, and shows or changes its settings: profile, where findings go, how many findings a run investigates, the model for each phase, the change threshold, the fast lane. Use when someone asks to see, change or reset a serpette setting, or a run stopped because the repository is not set up."
---

# serpette-settings

Settings live in `.serpette/config.yaml` in the target repository. One script knows every setting, what it takes and what it does, and is the only thing that writes the file. Do not read the file to answer and do not edit it yourself: a value the other scripts cannot use fails in the middle of a paid run, and the script refuses it before it is written.

Run from the root of the target repository.

## Set up

A run refuses to start until `.serpette/config.yaml` names a `profile` and a `platform`, so that nobody gets a run they did not choose. Setup writes that file. Do it when asked to set serpette up, or when a run stopped for that reason. If the file exists but lacks one of the two lines, ask only for the missing one and write it with `set` (below); `init` never replaces a file. If both lines are there, setup is done: change one setting at a time below.

serpette is set up for the person it serves best: one person or a small team that owns the whole repository and has built it with coding agents. So setup proposes and asks once; it does not interview.

1. **Run `python ../serpette-run/scripts/settings.py propose`.** It reads the remote and the ownership file and prints the settings to start with (`propose`), what they mean (`says`) and the other answers there are (`other_answers`).
2. **Show the proposal in one message and ask once.** Give the lines under `says` as they are, then the other answers in one line each, then ask: "Set serpette up this way?" Do not ask the questions one at a time, and do not add a setting the script did not print.
3. **Write it.** On a yes, run `python ../serpette-run/scripts/settings.py init` with nothing else. When the person chose another answer, add only that flag (`--action full`, `--platform local`, `--profile mine`). `--profile team` needs the team's area: ask which folders (`--scope`) or which name in the ownership file (`--owner`), and on GitHub a short `--scope-name`; that is the only follow-up question setup has. If the script refuses, pass on what it says and ask again.
4. **Say what was written**: the answers, what the profile set (`profile_sets`), the `then` line when there is one (it says how to turn pull requests on after a report), and that the file should be committed so scheduled runs and colleagues use the same settings. Do not commit it yourself and do not start a run.

The first runs only report because a person should see what serpette finds in their code before it opens a pull request there, and a report costs less than a full run. A person who asks for pull requests from the start gets `--action full`.

## 1. See what there is

`python ../serpette-run/scripts/settings.py show` prints every setting with its value, its default, whether the file sets it, what it takes and what it does. When the person only asked what the settings are, give them this as a table (setting, value, default, what it does), mark the ones that differ from the default, and stop.

## 2. Match the request to one setting

Find the setting in that output from what it does, not from its name. Some requests and where they land:

| The person says | Setting |
| --- | --- |
| investigate everything, do them all, more per run | `max_deep_dives` (`all`, or a number) |
| use my best model, use one model everywhere | `models.all` |
| a stronger or cheaper model for one phase | `models.<phase>` |
| run more often, less often, on smaller changes | `change_threshold_lines`, `full_run_every_days` |
| work the backlog on quiet days | `quiet_day_backlog` |
| too many pull requests at once | `max_open_pulls` |
| never propose removing this | `fast_lane_keep` |
| keep everything on my machine | `platform` (`local`) |
| look at everything, only our team's code, only my own work | `profile` (`repo`, `team`, `mine`), or `vision` alone |
| just tell me, change nothing; only the safe removals | `action` (`report`, `safe`, `full`) |
| this is our code, these are our folders | `owner`, `scope`, and a `scope_name` on a shared tracker |

If two settings fit, or the value is not given (which model is "best", how many is "more"), ask one question that names the candidates. A guessed setting changes what every later run does and costs, and nobody sees it happen.

## 3. Change it

`python ../serpette-run/scripts/settings.py set <key> <value>`, once per setting. `reset <key>` takes the line out so the default applies again. A list is given with commas.

If the script refuses, pass on what it says it takes and ask again. Do not try a nearby value.

## 4. Say what changed

For each setting: the key, what it was and what it is now, as the script printed them. If the script printed a `caution`, give it in full: it is the cost or the risk of the change, and the person is deciding with it. After `profile`, say what it set (`sets`) and which lines in the file still override it (`overridden_in_file`). If it printed `own_line`, say which phases keep their own model, and ask whether to reset them so they follow `models.all`: a file copied from the template names every phase, and then `models.all` alone changes nothing.

The change applies from the next run. Do not start a run, and do not commit the file unless asked: it is the team's.
