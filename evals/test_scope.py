#!/usr/bin/env python3
"""Deterministic checks for modes: profile, vision, action and reach. Run: python evals/test_scope.py

A small shared repository is built in a temporary folder: two teams, one developer ("me") whose
recent commits and uncommitted work are the touched files, and a colleague. Scripts are run as the
orchestrator runs them. No model, no network.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "serpette-run" / "scripts"
ME, COLLEAGUE = "me@example.com", "colleague@example.com"
HELPER = "def {name}(rows):\n    total = 0\n    for row in rows:\n        if row.amount > 0:\n            total += row.amount * row.rate\n    return round(total, 2)\n"
MINE = "profile: mine\nplatform: local\n"
OWNERS = "*            @org/everyone\n/payments/   @org/payments\n/orders/     @org/orders\n/payments/shared_rates.py @org/orders\n"


class Base(unittest.TestCase):
    config = MINE

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        self.repo.mkdir()
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", ME)
        self.git("config", "user.name", "Me")
        self.write(".git/info/exclude", ".serpette/\n")
        old = "2020-01-01T12:00:00"
        # the colleague's code, and a file of mine from long ago
        self.commit({"orders/totals.py": HELPER.format(name="order_total"), "orders/api.py": "def api():\n    return 1\n",
                     "payments/legacy.py": "def legacy():\n    return 0\n", "payments/shared_rates.py": "RATES = {}\n",
                     "CODEOWNERS": OWNERS, "docs/notes.md": "notes\n"}, COLLEAGUE, old)
        # two files that change together, twice
        for n in (1, 2):
            self.commit({"payments/refund.py": f"def refund():\n    return {n}\n", "orders/ledger.py": f"LEDGER = {n}\n"}, COLLEAGUE, old)
        # my recent work: a near-copy of the colleague's helper, and the refund file
        self.commit({"payments/totals.py": HELPER.format(name="payment_total"), "payments/refund.py": "def refund():\n    return 3\n"}, ME)
        self.write("payments/draft.py", "def draft():\n    return 1\n")
        self.git("add", "payments/draft.py")  # uncommitted work counts as touched
        if self.config:
            self.write(".serpette/config.yaml", self.config)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, path, text):
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / path).write_text(text)

    def git(self, *args, env=None):
        done = subprocess.run(["git", *args], cwd=self.repo, env=env or self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def commit(self, files, email, date=None):
        for path, text in files.items():
            self.write(path, text)
        env = {**self.env, "GIT_AUTHOR_EMAIL": email, "GIT_COMMITTER_EMAIL": email, "GIT_AUTHOR_NAME": email.split("@")[0],
               "GIT_COMMITTER_NAME": email.split("@")[0], **({"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date} if date else {})}
        self.git("add", *files, env=env)
        self.git("commit", "-q", "-m", "work", "--", *files, env=env)

    def run_script(self, script, *args, code=0):
        done = subprocess.run([sys.executable, str(SCRIPTS / script), *args], cwd=self.repo, env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, code, done.stderr + done.stdout)
        self.stderr = done.stderr
        return json.loads(done.stdout) if done.stdout.strip().startswith("{") else done.stdout.strip() or done.stderr.strip()

    def branch(self, name, *paths):
        self.git("checkout", "-q", "-b", name)
        self.commit({path: "# changed\n" for path in paths}, ME)
        self.git("checkout", "-q", "main")


class Mine(Base):
    """The default: what I touched and what sits next to it, read; only what I touched, changed."""

    def test_default_profile_is_mine(self):
        out = self.run_script("scope.py")
        self.assertEqual((out["profile"], out["vision"], out["action"], out["platform"]), ("mine", "touched", "safe", "local"))

    def test_touched_is_my_recent_commits_and_my_uncommitted_work(self):
        out = self.run_script("scope.py")
        self.assertEqual(out["touched"], ["payments/draft.py", "payments/refund.py", "payments/totals.py"])
        self.assertNotIn("payments/legacy.py", out["vision_files"], "nobody touched it lately and nothing ties it to my work")

    def test_neighbours_are_read_and_not_changed(self):
        out = self.run_script("scope.py")
        self.assertEqual(out["neighbours"], ["orders/totals.py", "orders/ledger.py"], "the near-copy first, then the file that changes with mine")
        self.assertEqual(out["vision_files"], sorted(out["touched"] + out["neighbours"]))
        self.assertEqual(out["reach_files"], ["payments/refund.py", "payments/totals.py"],
                         "not the neighbours, and not the file whose work is still uncommitted")

    def test_neighbours_are_capped(self):
        self.write(".serpette/config.yaml", MINE + "max_neighbours: 1\n")
        self.assertEqual(self.run_script("scope.py")["neighbours"], ["orders/totals.py"])

    def test_how_far_back_recent_goes_is_a_setting(self):
        self.write(".serpette/config.yaml", MINE + "touched_days: 5000\n")
        self.assertNotIn("orders/api.py", self.run_script("scope.py")["touched"])
        self.git("config", "user.email", COLLEAGUE)
        self.assertIn("orders/api.py", self.run_script("scope.py")["touched"])

    def test_a_branch_that_leaves_the_reach_is_refused(self):
        self.branch("serpette/1-mine", "payments/totals.py")
        self.branch("serpette/2-theirs", "orders/totals.py")
        self.assertEqual(self.run_script("scope.py", "check", "serpette/1-mine")["outside"], [])
        refused = self.run_script("scope.py", "check", "serpette/2-theirs", code=1)
        self.assertIn("orders/totals.py", refused)
        self.assertIn("@org/orders", refused, "it names who owns the file")
        self.branch("serpette/4-new", "payments/shared_dates.py")
        self.assertEqual(self.run_script("scope.py", "check", "serpette/4-new")["outside"], [], "a file the run adds is its own")

    def test_the_check_is_not_fooled_by_where_it_is_run_from(self):
        """Found in review: run from the work branch it compared the branch with itself, and the run's own
        commit made a colleague's file count as touched."""
        self.branch("serpette/2-theirs", "orders/totals.py")
        self.git("stash", "-q")
        self.git("checkout", "-q", "serpette/2-theirs")
        self.assertIn("--base", self.run_script("scope.py", "check", "serpette/2-theirs", code=2))
        self.assertIn("orders/totals.py", self.run_script("scope.py", "check", "serpette/2-theirs", "--base", "main", code=1))

    def test_a_branch_that_does_not_exist_is_not_a_branch_that_changes_nothing(self):
        self.assertIn("cannot compare", self.run_script("scope.py", "check", "serpette/no-such-branch", code=2))

    def test_a_lock_file_goes_with_its_manifest(self):
        self.commit({"payments/package-lock.json": "{}\n"}, COLLEAGUE, "2020-01-04T12:00:00")
        self.commit({"payments/package.json": "{}\n"}, ME)
        self.branch("serpette/6-deps", "payments/package.json", "payments/package-lock.json")
        self.branch("serpette/7-lock", "payments/package-lock.json")
        self.assertEqual(self.run_script("scope.py", "check", "serpette/6-deps")["outside"], [])
        self.assertIn("package-lock.json", self.run_script("scope.py", "check", "serpette/7-lock", code=1))

    def test_a_question_goes_to_the_owner_the_repository_names(self):
        self.write(".serpette/issues/001-x.md", "---\nid: 001\ntitle: t\nlabels: [serpette:confirmed, serpette:needs-human]\nstate: open\nparent:\n---\n\nBody\n")
        self.run_script("questions.py", "add", "--kind", "still-needed", "--about", "payments/totals.py", "--finding", "001", "--why", "It would go.")
        text = (self.repo / ".serpette/questions.md").read_text()
        self.assertIn("- Who probably knows: `@org/payments` (owns `payments/totals.py`)", text)
        self.git("rm", "-q", "CODEOWNERS")
        self.run_script("questions.py", "add", "--kind", "still-needed", "--about", "orders/api.py", "--finding", "001", "--why", "It would go.")
        self.assertIn("colleague (last changed `orders/api.py`", (self.repo / ".serpette/questions.md").read_text())

    def test_one_setting_overrides_the_profile(self):
        self.write(".serpette/config.yaml", MINE + "action: full\n")
        out = self.run_script("scope.py")
        self.assertEqual((out["profile"], out["vision"], out["action"]), ("mine", "touched", "full"))


class MineInARun(Base):
    """What the other scripts do with the scope."""

    def signals(self):
        return json.loads((self.repo / ".serpette/signals.json").read_text())

    def test_scan_keeps_only_signals_that_touch_the_vision(self):
        other = "def {name}(items):\n    seen = []\n    for item in items:\n        if item.sku not in seen:\n            seen.append(item.sku)\n    return sorted(seen)\n"
        self.commit({"orders/copy_a.py": other.format(name="copy_a"), "orders/copy_b.py": other.format(name="copy_b")}, COLLEAGUE)
        out = self.run_script("scan.py", "--full", "--no-tools")
        self.assertIn("vision touched: 5 files", out["scope"])
        vision = set(self.run_script("scope.py")["vision_files"])
        located = [s for s in self.signals() if s["locations"]]
        self.assertTrue(located)
        for s in located:
            self.assertTrue(vision & {l.split(":")[0].split(" ")[0] for l in s["locations"]}, s)
        pairs = [sorted(l.split(":")[0] for l in s["locations"]) for s in located if s["kind"] == "duplication"]
        self.assertIn(["orders/totals.py", "payments/totals.py"], pairs, "my copy of their helper is seen")
        self.assertNotIn(["orders/copy_a.py", "orders/copy_b.py"], pairs, "two copies in their code are not mine to read")
        self.write(".serpette/config.yaml", "profile: repo\nplatform: local\n")
        self.run_script("scan.py", "--full", "--no-tools")
        self.assertIn(["orders/copy_a.py", "orders/copy_b.py"], [sorted(l.split(":")[0] for l in s["locations"]) for s in self.signals() if s["kind"] == "duplication"])

    def test_reading_pass_answers_wholly_outside_the_vision_are_left_out(self):
        self.run_script("scan.py", "--full", "--no-tools")
        keys = [q["key"] for q in json.loads((SCRIPTS.parent / "references/reading-questions.json").read_text())]
        answers = [{"question": k, "concept": f"nothing for {k}", "places": [], "agree": None} for k in keys]
        answers += [{"question": "metrics", "concept": "totals", "places": ["orders/totals.py:1", "payments/totals.py:1"], "agree": True},
                    {"question": "constants", "concept": "their ledger", "places": ["orders/api.py:1", "payments/legacy.py:1"], "agree": False}]
        self.write(".serpette/reading.json", json.dumps(answers))
        out = self.run_script("scan.py", "--merge-reading", ".serpette/reading.json")
        self.assertEqual((out["signals_added"], out["outside_vision_left_out"]), (1, ["their ledger"]))
        read = [s["subject"] for s in self.signals() if s["source"].startswith("reading:")]
        self.assertEqual(read, ["totals"], "a concept none of my files states is not this run's to raise")
        self.write(".serpette/config.yaml", "profile: repo\nplatform: local\n")
        self.run_script("scan.py", "--full", "--no-tools")
        self.assertEqual(self.run_script("scan.py", "--merge-reading", ".serpette/reading.json")["signals_added"], 2)

    def test_action_decides_the_phases(self):
        phases = lambda: [p["phase"] for p in self.run_script("run_plan.py")["phases"]]  # noqa: E731
        self.assertEqual(phases(), ["scan", "fast-lane specify", "fast-lane execute", "fast-lane verify", "triage", "investigate", "ask"])
        self.write(".serpette/config.yaml", MINE + "action: report\n")
        self.assertEqual(phases(), ["scan", "triage", "investigate", "ask"])
        asks = next(p for p in self.run_script("run_plan.py")["phases"] if p["phase"] == "ask")
        self.assertEqual((asks["agent"], asks["model"]), ("serpette-planner", "opus"), "the planner asks, on the plan phase's model")
        self.write(".serpette/config.yaml", MINE + "action: full\n")
        self.assertEqual(phases()[-5:], ["plan", "specify", "execute", "verify", "docs-sync"])
        self.assertNotIn("ask", phases(), "a run that plans asks in the plan phase")

    def test_run_plan_says_what_the_run_covers(self):
        plan = self.run_script("run_plan.py")
        self.assertEqual({k: plan[k] for k in ("profile", "vision", "action", "vision_files", "reach_files", "scope_label")},
                         {"profile": "mine", "vision": "touched", "action": "safe", "vision_files": 5, "reach_files": 2, "scope_label": ""})
        self.write(".serpette/config.yaml", "profile: team\nplatform: github\nscope: [payments/]\nscope_name: payments\n")
        self.assertEqual(self.run_script("run_plan.py")["scope_label"], "serpette:scope/payments")
        self.assertNotIn("note", self.run_script("run_plan.py"))
        (self.repo / ".serpette/config.yaml").unlink()
        self.assertIn("serpette-settings", self.run_script("run_plan.py", code=3), "no run without settings")

    def test_ranking_marks_a_candidate_that_crosses_the_reach_and_names_the_owner(self):
        self.run_script("scan.py", "--full", "--no-tools")
        self.run_script("rank.py")
        ranking = json.loads((self.repo / ".serpette/ranking.json").read_text())
        copy = next(c for c in ranking if c["files"] == ["orders/totals.py", "payments/totals.py"])
        self.assertEqual((copy["reach"], copy["outside"]), ("crosses", [{"file": "orders/totals.py", "owners": ["@org/orders"]}]))
        self.assertEqual(copy["owners"], {"orders/totals.py": ["@org/orders"], "payments/totals.py": ["@org/payments"]},
                         "a report names the owners of every file, so it can be handed to the right team")
        self.write("d.json", json.dumps([{"rank": c["rank"], "decision": "investigate"} for c in ranking]))
        theirs = [c["rank"] for c in ranking if c["reach"] == "outside"]
        for rank in theirs:
            self.assertIn(f"rank {rank}: no file of it is in reach", self.run_script("rank.py", "--check", "d.json", code=1))

    def test_nothing_touched_lately_is_a_skip(self):
        self.git("config", "user.email", "newcomer@example.com")
        self.git("reset", "-q")
        self.assertEqual(self.run_script("change_budget.py"), "skip")
        self.assertIn("nothing touched", self.stderr)

    def test_fast_lane_holds_what_is_outside_the_reach(self):
        dead = "def unused_tool():\n    return 1\n"
        self.commit({"orders/old_tool.py": dead.replace("unused_tool", "unused_helper")}, COLLEAGUE, "2020-01-03T12:00:00")
        self.commit({"payments/old_tool.py": dead}, ME, "2020-01-03T12:00:00")
        self.commit({"payments/old_tool.py": dead + "\n"}, ME)  # touched again lately; first written long ago
        signals = [{"id": f"S-{n}", "kind": "dead-code", "source": "vulture", "subject": "", "evidence": "unused function 'unused'",
                    "locations": [f"{part}/old_tool.py:1"]} for n, part in enumerate(("orders", "payments"))]
        self.write(".serpette/signals.json", json.dumps(signals))
        # the lane wants code unchanged for 14 days, and touched means changed lately: look 20 days ahead
        later = (__import__("datetime").date.today() + __import__("datetime").timedelta(days=20)).isoformat()
        self.run_script("fast_lane.py", "--today", later)
        plan = json.loads((self.repo / ".serpette/fast_lane.json").read_text())
        self.assertEqual([i["path"] for g in plan["groups"] for i in g["items"]], ["payments/old_tool.py"])
        held = {h["item"]: h["reason"] for h in plan["held"]}
        self.assertIn("outside the reach", held.get("orders/old_tool.py", str(held)))
        self.assertIn("@org/orders", held["orders/old_tool.py"])


class Team(Base):
    config = "profile: team\nplatform: local\nowner: [@org/payments]\n"

    def test_area_from_the_ownership_file_and_the_last_pattern_wins(self):
        out = self.run_script("scope.py")
        self.assertEqual((out["vision"], out["action"]), ("area", "full"))
        ours = ["payments/draft.py", "payments/legacy.py", "payments/refund.py", "payments/totals.py"]
        self.assertEqual(out["reach_files"], ours)
        self.assertEqual(sorted(out["neighbours"]), ["orders/ledger.py", "orders/totals.py"],
                         "the copy of our helper and the file that changes with ours are read, not changed")
        self.assertEqual(out["vision_files"], sorted(ours + out["neighbours"]))

    def test_area_from_paths_leaves_out_files_someone_else_owns(self):
        self.write(".serpette/config.yaml", self.config + "scope: [payments/, docs/]\n")
        out = self.run_script("scope.py")
        self.assertIn("payments/shared_rates.py", out["vision_files"])
        self.assertNotIn("payments/shared_rates.py", out["reach_files"], "inside our folder, owned by another team")
        self.assertNotIn("docs/notes.md", out["reach_files"])
        self.branch("serpette/3-rates", "payments/shared_rates.py")
        self.assertIn("payments/shared_rates.py", self.run_script("scope.py", "check", "serpette/3-rates", code=1))
        self.branch("serpette/5-new", "orders/new_helper.py")
        self.assertIn("orders/new_helper.py", self.run_script("scope.py", "check", "serpette/5-new", code=1), "a new file in another team's folder")

    def test_moving_another_teams_file_into_our_folder_is_seen(self):
        self.write(".serpette/config.yaml", self.config + "scope: [payments/]\n")
        self.git("checkout", "-q", "-b", "serpette/8-move")
        self.git("mv", "orders/api.py", "payments/api.py")
        self.git("commit", "-q", "-m", "move", "--", "orders/api.py", "payments/api.py")
        self.git("checkout", "-q", "main")
        self.assertIn("orders/api.py", self.run_script("scope.py", "check", "serpette/8-move", code=1))

    def test_an_area_where_nothing_may_be_changed_is_refused(self):
        self.write(".serpette/config.yaml", "profile: team\nplatform: local\nscope: [orders/]\nowner: [@org/payments]\n")
        self.assertIn("no file in reach", self.run_script("change_budget.py", code=2))
        self.write(".serpette/config.yaml", "profile: team\nplatform: local\nscope: [orders/]\nowner: [@org/payments]\naction: report\n")
        self.assertEqual(self.run_script("change_budget.py"), "full", "reading it is still allowed")

    def test_owner_written_as_one_name_or_in_quotes_still_works(self):
        for written in ("@org/payments", '["@org/payments"]', "'@org/payments'"):
            self.write(".serpette/config.yaml", f"profile: team\nplatform: local\nowner: {written}\n")
            self.assertEqual(len(self.run_script("scope.py")["reach_files"]), 4, written)

    def test_without_an_ownership_file_nothing_is_refused_on_ownership(self):
        self.git("rm", "-q", "CODEOWNERS")
        self.write(".serpette/config.yaml", self.config + "scope: [payments/]\n")
        out = self.run_script("scope.py")
        self.assertIn("payments/shared_rates.py", out["reach_files"])

    def test_ownership_patterns_the_hosts_accept(self):
        self.write("CODEOWNERS", "**/logs @Org/Ops\n/apps/**/x.js @org/web\ndocs/* @org/docs\n*.md @org/writers\n")
        asked = ["logs/a.txt", "deep/logs/a.txt", "apps/x.js", "apps/a/b/x.js", "docs/a.txt", "docs/deep/a.txt", "deep/readme.md"]
        self.assertEqual(self.run_script("scope.py", "owners", *asked)["owners"], {
            "logs/a.txt": ["@org/ops"], "deep/logs/a.txt": ["@org/ops"], "apps/x.js": ["@org/web"], "apps/a/b/x.js": ["@org/web"],
            "docs/a.txt": ["@org/docs"], "docs/deep/a.txt": [], "deep/readme.md": ["@org/writers"]})

    def test_owner_names_are_compared_without_case(self):
        self.write(".serpette/config.yaml", "profile: team\nplatform: local\nowner: [@ORG/Payments]\n")
        self.assertEqual(len(self.run_script("scope.py")["reach_files"]), 4)

    def test_owners_of_a_file(self):
        out = self.run_script("scope.py", "owners", "payments/totals.py", "payments/shared_rates.py", "docs/notes.md")
        self.assertEqual(out["owners"], {"payments/totals.py": ["@org/payments"], "payments/shared_rates.py": ["@org/orders"],
                                         "docs/notes.md": ["@org/everyone"]})


class Profiles(Base):
    def test_each_profile_sets_vision_action_and_where_findings_go(self):
        for profile, expected in (("repo", ("all", "full")), ("mine", ("touched", "safe"))):
            self.write(".serpette/config.yaml", f"profile: {profile}\nplatform: github\n")
            out = self.run_script("scope.py")
            self.assertEqual((out["vision"], out["action"], out["platform"]), expected + ("github",), profile)
        self.write(".serpette/config.yaml", "profile: repo\nplatform: github\n")
        whole = self.run_script("scope.py")
        self.assertEqual((whole["vision_files"], whole["reach_files"]), ("all", "all"),
                         "the ownership file names owners, it does not limit a whole-repository run")

    def test_combinations_that_cannot_work_are_refused(self):
        for config, says in ((MINE + "vision: area\n", "scope"), ("profile: team\nplatform: github\nscope: [payments/]\n", "scope_name"),
                             ("profile: team\nplatform: local\nscope: [nowhere/]\n", "no file")):
            self.write(".serpette/config.yaml", config)
            self.assertIn(says, self.run_script("scope.py", code=2), config)
            self.assertIn(says, self.run_script("change_budget.py", code=2), config)

    def test_settings_can_repair_a_file_that_is_already_wrong(self):
        self.write(".serpette/config.yaml", "profile: team\nplatform: github\n")  # written by hand: an area with nothing to say where
        self.run_script("settings.py", "set", "max_deep_dives", "2")
        self.run_script("settings.py", "set", "scope", "payments/")
        self.run_script("settings.py", "set", "scope_name", "payments")
        self.assertEqual(self.run_script("scope.py")["vision"], "area")
        self.write(".serpette/config.yaml", "profile: everyone\n")
        self.assertIn("profile", self.run_script("scope.py", code=2))
        self.assertTrue(self.run_script("settings.py", "show")["settings"])
        self.assertEqual(self.run_script("settings.py", "set", "profile", "repo")["now"], "repo")

    def test_settings_refuses_a_combination_before_writing_it(self):
        (self.repo / ".serpette/config.yaml").unlink()
        self.assertIn("scope", self.run_script("settings.py", "set", "vision", "area", code=2))
        self.assertFalse((self.repo / ".serpette/config.yaml").exists())
        self.run_script("settings.py", "set", "scope", "payments/")
        out = self.run_script("settings.py", "set", "vision", "area")
        self.assertEqual((out["was"], out["now"]), ("all", "area"))
        self.assertIn("scope_name", self.run_script("settings.py", "set", "platform", "github", code=2), "an area on a shared tracker")
        self.run_script("settings.py", "set", "scope_name", "payments")
        self.run_script("settings.py", "set", "platform", "github")
        changed = self.run_script("settings.py", "set", "profile", "mine")
        self.assertEqual(changed["sets"], {"action": "safe"})
        self.assertEqual(changed["overridden_in_file"], ["vision"])


if __name__ == "__main__":
    unittest.main()
