#!/usr/bin/env python3
"""Build the cpg-analytics fixture as a real git repository with history.

  make_fixture_repo.py DEST                  full history, ready for a first (full) run
  make_fixture_repo.py DEST --incremental    also record a run at the second-to-last
                                             commit, so the next run is incremental

DEST must not exist or be empty.
"""
import argparse
import fnmatch
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import cpg_analytics as spec  # noqa: E402

FIXTURE_DIR = Path(__file__).parent / "fixtures" / spec.FIXTURE


def snapshots():
    """State of every file after each commit, rebuilt by walking the history backwards."""
    state = {str(p.relative_to(FIXTURE_DIR)): p.read_text()
             for p in sorted(FIXTURE_DIR.rglob("*")) if p.is_file() and "__pycache__" not in p.parts}
    after_each = []
    for commit in reversed(spec.HISTORY):
        after_each.append(dict(state))
        for path, after, before, *mode in commit.get("edit", []):
            count = state[path].count(after)
            if count == 0 or (count > 1 and "all" not in mode):
                sys.exit(f"history error in '{commit['message']}': {path} has {count} matches for {after!r}")
            state[path] = state[path].replace(after, before)
        for pattern in commit.get("add", []):
            matched = [p for p in state if fnmatch.fnmatch(p, pattern)]
            if not matched:
                sys.exit(f"history error in '{commit['message']}': nothing matches {pattern}")
            for path in matched:
                del state[path]
    if state:
        sys.exit(f"history error: no commit adds {sorted(state)}")
    return list(reversed(after_each))


def git(dest, *args, env=None):
    return subprocess.run(["git", "-C", str(dest), *args], check=True, capture_output=True, text=True,
                          env={**os.environ, **(env or {})}).stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--incremental", action="store_true")
    args = parser.parse_args()
    if args.dest.exists() and any(args.dest.iterdir()):
        sys.exit(f"{args.dest} is not empty")
    states = snapshots()
    args.dest.mkdir(parents=True, exist_ok=True)
    git(args.dest, "init", "-q", "-b", "main")

    written = set()
    for commit, state in zip(spec.HISTORY, states):
        for path in written - set(state):
            (args.dest / path).unlink()
        for path, text in state.items():
            target = args.dest / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
        written = set(state)
        stamp = f"{commit['date']}T10:00:00"
        email = commit["author"].split()[0].lower() + "@harboursnack.example"
        identity = {"GIT_AUTHOR_NAME": commit["author"], "GIT_AUTHOR_EMAIL": email, "GIT_AUTHOR_DATE": stamp,
                    "GIT_COMMITTER_NAME": commit["author"], "GIT_COMMITTER_EMAIL": email,
                    "GIT_COMMITTER_DATE": stamp}
        git(args.dest, "add", "-A")
        git(args.dest, "commit", "-q", "-m", commit["message"], env=identity)

    # Runs on the fixture track findings in local files and never commit them.
    state_dir = args.dest / ".serpette"
    state_dir.mkdir()
    (args.dest / ".git" / "info" / "exclude").open("a").write(".serpette/\n")
    config = "profile: repo\nplatform: local\nmax_deep_dives: 3\n"
    if args.incremental:
        previous = git(args.dest, "rev-parse", "HEAD~1")
        (state_dir / "state.json").write_text(json.dumps(
            {"last_run_commit": previous, "last_run_date": spec.HISTORY[-2]["date"],
             "last_run_type": "full", "last_full_run_date": spec.HISTORY[-2]["date"]}, indent=2) + "\n")
        config += "change_threshold_lines: 20\nfull_run_every_days: 3650\n"
    (state_dir / "config.yaml").write_text(config)
    print(f"built {args.dest} with {len(spec.HISTORY)} commits")


if __name__ == "__main__":
    main()
