#!/usr/bin/env python3
"""Check scripts/branch_check.py: a branch that pastes code or loses tests fails. No model is involved.

  test_branch_check.py
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

CHECK = Path(__file__).parent.parent / "skills/serpette-run/scripts/branch_check.py"
failures = []
FAKE = '''

class FakeConnection:
    def __init__(self, rows):
        self.rows = list(rows)
        self.statements = []
        self.closed = False

    def execute(self, statement, params=None):
        self.statements.append((statement, params))
        return self

    def fetchall(self):
        return list(self.rows)

    def close(self):
        self.closed = True
'''
TEST = '''import unittest

from app.{name} import {name}_total


class {title}Test(unittest.TestCase):
    def test_total(self):
        self.assertEqual({name}_total([1, 2]), 3)

    def test_empty(self):
        self.assertEqual({name}_total([]), 0)


if __name__ == "__main__":
    unittest.main()
'''
FILES = {
    "app/orders.py": "def orders_total(rows):\n    return sum(rows)\n",
    "app/refunds.py": "def refunds_total(rows):\n    return sum(rows)\n",
    "app/legacy.py": "def legacy_total(rows):\n    total = 0\n    for row in rows:\n        total += row\n    return total\n",
    "tests/test_orders.py": TEST.format(name="orders", title="Orders"),
    "tests/test_refunds.py": TEST.format(name="refunds", title="Refunds"),
    "tests/test_legacy.py": TEST.format(name="legacy", title="Legacy"),
}


def expect(what, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + what + (f": {detail}" if detail and not ok else ""))
    if not ok:
        failures.append(what)


def git(*args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True, capture_output=True)


def branch(name, changes, removed=()):
    """Cut a branch from main with the given file contents, and come back."""
    git("checkout", "-q", "-b", name, "main")
    for path, text in changes.items():
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text)
    for path in removed:
        Path(path).unlink()
    git("add", "-A")
    git("commit", "-qm", name)
    git("checkout", "-q", "main")


def check(name, *extra):
    result = subprocess.run([sys.executable, str(CHECK), name, "--base", "main", *extra], capture_output=True, text=True)
    return result.returncode, json.loads(result.stdout) if result.stdout.strip() else {"error": result.stderr}


def main():
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        git("init", "-q", "-b", "main", ".")
        Path(".serpette").mkdir()
        Path(".serpette/config.yaml").write_text("profile: repo\nplatform: local\n")
        Path(".gitignore").write_text(".serpette/\n")
        for path, text in FILES.items():
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text(text)
        git("add", "-A")
        git("commit", "-qm", "start")

        split = lambda text: text.split("\n\nif __name__")  # noqa: E731
        pasted = {path: split(FILES[path])[0] + FAKE + "\n\nif __name__" + split(FILES[path])[1]
                  for path in ("tests/test_orders.py", "tests/test_refunds.py")}
        branch("paste", pasted)
        code, report = check("paste")
        found = report.get("duplication", {}).get("found", [])
        places = {f["added_at"].split(":")[0] for f in found} | {f["same_as"].split(":")[0] for f in found}
        expect("a class pasted into two files fails, naming both places",
               code == 1 and not report["duplication"]["pass"] and len(found) == 1
               and places == {"tests/test_orders.py", "tests/test_refunds.py"} and report["tests"]["pass"], str(report))

        branch("copy-existing", {"app/refunds.py": FILES["app/refunds.py"] + "\n\ndef refunds_slow(rows):\n    total = 0\n"
                                 "    for row in rows:\n        total += row\n    return total\n\n\ndef refunds_report(rows):\n"
                                 "    count = len(rows)\n    label = 'refunds'\n    top = max(rows)\n    low = min(rows)\n"
                                 "    mean = sum(rows) / count\n    return label, top, low, mean\n"})
        code, report = check("copy-existing")
        expect("new code that repeats nothing passes", code == 0 and report["pass"], str(report))

        long_body = "def summarise(rows):\n    count = len(rows)\n    label = 'orders'\n    top = max(rows)\n    low = min(rows)\n" \
                    "    mean = sum(rows) / count\n    spread = top - low\n    return label, top, low, mean, spread\n"
        branch("grow", {"app/legacy.py": FILES["app/legacy.py"] + "\n\n" + long_body})
        git("merge", "-q", "grow")
        branch("repeat-existing", {"app/orders.py": FILES["app/orders.py"] + "\n\n" + long_body})
        code, report = check("repeat-existing")
        expect("a block that already exists elsewhere fails", code == 1 and
               [(f["added_at"].split(":")[0], f["same_as"].split(":")[0]) for f in report["duplication"]["found"]]
               == [("app/orders.py", "app/legacy.py")], str(report))
        branch("move", {"app/orders.py": FILES["app/orders.py"] + "\n\n" + long_body, "app/legacy.py": FILES["app/legacy.py"]})
        code, report = check("move")
        expect("a block moved from one file to another passes", code == 0 and report["duplication"]["pass"], str(report))

        after_main = FILES["tests/test_orders.py"] + "\n\nclass OrdersEdgeTest(unittest.TestCase):\n    def test_negative(self):\n" \
                                                     "        self.assertEqual(orders_total([-1, 1]), 0)\n"
        branch("after-main", {"tests/test_orders.py": after_main})
        code, report = check("after-main")
        expect("a test class below unittest.main() fails", code == 1 and not report["tests"]["pass"]
               and any("tests/test_orders.py:18" in p for p in report["tests"]["problems"]), str(report))

        git("merge", "-q", "after-main")
        branch("touch", {"tests/test_orders.py": after_main.replace("[1, 2]), 3", "[1, 2, 3]), 6")})
        code, report = check("touch")
        expect("one that was there before is listed and does not fail the branch",
               code == 0 and report["tests"]["pass"] and len(report["tests"]["there_before"]) == 1, str(report))
        git("reset", "-q", "--hard", "HEAD~1")

        branch("fewer", {"tests/test_refunds.py": FILES["tests/test_refunds.py"].replace(
            "    def test_empty(self):\n        self.assertEqual(refunds_total([]), 0)\n", "")})
        code, report = check("fewer")
        expect("a branch with fewer tests fails", code == 1 and report["tests"]["counts"]["python"] == {"base": 6, "head": 5}, str(report))
        code, report = check("fewer", "--tests-removed")
        expect("fewer tests pass when the spec removes them", code == 0 and report["tests"]["fewer_allowed_by_spec"], str(report))

        branch("removal", {}, removed=["app/refunds.py"])
        code, report = check("removal")
        expect("a correct removal passes both checks", code == 0 and report["duplication"]["pass"] and report["tests"]["pass"], str(report))

        git("rm", "-rq", "tests")
        git("commit", "-qm", "no tests")
        branch("untested", {"app/orders.py": FILES["app/orders.py"] + "\n\ndef orders_count(rows):\n    return len(rows)\n"})
        code, report = check("untested")
        expect("with no tests to count the report says not checked, not pass",
               report["tests"]["status"] == "not checked" and report["tests"]["pass"] is False and code == 0, str(report))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
