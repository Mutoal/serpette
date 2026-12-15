#!/usr/bin/env python3
"""Check that two definitions sharing only a name are a lead and never a candidate. No model is involved.

  test_same_name.py
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).parent.parent / "skills/serpette-run/scripts"
failures = []
FILES = {
    # only the name is shared
    "billing/charge.py": "def settle_account(account):\n    total = sum(i.amount for i in account.items)\n    account.close(total)\n    return total\n",
    "crm/merge.py": "def settle_account(left, right):\n    left.tags.update(right.tags)\n    right.archive()\n    return left\n",
    # the name and most of a short body are shared: too short for a near match, still a candidate
    "billing/format.py": "def money_label(value):\n    cents = round(value * 100)\n    return f'${cents // 100}.{cents % 100:02d}'\n",
    "crm/format.py": "def money_label(value):\n    cents = round(value * 100)\n    return f'${cents // 100}.{cents % 100:02d}'\n",
    # method names on unrelated classes, and a test double beside the real thing
    "billing/store.py": "class Ledger:\n    def execute(self, entry):\n        self.rows.append(entry)\n        return len(self.rows)\n",
    "crm/client.py": "class Mailer:\n    def execute(self, message):\n        self.queue.put(message)\n        return message.id\n",
    "billing/db.py": "def open_connection(url):\n    return Pool(url).acquire()\n",
    "tests/test_db.py": "def open_connection(url):\n    return FakeConnection()\n",
}


def expect(what, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + what + (f": {detail}" if detail and not ok else ""))
    if not ok:
        failures.append(what)


def run(*command):
    return subprocess.run([sys.executable, *map(str, command)], capture_output=True, text=True)


def names(items):
    return sorted({place.split()[-1] for item in items for place in item["locations"]})


def main():
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        subprocess.run(["git", "init", "-q", "."], check=True)
        for path, text in FILES.items():
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text(text)
        Path(".serpette").mkdir()
        Path(".serpette/config.yaml").write_text("profile: repo\nplatform: local\n")
        Path(".gitignore").write_text(".serpette/\n")
        subprocess.run(["git", "add", "-A"], check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "start"], check=True)

        found = json.loads(run(SCRIPTS / "build_index.py", "--query", "--all").stdout)
        expect("a method name on two unrelated classes is not reported", "execute" not in names(found), str(names(found)))
        expect("a name shared with a test file is not reported", "open_connection" not in names(found), str(names(found)))
        leads = [f for f in found if f.get("lead")]
        expect("a shared name with different bodies is reported as a lead", names(leads) == ["settle_account"], str(found))
        expect("a shared name with the same short body is not a lead",
               "money_label" in names(found) and "money_label" not in names(leads), str(found))

        scanned = run(SCRIPTS / "scan.py", "--full", "--no-tools")
        expect("the scan runs", scanned.returncode == 0, scanned.stderr)
        signals = json.loads(Path(".serpette/signals.json").read_text())
        lead_ids = {s["id"] for s in signals if s.get("lead")}
        expect("the lead is kept in the signals for the reading pass", len(lead_ids) == 1, str(signals))
        run(SCRIPTS / "rank.py")
        ranking = json.loads(Path(".serpette/ranking.json").read_text())
        files = [c["files"] for c in ranking]
        expect("two files whose only overlap is a name give no candidate",
               ["billing/charge.py", "crm/merge.py"] not in files and not lead_ids & {i for c in ranking for i in c["signals"]},
               str(files))
        expect("the same short body under one name is a candidate", ["billing/format.py", "crm/format.py"] in files, str(files))

        rest = [s["id"] for s in signals if not s.get("lead")]
        Path(".serpette/dispositions.txt").write_text("".join(f"{sid} discard checked\n" for sid in rest))
        books = run(SCRIPTS / "scan.py", "--account")
        expect("the books balance without a line for a lead", books.returncode == 0, books.stderr)

        run(SCRIPTS / "settings.py", "set", "same_name_min_similarity", "0")
        found = json.loads(run(SCRIPTS / "build_index.py", "--query", "--all").stdout)
        expect("the threshold is a setting: at 0 nothing is a lead", not any(f.get("lead") for f in found), str(found))
        refused = run(SCRIPTS / "settings.py", "set", "same_name_min_similarity", "150")
        expect("a threshold over 100 is refused", refused.returncode == 2, refused.stderr)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
