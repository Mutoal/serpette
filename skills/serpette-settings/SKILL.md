---
name: serpette-settings
description: Sets serpette up on a repository before its first run, and shows and changes how it runs - who it is for (profile), where findings go, how many findings it investigates per run, which model each phase uses, the change threshold, the fast lane, where findings are tracked. Use when someone asks to see, change or reset a serpette setting, wants serpette to do more or less in a run, or wants a different model for it, or a serpette run stopped because the repository is not set up, even if they do not name the setting.
---

# serpette-settings

Settings live in `.serpette/config.yaml` in the target repository. One script knows every setting, what it takes and what it does, and is the only thing that writes the file. Do not read the file to answer and do not edit it yourself: a value the other scripts cannot use fails in the middle of a paid run, and the script refuses it before it is written.

Run from the root of the target repository.

## Set up

A run refuses to start until `.serpette/config.yaml` names a `profile` and a `platform`, so that nobody gets a run they did not choose. Setup writes that file. Do it when asked to set serpette up, or when a run stopped for that reason. If the file exists but lacks one of the two lines, ask only the missing question and write it with `set` (below); `init` never replaces a file. If both lines are there, setup is done: change one setting at a time below.

1. **Look first.** Read the git remote, whether there is a `CODEOWNERS` file (`.github/`, the root or `docs/`), and the top-level folders. Do not ask what you can see.
2. **Ask, one question at a time,** in this order, with the recommended answer first and one line on what each answer means. Wait for each answer before the next: an answer can change the next question.
   - Who runs serpette here? **The whole repository** (`repo`, recommended): a refactoring or platform group, or the owner of a small repository; everything is read and changes are proposed anywhere. **One team's area** (`team`): changes only inside it. **Just my own recent work** (`mine`): script-proven removals in files I changed.
   - Where do findings go? **GitHub** (`github`), recommended when the remote is on GitHub; otherwise **this machine** (`local`), files under `.serpette/`.
   - Propose changes, or only report? **Changes as pull requests a person merges** (`full`, recommended), or **a report only** (`report`). Skip for `mine`, which makes only safe removals.
   - For `team` only: which area? Folders, or the team's name as `CODEOWNERS` writes it (offer the names you found), and on GitHub a short `scope_name` for the team.
   - When there is a `CODEOWNERS` file and the profile is `repo`, say that owners will be listed on findings and pull requests (not notified by serpette; the repository's own review rules still apply), and will not limit what a run changes.
3. **Write it** with `python ../serpette-run/scripts/settings.py init --profile <p> --platform <p>`, adding `--action`, `--scope`, `--owner` and `--scope-name` only for answers given. It refuses answers that cannot work together, and an existing file; pass on what it says and ask again.
4. **Say what was written**: the answers, what the profile set (`profile_sets`), that every other setting has its default and can be changed here, and that the file should be committed so scheduled runs and colleagues use the same settings. Do not commit it yourself and do not start a run.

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
