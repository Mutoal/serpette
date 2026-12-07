#!/usr/bin/env python3
"""Deterministic checks for setup: no run without settings, the setup command, and the three profiles.
Run: python evals/test_setup.py

Builds a small repository with two teams and an ownership file in a temporary folder and runs the
scripts as a run does. No model, no network.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "serpette-run" / "scripts"
OWNERS = "*            @org/everyone\n/payments/   @org/payments\n/orders/     @org/orders\n"
SETUP = 3  # the exit code that means: set serpette up first


class Setup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        for args in (["init", "-q", "-b", "main"], ["config", "user.email", "me@example.com"], ["config", "user.name", "Me"]):
            self.git(*args)
        self.write(".git/info/exclude", ".serpette/\n")
        for path, text in {"CODEOWNERS": OWNERS, "payments/totals.py": "def total():\n    return 1\n",
                           "orders/api.py": "def api():\n    return 2\n", "orders/ledger.py": "LEDGER = 1\n"}.items():
            self.write(path, text)
        self.git("add", ".")
        self.git("commit", "-q", "-m", "start")
        for n in (2, 3):  # a file of the orders team that always changes with the payments code
            self.write("payments/totals.py", f"def total():\n    return {n}\n")
            self.write("orders/ledger.py", f"LEDGER = {n}\n")
            self.git("commit", "-q", "-am", f"change {n}")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, path, text):
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / path).write_text(text)

    def git(self, *args):
        done = subprocess.run(["git", *args], cwd=self.repo, env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def run_script(self, script, *args, code=0):
        done = subprocess.run([sys.executable, str(SCRIPTS / script), *args], cwd=self.repo, env=self.env,
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, code, done.stderr + done.stdout)
        out = done.stdout.strip()
        return json.loads(out) if out.startswith("{") else out or done.stderr.strip()

    def test_no_run_starts_without_settings(self):
        for script in ("change_budget.py", "run_plan.py"):
            said = self.run_script(script, code=SETUP)
            self.assertIn("serpette-settings", said, script)
            self.assertIn("profile", said)
        self.assertFalse((self.repo / ".serpette/state.json").exists(), "nothing is recorded before setup")

    def test_a_file_must_name_profile_and_platform_itself(self):
        for text, missing, present in (("profile: repo\n", "platform", "profile"), ("platform: local\n", "profile", "platform")):
            self.write(".serpette/config.yaml", text)
            said = self.run_script("change_budget.py", code=SETUP)
            self.assertIn(missing, said, text)
            self.assertNotIn(f"`{present}`", said, text)
        self.write(".serpette/config.yaml", "profile: repo\nplatform: local\n")
        self.assertEqual(self.run_script("change_budget.py"), "full")
        self.assertEqual(self.run_script("run_plan.py")["profile"], "repo")

    def test_solo_is_refused_with_its_new_name(self):
        self.write(".serpette/config.yaml", "profile: solo\nplatform: local\n")
        self.assertIn("profile: repo", self.run_script("change_budget.py", code=2))

    def test_repo_reads_everything_and_owners_do_not_limit_it(self):
        self.write(".serpette/config.yaml", "profile: repo\nplatform: local\n")
        out = self.run_script("scope.py")
        self.assertEqual((out["vision"], out["action"], out["vision_files"], out["reach_files"]), ("all", "full", "all", "all"))
        self.assertEqual(self.run_script("run_plan.py")["phases"][-1]["phase"], "docs-sync")
        self.write(".serpette/config.yaml", "profile: repo\nplatform: local\naction: report\n")
        self.assertEqual([p["phase"] for p in self.run_script("run_plan.py")["phases"]], ["scan", "triage", "investigate"])

    def test_team_reads_the_files_that_share_knowledge_with_its_area_and_changes_only_the_area(self):
        self.write(".serpette/config.yaml", "profile: team\nplatform: local\nscope: [payments/]\n")
        out = self.run_script("scope.py")
        self.assertEqual(out["neighbours"], ["orders/ledger.py"])
        self.assertIn("orders/ledger.py", out["vision_files"])
        self.assertEqual(out["reach_files"], ["payments/totals.py"])

    def test_init_writes_a_file_every_script_accepts(self):
        out = self.run_script("settings.py", "init", "--profile", "repo", "--platform", "local")
        self.assertEqual(out["file"], ".serpette/config.yaml")
        self.assertEqual(self.run_script("change_budget.py"), "full")
        text = (self.repo / ".serpette/config.yaml").read_text()
        self.assertIn("profile: repo", text)
        self.assertIn("platform: local", text)
        self.assertIn("already", self.run_script("settings.py", "init", "--profile", "mine", "--platform", "local", code=2))
        self.assertEqual((self.repo / ".serpette/config.yaml").read_text(), text, "an existing file is never replaced")

    def test_init_takes_the_answers_for_a_team_and_refuses_an_area_with_nothing_in_it(self):
        said = self.run_script("settings.py", "init", "--profile", "team", "--platform", "local", "--scope", "nowhere/", code=2)
        self.assertIn("no file", said)
        self.assertFalse((self.repo / ".serpette/config.yaml").exists(), "nothing is written when the answers cannot work")
        self.run_script("settings.py", "init", "--profile", "team", "--platform", "github", "--owner", "@org/payments",
                        "--scope-name", "payments", "--action", "report")
        out = self.run_script("scope.py")
        self.assertEqual((out["vision"], out["action"], out["scope_name"]), ("area", "report", "payments"))
        self.assertEqual(out["reach_files"], ["payments/totals.py"])


if __name__ == "__main__":
    unittest.main()
