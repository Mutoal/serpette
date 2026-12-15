#!/usr/bin/env python3
"""Check which runner scripts/scan.py uses for vulture. No model and no outside tool is involved.

  test_scan_tools.py
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "skills/serpette-run/scripts"))
import scan  # noqa: E402

FILES = [Path("backend/app.py")]
FOUND = "backend/app.py:1: unused function 'old' (60% confidence)\n"
failures = []


def expect(what, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + what + (f": {detail}" if detail and not ok else ""))
    if not ok:
        failures.append(what)


def vulture_with(answers):
    """Run scan.vulture with each runner answering as given; return its signals and the runners tried."""
    tried = []

    def fake_run(command, cwd=".", timeout=None):
        tried.append(command[0])
        code = answers[command[0]]
        return None if code is None else subprocess.CompletedProcess(command, code, FOUND if code == 3 else "", "")

    real_run, real_read = scan.run, scan.read
    scan.run, scan.read = fake_run, lambda path: "def old():\n    pass\n"
    try:
        return scan.vulture(FILES), tried
    finally:
        scan.run, scan.read = real_run, real_read


def main():
    signals, tried = vulture_with({"pipx": 3, "uvx": 3})
    expect("pipx is tried first and uvx is left alone when pipx works", tried == ["pipx"], str(tried))
    expect("pipx output becomes a dead-code signal", [s["kind"] for s in signals] == ["dead-code"], str(signals))

    signals, tried = vulture_with({"pipx": None, "uvx": 3})
    expect("uvx is tried when pipx is not installed", tried == ["pipx", "uvx"], str(tried))
    expect("uvx output becomes a dead-code signal", [s["kind"] for s in signals] == ["dead-code"], str(signals))

    signals, tried = vulture_with({"pipx": 1, "uvx": 0})
    expect("uvx is tried when pipx fails", tried == ["pipx", "uvx"], str(tried))
    expect("a clean uvx run gives no signal", signals == [], str(signals))

    signals, tried = vulture_with({"pipx": None, "uvx": None})
    expect("with neither runner the scan says vulture could not run",
           [s["kind"] for s in signals] == ["tooling"], str(signals))

    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
