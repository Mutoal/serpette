#!/usr/bin/env python3
"""See and change the settings of serpette for this repository, one at a time.

  settings.py show             every setting: its value, its default, what it takes, what it does
  settings.py set KEY VALUE    check the value and write the one line to .serpette/config.yaml
  settings.py reset KEY        take the line out, so the default applies again

A model per phase is `models.<phase>`; `models.all` sets every phase that has no line of its own.
A list is given with commas. The file is created when it is not there, and nothing else in it is
touched: comments and the order of lines stay. A value the scripts could not work with is refused
(exit 2) and nothing is written. Run from the root of the target repository.
"""
import argparse
import difflib
import json
import re
import sys

from serpette_config import CONFIG, DEFAULTS, load_config

MODELS = ["haiku", "sonnet", "opus", "fable"]
MODEL_CAUTION = ("serpette's results were measured with the default models{default}. Another model is unmeasured: "
                 "expect a different cost and a different spread between runs.")
# key: (what it takes, what it does, a caution to pass on when it is changed or None)
SETTINGS = {
    "change_threshold_lines": ("count", "Changed lines since the last run below which a run is skipped and the lines carried over.", None),
    "full_run_every_days": ("days", "A full run is forced after this many days.", None),
    "max_deep_dives": ("count or all", "Most hypotheses investigated in one run. `all` investigates every candidate; 0 leaves only the fast lane.",
                       "Each confirmed investigation goes on to plan, specify, execute and verify, so cost grows with this "
                       "number. New work still stops while max_open_pulls ({max_open_pulls}) pull requests wait for a merge."),
    "quiet_day_backlog": ("count", "On a day with few changes, how many earlier findings to work on. 0 keeps a quiet day free.", None),
    "max_open_pulls": ("days", "No new work starts while this many serpette/ branches wait for a person to merge.",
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
            "count or all": "a whole number, 0 or more, or `all`", "list": "values separated by commas",
            "model": f"one of {', '.join(MODELS)}, or a full model id starting with claude-"}.get(takes, "a " + takes)


def checked(key, text):
    """The value as the config holds it, or a refusal that says what the setting takes."""
    takes, text = SETTINGS[key][0], text.strip()
    number = int(text) if text.isdigit() else None
    if isinstance(takes, list):
        ok, value = text in takes, text
    elif takes.startswith("list"):
        value = [item.strip() for item in text.split(",") if item.strip()]
        choices = takes[8:].split(", ") if takes.startswith("list of ") else None
        ok = all(re.fullmatch(r"[^\s\[\]#,]+", item) and (not choices or item in choices) for item in value)
    elif takes == "model":
        ok, value = text in MODELS or bool(re.fullmatch(r"claude-[\w.-]+", text)), text
    elif takes == "count or all" and text == "all":
        ok, value = True, "all"
    else:
        ok, value = number is not None and (number > 0 or takes != "days"), number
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
    return (DEFAULTS[block].get(name) if name else DEFAULTS[key])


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
    write(lines)
    out = {"key": key, "was": was, "now": value, "file": str(CONFIG)}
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
    was = current(key, load_config(), lines, where)
    del lines[where[key]]
    block, _, name = key.partition(".")
    if name and not any(other.startswith(block + ".") for other in where if other != key):
        del lines[where[block]]  # a heading with nothing under it
    write(lines)
    print(json.dumps({"key": key, "was": was, "now": current(key, load_config(), *lines_of()), "file": str(CONFIG)}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("show")
    p = sub.add_parser("set")
    p.add_argument("key")
    p.add_argument("value")
    sub.add_parser("reset").add_argument("key")
    args = parser.parse_args()
    {"show": cmd_show, "set": cmd_set, "reset": cmd_reset}[args.command](args)


if __name__ == "__main__":
    main()
