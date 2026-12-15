#!/usr/bin/env python3
"""Check how scripts/scan.py runs vulture and reads knip. No model and no outside tool is involved.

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


def knip_with(stdout):
    """Run scan.knip with knip printing the given text; return its signals."""
    real_run = scan.run
    scan.run = lambda command, cwd=".", timeout=None: subprocess.CompletedProcess(command, 0, stdout, "")
    try:
        return scan.knip([Path("frontend/package.json")])
    finally:
        scan.run = real_run


def main():
    report = '{"issues":[{"file":"src/old.ts","files":true,"dependencies":[{"name":"moment"}]}]}'
    kinds = lambda signals: sorted(s["kind"] for s in signals)  # noqa: E731
    expect("knip's report is read", kinds(knip_with(report)) == ["dead-code", "unused-dependency"], str(knip_with(report)))
    noisy = "[analytics] vite mode=development\n[analytics] vite mode=production\n" + report + "\n"
    expect("knip's report is read after lines a config file printed",
           kinds(knip_with(noisy)) == ["dead-code", "unused-dependency"], str(knip_with(noisy)))
    expect("a clean report after such lines gives no signal",
           knip_with('[analytics] vite\n{"issues":[],"suppressed":[]}\n') == [])
    expect("output with no report says knip could not run",
           kinds(knip_with("[analytics] vite mode=development\n")) == ["tooling"])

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
