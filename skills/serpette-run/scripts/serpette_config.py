"""Settings for a serpette run: defaults, overridden by .serpette/config.yaml.

Reads the small subset of YAML the config uses (top-level `key: value`, one nested
block, inline lists) so the scripts need nothing installed.

`max_deep_dives: all` lifts the cap on investigations. Under `models`, `all: <model>` sets every
phase the file does not name itself. scripts/settings.py lists every setting and changes one.
"""
import sys
from pathlib import Path

CONFIG = Path(".serpette/config.yaml")
DEFAULTS = {
    "change_threshold_lines": 200,
    "full_run_every_days": 30,
    "max_deep_dives": 3,
    "quiet_day_backlog": 0,
    "max_open_pulls": 5,
    "dead_code_min_age_days": 14,
    "fast_lane": "on",
    "fast_lane_max_lines": 300,
    "fast_lane_keep": [],
    "platform": "github",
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


def _value(text):
    text = text.strip()
    if text.startswith("[") and text.endswith("]"):
        return [item.strip() for item in text[1:-1].split(",") if item.strip()]
    return int(text) if text.isdigit() else text.strip("\"'")


def load_config():
    config = {key: (dict(val) if isinstance(val, dict) else val) for key, val in DEFAULTS.items()}
    if not CONFIG.exists():
        return config
    block, named = None, set()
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
        else:
            block = key
            if not isinstance(config.get(key), dict):
                config[key] = {}
    everywhere = config["models"].pop("all", None)  # one line for every phase the file does not name itself
    if everywhere:
        config["models"].update({phase: everywhere for phase in DEFAULTS["models"] if ("models", phase) not in named})
    return config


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
