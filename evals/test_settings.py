#!/usr/bin/env python3
"""Deterministic checks for scripts/settings.py and the settings it writes. Run: python evals/test_settings.py

A setting is only changed if the scripts that read the config then behave differently, so the
checks set a value through settings.py and look at what run_plan.py, rank.py and the file say.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "serpette-run" / "scripts"
CONFIG = ".serpette/config.yaml"


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, script, *args, code=0):
        done = subprocess.run([sys.executable, str(SCRIPTS / script), *args], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(done.returncode, code, done.stderr + done.stdout)
        return json.loads(done.stdout) if done.stdout.strip().startswith("{") else done.stderr.strip() or done.stdout.strip()

    def set(self, key, value, code=0):
        return self.run_script("settings.py", "set", key, value, code=code)

    def plan(self):
        """The run plan, once the two settings a run needs are written (setup's part, not under test here)."""
        if "profile" not in (self.repo / CONFIG).read_text():
            self.set("profile", "repo")
            self.set("platform", "local")
        return self.run_script("run_plan.py")

    def shown(self, key):
        return next(s for s in self.run_script("settings.py", "show")["settings"] if s["key"] == key)

    def models(self):
        """The model each phase gets, as the config loader resolves it (the run plan lists only this run's phases)."""
        return {s["key"][7:]: s["value"] for s in self.run_script("settings.py", "show")["settings"]
                if s["key"].startswith("models.") and s["key"] != "models.all"}

    def test_show_lists_every_setting_with_its_default_and_what_it_does(self):
        out = self.run_script("settings.py", "show")
        keys = [s["key"] for s in out["settings"]]
        for key in ("change_threshold_lines", "max_deep_dives", "max_open_pulls", "platform", "fast_lane",
                    "models.all", "models.plan", "models.fast-lane-verify"):
            self.assertIn(key, keys)
        dives = self.shown("max_deep_dives")
        self.assertEqual((dives["value"], dives["default"], dives["set_in_file"]), ("all", "all", False))
        self.assertIn("all", dives["allowed"])
        self.assertTrue(all(s["what"] and s["allowed"] for s in out["settings"]))
        self.assertFalse((self.repo / CONFIG).exists(), "showing writes nothing")

    def test_every_default_in_the_config_loader_can_be_set(self):
        sys.path.insert(0, str(SCRIPTS))
        from serpette_config import DEFAULTS
        keys = {s["key"] for s in self.run_script("settings.py", "show")["settings"]}
        expected = {k for k in DEFAULTS if k != "models"} | {f"models.{p}" for p in DEFAULTS["models"]} | {"models.all"}
        self.assertEqual(keys, expected, "a setting the scripts read and nobody can adjust, or the other way round")

    def test_set_creates_the_file_and_the_scripts_read_the_value(self):
        out = self.set("max_deep_dives", "5")
        self.assertEqual((out["was"], out["now"]), ("all", 5))
        self.assertIn("max_open_pulls", out["caution"])
        self.assertEqual((self.repo / CONFIG).read_text(), "max_deep_dives: 5\n")
        self.assertEqual(self.plan()["max_deep_dives"], 5)
        self.assertTrue(self.shown("max_deep_dives")["set_in_file"])

    def test_set_changes_one_line_and_keeps_the_rest_of_the_file(self):
        (self.repo / ".serpette").mkdir()
        before = ("# Our settings\nchange_threshold_lines: 150  # agreed in March\n\nmodels:\n  scan: sonnet\n"
                  "  plan: opus # the hard part\n\nplatform: local\n")
        (self.repo / CONFIG).write_text(before)
        self.set("change_threshold_lines", "300")
        self.set("models.plan", "fable")
        self.set("models.verify", "fable")
        self.set("max_open_pulls", "2")
        self.assertEqual((self.repo / CONFIG).read_text(),
                         "# Our settings\nchange_threshold_lines: 300  # agreed in March\n\nmodels:\n  scan: sonnet\n"
                         "  plan: fable # the hard part\n  verify: fable\n\nplatform: local\nmax_open_pulls: 2\n")
        self.assertEqual((self.models()["plan"], self.models()["verify"]), ("fable", "fable"))

    def test_all_investigations(self):
        self.set("max_deep_dives", "3")
        self.assertNotIn("caution", self.set("max_deep_dives", "all"), "the default needs no warning")
        self.assertEqual(self.plan()["max_deep_dives"], "all")
        # triage must then decide every candidate, not stop at three
        ranking = [{"rank": n, "name": f"candidate {n}"} for n in range(1, 6)]
        (self.repo / ".serpette/ranking.json").write_text(json.dumps(ranking))
        (self.repo / ".serpette/signals.json").write_text("[]")
        (self.repo / "d.json").write_text(json.dumps([{"rank": n, "decision": "investigate"} for n in range(1, 6)]))
        self.assertEqual(self.run_script("rank.py", "--check", "d.json")["investigate"], [1, 2, 3, 4, 5])
        (self.repo / "d.json").write_text(json.dumps([{"rank": n, "decision": "investigate"} for n in range(1, 4)]))
        self.assertIn("rank 4", self.run_script("rank.py", "--check", "d.json", code=1))

    def test_one_line_sets_the_model_for_every_phase_and_a_phase_can_differ(self):
        out = self.set("models.all", "opus")
        self.assertIn("measured", out["caution"])
        self.assertEqual(set(self.models().values()), {"opus"})
        self.set("models.docs-sync", "haiku")
        models = self.models()
        self.assertEqual(models.pop("docs-sync"), "haiku")
        self.assertEqual(set(models.values()), {"opus"})

    def test_setting_every_phase_says_which_phases_keep_a_line_of_their_own(self):
        """The config template names every phase, so `models.all` alone changed nothing and said nothing."""
        (self.repo / ".serpette").mkdir()
        (self.repo / CONFIG).write_text("models:\n  scan: sonnet\n  plan: opus\n")
        out = self.set("models.all", "fable")
        self.assertEqual(out["own_line"], ["models.scan", "models.plan"])
        self.assertIn("reset", out["note"])
        self.assertEqual((self.models()["scan"], self.models()["plan"], self.models()["verify"]), ("sonnet", "opus", "fable"))
        self.assertNotIn("own_line", self.set("max_open_pulls", "4"))

    def test_reset_goes_back_to_the_default(self):
        self.set("models.all", "opus")
        self.set("max_deep_dives", "3")
        self.run_script("settings.py", "reset", "models.all")
        out = self.run_script("settings.py", "reset", "max_deep_dives")
        self.assertEqual((out["was"], out["now"]), (3, "all"))
        self.assertEqual(self.models()["scan"], "sonnet")
        self.assertNotIn("max_deep_dives", (self.repo / CONFIG).read_text())
        self.assertIn("already", self.run_script("settings.py", "reset", "max_deep_dives")["note"])

    def test_lists(self):
        self.set("fast_lane_keep", "pandas, src/legacy/report.py")
        self.assertIn("fast_lane_keep: [pandas, src/legacy/report.py]", (self.repo / CONFIG).read_text())
        self.assertEqual(self.shown("fast_lane_keep")["value"], ["pandas", "src/legacy/report.py"])
        self.set("lenses", "backend,data")
        self.assertEqual(self.plan()["lenses"], ["backend", "data"])

    def test_a_value_that_cannot_work_is_refused_and_nothing_is_written(self):
        for key, value, says in (("max_deep_dives", "many", "a whole number"), ("full_run_every_days", "0", "1 or more"),
                                 ("platform", "jira", "github, gitlab, local"), ("fast_lane", "maybe", "on, off"),
                                 ("models.plan", "the big one", "haiku"), ("models.review", "opus", "models.verify"),
                                 ("deep_dives", "4", "max_deep_dives"), ("lenses", "mobile", "frontend"),
                                 ("change_threshold_lines", "-5", "0 or more")):
            self.assertIn(says, self.set(key, value, code=2), (key, value))
        self.assertFalse((self.repo / CONFIG).exists())


if __name__ == "__main__":
    unittest.main()
