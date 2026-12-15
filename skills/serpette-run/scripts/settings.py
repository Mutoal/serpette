#!/usr/bin/env python3
"""See and change the settings of serpette for this repository, one at a time.

  settings.py show             every setting: its value, its default, what it takes, what it does
  settings.py set KEY VALUE    check the value and write the one line to .serpette/config.yaml
  settings.py reset KEY        take the line out, so the default applies again
  settings.py propose          setup, step one: the settings serpette would start with here, from what it can see
  settings.py init [--profile P] [--platform P] [--action A] [--scope PATHS] [--owner NAMES] [--scope-name N]
                               setup, step two: write a new file; anything not given is what `propose` printed.
                               Refused when a file exists

A model per phase is `models.<phase>`; `models.all` sets every phase that has no line of its own.
A list is given with commas. The file is created when it is not there, and nothing else in it is
touched: comments and the order of lines stay. A value the scripts could not work with is refused
(exit 2) and nothing is written. Run from the root of the target repository.
"""
import argparse
import difflib
import json
import re
import subprocess
import sys

from scope import combination_problems, ownership, resolve
from serpette_config import CONFIG, DEFAULTS, OFFER, PROFILES, RENAMED, REPORT_DEEP_DIVES, REQUIRED, load_config

MODELS = ["haiku", "sonnet", "opus", "fable"]
PROFILE_KEYS = {key for preset in PROFILES.values() for key in preset}  # the settings a profile supplies
AREA_ANSWERS = ["scope", "owner", "scope_name"]
MODEL_CAUTION = ("serpette's results were measured with the default models{default}. Another model is unmeasured: "
                 "expect a different cost and a different spread between runs.")
# key: (what it takes, what it does, a caution to pass on when it is changed or None)
SETTINGS = {
    "profile": (list(PROFILES), "A preset for vision and action: repo (the whole repository: one person or a small team that "
                                "owns all of it), team (one area of a shared repository) or mine (your own recent work).", None),
    "vision": (["touched", "area", "all"], "Where a run reads: what you touched and its neighbours, the area in `scope` or "
                                           "`owner`, or the whole repository.",
               "The reading pass and the investigations are paid per file read: a wider vision costs more on every run."),
    "action": (["report", "safe", "full"], "What a run may do: report findings only, make script-proven removals only, or make full changes.", None),
    "scope": ("list", "The paths that make up an area.", None),
    "owner": ("list", "Your names in the repository's ownership file. When set, a run never changes a file that file gives to someone else.", None),
    "scope_name": ("name", "A short name that keeps this scope's run state, ledger and questions apart from other scopes' on a shared tracker.",
                   "Findings and run state recorded under the old name are not moved to the new one."),
    "touched_days": ("days", "How many days back your own commits count as touched.", None),
    "max_neighbours": ("count", "Most neighbour files read beside the touched ones.", None),
    "same_name_min_similarity": ("percent", "Two definitions that share a name and less than this much of their body are a lead "
                                            "for the reading pass, not a candidate to investigate.",
                                 "Lower values turn more same-name pairs into candidates, and each candidate can cost an investigation."),
    "change_threshold_lines": ("count", "Changed lines since the last run below which a run is skipped and the lines carried over.", None),
    "full_run_every_days": ("days", "A full run is forced after this many days.", None),
    "max_deep_dives": ("count or all", "Most candidates investigated in one run. `all` investigates every candidate; 0 leaves only the fast lane. "
                                       "Unset, it is all while `action` is `report` and 3 once a run may change code.",
                       "Each confirmed investigation goes on to plan, specify, execute and verify, so cost grows with this "
                       "number. New work still stops while max_open_pulls ({max_open_pulls}) pull requests wait for a merge."),
    "quiet_day_backlog": ("count", "On a day with few changes, how many earlier findings to work on. 0 keeps a quiet day free.", None),
    "max_open_pulls": ("count, 1 or more", "No new work starts while this many serpette/ branches wait for a person to merge.",
                       "This cap protects the people who review. Raise it only if they asked for more at once."),
    "dead_code_min_age_days": ("count", "Unreferenced code newer than this many days is treated as unfinished, not dead.", None),
    "fast_lane": (["on", "off"], "Whether removals a script can prove safe skip investigation.", None),
    "fast_lane_max_lines": ("count", "Most lines the fast lane may remove in one run.", None),
    "fast_lane_keep": ("list", "Paths or package names the fast lane must never propose.", None),
    "platform": (["github", "gitlab", "local"], "Where findings are tracked. `local` keeps everything in files under .serpette/.",
                 "Findings, questions and run state already recorded on the old platform are not moved to the new one."),
    "lenses": ("list of frontend, backend, data", "Which domain lenses to load. Empty means auto-detect.", None),
    "ignore_paths": ("list", "Folders and files the scan leaves out, on top of what git ignores.", None),
    "models.all": ("model", "The model for every phase that has no line of its own. Not set by default.", MODEL_CAUTION),
    **{f"models.{phase}": ("model", f"The model for the {phase} phase.", MODEL_CAUTION) for phase in DEFAULTS["models"]},
}
TOP = re.compile(r"^([A-Za-z_][\w-]*)\s*:(.*)$")
NESTED = re.compile(r"^(\s+)([\w-]+)\s*:(.*)$")


def refuse(message):
    print(message, file=sys.stderr)
    sys.exit(2)


def allowed(takes):
    if isinstance(takes, list):
        return "one of: " + ", ".join(takes)
    return {"count": "a whole number, 0 or more", "days": "a whole number, 1 or more",
            "count or all": "a whole number, 0 or more, or `all`",
            "percent": "a whole number from 0 to 100", "count, 1 or more": "a whole number, 1 or more", "list": "values separated by commas",
            "name": "a short name in lower-case letters, digits and dashes",
            "model": f"one of {', '.join(MODELS)}, or a full model id starting with claude-"}.get(takes, "a " + takes)


def checked(key, text):
    """The value as the config holds it, or a refusal that says what the setting takes."""
    takes, text = SETTINGS[key][0], text.strip()
    if key == "profile" and text in RENAMED:
        refuse(f"profile `{text}` is now called `{RENAMED[text]}`. Nothing was written.")
    number = int(text) if text.isdigit() else None
    if isinstance(takes, list):
        ok, value = text in takes, text
    elif takes.startswith("list"):
        value = [item.strip() for item in text.split(",") if item.strip()]
        choices = takes[8:].split(", ") if takes.startswith("list of ") else None
        ok = all(re.fullmatch(r"[^\s\[\]#,]+", item) and (not choices or item in choices) for item in value)
    elif takes == "model":
        ok, value = text in MODELS or bool(re.fullmatch(r"claude-[\w.-]+", text)), text
    elif takes == "name":
        ok, value = bool(re.fullmatch(r"[a-z0-9][a-z0-9-]*", text)), text
    elif takes == "count or all" and text == "all":
        ok, value = True, "all"
    elif takes == "percent":
        ok, value = number is not None and number <= 100, number
    else:
        ok, value = number is not None and (number > 0 or takes not in ("days", "count, 1 or more")), number
    if not ok:
        refuse(f"{key} takes {allowed(takes)}; `{text}` is not that. Nothing was written.")
    return value


def known(key):
    if key not in SETTINGS:
        near = difflib.get_close_matches(key, SETTINGS, n=1)
        refuse(f"no setting `{key}`" + (f"; did you mean {near[0]}?" if near else "") + f" Settings: {', '.join(SETTINGS)}")
    return key


def lines_of():
    """The file's lines, and for each setting written in it the index of its line."""
    lines = CONFIG.read_text().splitlines() if CONFIG.exists() else []
    where, block = {}, None
    for index, raw in enumerate(lines):
        if not raw.split("#", 1)[0].strip():
            continue
        top, nested = TOP.match(raw), NESTED.match(raw)
        if top:
            block = None if top.group(2).split("#", 1)[0].strip() else top.group(1)
            where[top.group(1)] = index
        elif nested and block:
            where[f"{block}.{nested.group(2)}"] = index
    return lines, where


def current(key, config, lines, where):
    block, _, name = key.partition(".")
    if key == "models.all":  # the loader spreads it over the phases, so it is read from its own line
        return lines[where[key]].split("#", 1)[0].partition(":")[2].strip() if key in where else None
    return config[block][name] if name else config[key]


def default(key):
    block, _, name = key.partition(".")
    if key in REQUIRED:  # setup asks for these: nothing is chosen for the person
        return None
    if key in PROFILE_KEYS:  # these come from the profile in force
        return PROFILES.get(load_config()["profile"], PROFILES["repo"])[key]
    if key == "max_deep_dives" and load_config()["action"] == "report":
        return REPORT_DEEP_DIVES
    return (DEFAULTS[block].get(name) if name else DEFAULTS[key])


def write_checked(lines, before):
    """Write, then make sure the change did not leave settings that cannot work together; put the file back
    when it did. A problem that was there before is not held against the change: it may be the way out."""
    already = combination_problems(load_config(), ownership())
    write(lines)
    problems = [p for p in combination_problems(load_config(), ownership()) if p not in already]
    if problems:
        write(before) if before else CONFIG.unlink()
        refuse("refused, the file is as it was: " + " ".join(problems))


def written(value):
    return "[" + ", ".join(value) + "]" if isinstance(value, list) else str(value)


def write(lines):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text("\n".join(lines) + "\n" if lines else "")


def caution(key, config):
    text = SETTINGS[key][2]
    if not text:
        return None
    phase = key.partition(".")[2]
    return text.format(max_open_pulls=config["max_open_pulls"],
                       default=f" ({phase}: {DEFAULTS['models'][phase]})" if phase in DEFAULTS["models"] else "")


def cmd_show(args):
    config, (lines, where) = load_config(), lines_of()
    print(json.dumps({"file": str(CONFIG), "settings": [
        {"key": key, "value": current(key, config, lines, where), "default": default(key), "set_in_file": key in where,
         "allowed": allowed(takes), "what": what} for key, (takes, what, _) in SETTINGS.items()]}, indent=2))


def cmd_set(args):
    key = known(args.key)
    value = checked(key, args.value)
    lines, where = lines_of()
    before = list(lines)
    was = current(key, load_config(), lines, where)
    block, _, name = key.partition(".")
    if key in where:
        raw = lines[where[key]]
        head, comment = re.match(r"^(\s*[\w-]+\s*:)[^#]*?(\s*#.*)?$", raw).groups()
        lines[where[key]] = f"{head} {written(value)}{comment or ''}"
    elif not name:
        lines.append(f"{key}: {written(value)}")
    elif block in where:
        inside = [index for other, index in where.items() if other.startswith(block + ".")]
        lines.insert(max(inside + [where[block]]) + 1, f"  {name}: {written(value)}")
    else:
        lines += [f"{block}:", f"  {name}: {written(value)}"]
    write_checked(lines, before)
    out = {"key": key, "was": was, "now": value, "file": str(CONFIG)}
    if key == "profile":
        out.update(sets={k: v for k, v in PROFILES[value].items() if k not in where},
                   overridden_in_file=[k for k in PROFILES[value] if k in where])
    own = [other for other in where if other.startswith("models.") and other != "models.all"]
    if key == "models.all" and own:
        out.update(own_line=own, note="These phases have a line of their own in the file and keep their model. "
                                      "To make one follow models.all, reset it.")
    note = caution(key, load_config())
    print(json.dumps({**out, "caution": note} if note and value != default(key) else out, indent=2))


def cmd_reset(args):
    key = known(args.key)
    lines, where = lines_of()
    if key not in where:
        print(json.dumps({"key": key, "now": default(key), "note": "already the default: the file does not set it"}, indent=2))
        return
    was, before = current(key, load_config(), lines, where), list(lines)
    del lines[where[key]]
    block, _, name = key.partition(".")
    if name and not any(other.startswith(block + ".") for other in where if other != key):
        del lines[where[block]]  # a heading with nothing under it
    write_checked(lines, before)
    print(json.dumps({"key": key, "was": was, "now": current(key, load_config(), *lines_of()), "file": str(CONFIG)}, indent=2))


# What setup starts from: one person or a small team that owns the whole repository, and a first run that only reports.
FIRST_ACTION = {"repo": "report", "team": "report"}  # `mine` already makes only script-proven removals


def seen_platform():
    """Where findings would go, from the remote: GitHub when the repository is hosted there, this machine otherwise."""
    remote = subprocess.run(["git", "remote", "-v"], capture_output=True, text=True).stdout
    return ("github" if re.search(r"github\.com[:/]", remote) else "local"), remote


def proposal(profile=None, platform=None, action=None):
    profile = profile or "repo"
    seen, remote = seen_platform()
    out = {"profile": profile, "platform": platform or seen}
    if action or profile in FIRST_ACTION:
        out["action"] = action or FIRST_ACTION[profile]
    return out, seen, remote


def cmd_propose(args):
    if CONFIG.exists():
        refuse(f"{CONFIG} already exists: serpette is set up here. See it with `show`, change one setting with `set`.")
    values, seen, remote = proposal()
    owners = ownership()
    where = {"github": "issues and pull requests on GitHub, because the repository is hosted there",
             "local": "files under .serpette/ on this machine, because " + ("the remote is not on GitHub" if remote.strip()
                                                                           else "the repository has no remote")}[seen]
    print(json.dumps({
        "propose": values,
        "says": [
            "Reads the whole repository, and may propose a change anywhere in it.",
            "A report investigates every candidate it finds; the run says how many before it starts them.",
            f"Findings go to {where}.",
            "The first runs report what they find and change nothing. One setting turns pull requests on when you have seen a report.",
        ] + (["The repository has an ownership file: owners are listed on findings and pull requests, and do not limit what a run reads or changes."]
             if owners else []),
        "write_with": "settings.py init",
        "other_answers": {
            "--action full": "pull requests from the first run",
            **({"--platform local": "keep everything on this machine"} if seen != "local" else {}),
            "--profile team": "one team's area of a shared repository; needs --scope or --owner",
            "--profile mine": "only script-proven removals in files you changed yourself",
        },
    }, indent=2))


def cmd_init(args):
    if CONFIG.exists():
        refuse(f"{CONFIG} already exists: change one setting at a time with `set`. Nothing was written.")
    start, _, _ = proposal(args.profile, args.platform, args.action)
    answers = {**start, "scope": args.scope, "owner": args.owner, "scope_name": args.scope_name}
    values = {key: checked(key, text) for key, text in answers.items() if text is not None}
    stray = [key for key in AREA_ANSWERS if key in values]
    if stray and values["profile"] != "team":
        refuse(f"{', '.join(stray)} describe a team's area, and the profile is `{values['profile']}`: give them with "
               f"--profile team, or leave them out. Nothing was written.")
    remote = subprocess.run(["git", "remote", "-v"], capture_output=True, text=True).stdout
    if values["platform"] in ("github", "gitlab") and not remote.strip():
        refuse(f"platform `{values['platform']}` keeps findings on the repository's host, and this repository has no remote: "
               f"add the remote first, or choose local. Nothing was written.")
    write(["# serpette settings for this repository. Commit this file: scheduled runs and colleagues read it.",
           "# Change a setting with the serpette-settings skill; every setting not written here has its default."]
          + [f"{key}: {written(value)}" for key, value in values.items()])
    problems = resolve(load_config(), near=False)["problems"]
    if problems:
        CONFIG.unlink()
        refuse("refused, nothing was written: " + " ".join(problems))
    config = load_config()
    print(json.dumps({"file": str(CONFIG), "wrote": values,
                      "profile_sets": {k: config[k] for k in PROFILES[values["profile"]] if k not in values},
                      "next": "commit the file, so that scheduled runs and colleagues use the same settings",
                      **({"then": OFFER} if config["action"] == "report" else {})}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("show")
    p = sub.add_parser("set")
    p.add_argument("key")
    p.add_argument("value")
    sub.add_parser("reset").add_argument("key")
    p = sub.add_parser("init")
    sub.add_parser("propose")
    for name in ("--profile", "--platform", "--action", "--scope", "--owner", "--scope-name"):
        p.add_argument(name)
    args = parser.parse_args()
    {"show": cmd_show, "set": cmd_set, "reset": cmd_reset, "propose": cmd_propose, "init": cmd_init}[args.command](args)


if __name__ == "__main__":
    main()
