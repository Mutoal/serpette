"""Settings for a serpette run: defaults, overridden by .serpette/config.yaml.

Reads the small subset of YAML the config uses (top-level `key: value`, one nested
block, inline lists) so the scripts need nothing installed.

`max_deep_dives: all` lifts the cap on investigations. Under `models`, `all: <model>` sets every
phase the file does not name itself. scripts/settings.py lists every setting and changes one.
"""
import re
import sys
from pathlib import Path

CONFIG = Path(".serpette/config.yaml")
# A profile is a preset: it supplies these two settings unless the file names them itself.
PROFILES = {
    "repo": {"vision": "all", "action": "full"},        # one person or a small team that owns the whole repository
    "team": {"vision": "area", "action": "full"},       # a team that cleans its own area
    "mine": {"vision": "touched", "action": "safe"},    # a developer trying it on their own work
}
RENAMED = {"solo": "repo"}
# A run starts only when the file names these itself: nobody gets a run they did not choose.
REQUIRED = ["profile", "platform"]
# A run that only reports investigates every candidate unless the file says otherwise: the cap is there for
# what follows an investigation (a plan, a change, a pull request to review), and a report has none of it.
# Said after setup and at the end of every run that only reports: the one step from a report to pull requests.
OFFER = ("Runs report and change nothing while `action` is `report`. To get pull requests: `settings.py set action full`, "
         "then run serpette again. That run is a full run whatever has changed since, and it starts with the findings "
         "already confirmed.")
SETUP_EXIT = 3
DEFAULTS = {
    "profile": "repo",
    "vision": "all",            # where a run reads: touched (my work and its neighbours), area, all
    "action": "full",           # what a run may do: report, safe (script-proven removals only), full
    "scope": [],                # the paths that make up an area
    "owner": [],                # names as the repository's ownership file writes them
    "scope_name": "",           # keeps this scope's state, ledger and questions apart from others'
    "touched_days": 30,
    "max_neighbours": 20,
    # Two definitions that share a name and less than this much of their body (percent) are a lead for the
    # reading pass, not a candidate: on a 66,000-line application 39 of 41 such pairs were unrelated code.
    "same_name_min_similarity": 30,
    "change_threshold_lines": 200,
    "full_run_every_days": 30,
    # Every candidate is investigated: with a cap of 3, four runs on one repository investigated six different
    # findings between them. What limits the changes a person has to review is max_open_pulls.
    "max_deep_dives": "all",
    "quiet_day_backlog": 0,
    "max_open_pulls": 5,
    "dead_code_min_age_days": 14,
    "fast_lane": "on",
    "fast_lane_max_lines": 300,
    "fast_lane_keep": [],
    "platform": "local",
    "lenses": [],
    # Agent tooling that lives inside the repository (installed skills, this tool's own state) is not
    # the team's code. Scanning it filled more than half of a scan with signals about serpette itself.
    "ignore_paths": [".claude/", ".agents/", ".cursor/", ".codex/", ".serpette/", "skills-lock.json"],
    # scan stays on sonnet: haiku named every planted problem in 16 of 16 reading passes, but 3 mislabelled a drift
    # as agreeing and 4 cited lines that do not exist (sonnet: 0 of 6 for both). See evals/RESULTS.md.
    "models": {"scan": "sonnet", "triage": "sonnet", "investigate": "sonnet", "plan": "opus",
               "specify": "sonnet", "execute": "sonnet", "verify": "opus", "docs-sync": "haiku",
               "fast-lane-verify": "sonnet"},
}


# One definition of "a test file", for every script that treats tests differently.
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/)(test_|conftest\.)|_test\.|\.test\.|\.spec\.")


def is_test(path):
    return bool(TEST_PATH.search(str(path)))


def _value(text):
    text = text.strip()
    if text.startswith("[") and text.endswith("]"):
        return [item.strip().strip("\"'") for item in text[1:-1].split(",") if item.strip()]
    return int(text) if text.isdigit() else text.strip("\"'")


def load_config():
    config = {key: (dict(val) if isinstance(val, dict) else val) for key, val in DEFAULTS.items()}
    if not CONFIG.exists():
        return config
    block, named, top = None, set(), set()
    for raw in CONFIG.read_text().splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip() or ":" not in line:
            continue
        key, _, rest = line.strip().partition(":")
        if raw[:1] in " \t" and block is not None:
            config.setdefault(block, {})[key] = _value(rest)
            named.add((block, key))
        elif rest.strip():
            config[key], block = _value(rest), None
            top.add(key)
        else:
            block = key
            if not isinstance(config.get(key), dict):
                config[key] = {}
    config.update({key: value for key, value in PROFILES.get(config["profile"], {}).items() if key not in top})
    for key, default in DEFAULTS.items():  # one name written without brackets is still a list of one
        if isinstance(default, list) and not isinstance(config[key], list):
            config[key] = [str(config[key])]
    everywhere = config["models"].pop("all", None)  # one line for every phase the file does not name itself
    if everywhere:
        config["models"].update({phase: everywhere for phase in DEFAULTS["models"] if ("models", phase) not in named})
    return config


def missing_setup():
    """The settings a run needs that the file does not name itself, in the order setup asks for them."""
    if not CONFIG.exists():
        return list(REQUIRED)
    named = {key.strip() for key, _, value in (line.split("#", 1)[0].partition(":") for line in CONFIG.read_text().splitlines()
                                               if line[:1] not in " \t")
             if value.strip()}  # `profile:` with nothing after it is not an answer
    return [key for key in REQUIRED if key not in named]


def require_setup():
    """Stop before anything is paid for when serpette has not been set up for this repository."""
    missing = missing_setup()
    if missing:
        if not CONFIG.exists():
            how = f"has no settings file. Ask the serpette-settings skill to set serpette up: it proposes the settings ({', '.join(missing)}) from what it sees here and writes the file when you agree"
        else:  # setup writes a new file only: complete this one
            how = ("names no " + " and no ".join(f"`{k}`" for k in missing) + ". Ask the serpette-settings skill to set them, or run "
                   + " and ".join(f"settings.py set {k} <value>" for k in missing))
        print(f"serpette is not set up for this repository: {CONFIG} {how}. Nothing was run.", file=sys.stderr)
        sys.exit(SETUP_EXIT)


def slots(value):
    """A cap on investigations as a number: `all` means no cap."""
    return sys.maxsize if value == "all" else int(value)


def ignored(path, config=None):
    """True for a path the scan leaves out: `ignore_paths` entries match a leading folder or a whole file name."""
    path = str(path)
    for entry in (config or load_config())["ignore_paths"]:
        if path.startswith(entry) if entry.endswith("/") else path == entry or path.endswith("/" + entry):
            return True
    return False
