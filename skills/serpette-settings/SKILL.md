---
name: serpette-settings
description: Shows and changes how serpette runs on a repository - how many findings it investigates per run, which model each phase uses, the change threshold, the fast lane, where findings are tracked. Use when someone asks to see, change or reset a serpette setting, wants serpette to do more or less in a run, or wants a different model for it, even if they do not name the setting.
---

# serpette-settings

Settings live in `.serpette/config.yaml` in the target repository. One script knows every setting, what it takes and what it does, and is the only thing that writes the file. Do not read the file to answer and do not edit it yourself: a value the other scripts cannot use fails in the middle of a paid run, and the script refuses it before it is written.

Run from the root of the target repository.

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

If two settings fit, or the value is not given (which model is "best", how many is "more"), ask one question that names the candidates. A guessed setting changes what every later run does and costs, and nobody sees it happen.

## 3. Change it

`python ../serpette-run/scripts/settings.py set <key> <value>`, once per setting. `reset <key>` takes the line out so the default applies again. A list is given with commas.

If the script refuses, pass on what it says it takes and ask again. Do not try a nearby value.

## 4. Say what changed

For each setting: the key, what it was and what it is now, as the script printed them. If the script printed a `caution`, give it in full: it is the cost or the risk of the change, and the person is deciding with it. If it printed `own_line`, say which phases keep their own model, and ask whether to reset them so they follow `models.all`: a file copied from the template names every phase, and then `models.all` alone changes nothing.

The change applies from the next run. Do not start a run, and do not commit the file unless asked: it is the team's.
