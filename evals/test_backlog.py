#!/usr/bin/env python3
"""Deterministic checks for day two: scripts/backlog.py, the change budget's own-merge discount,
signal accounting and saved run state. No model, no network. Run: python evals/test_backlog.py

One situation is built twice, on the local tracker and on GitHub (a stub `gh` first on PATH,
see stub_gh.py), and the same assertions run against both: the rules are the same, only the
place the issues live differs.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

EVALS = Path(__file__).resolve().parent
SCRIPTS = EVALS.parent / "skills" / "serpette-run" / "scripts"
ENV = {**os.environ, "GIT_AUTHOR_NAME": "Sam", "GIT_COMMITTER_NAME": "Sam",
       "GIT_AUTHOR_EMAIL": "sam@example.com", "GIT_COMMITTER_EMAIL": "sam@example.com",
       "GIT_AUTHOR_DATE": "2026-07-08T12:00:00", "GIT_COMMITTER_DATE": "2026-07-08T12:00:00"}
LEDGER = ("Ledger.\n\n## Queue\n\n1. **Dead helper in a.py**. `app/a.py` has a helper nothing calls.\n\n"
          "2. **Copy in b.py**. `app/b.py` repeats it.\n\n## Held\n\nNothing.\n")
# number, title, labels, parent, body
ISSUES = [(1, "serpette ledger", ["serpette:ledger"], None, LEDGER),
          (2, "Two", ["serpette:specified"], None, "Signals: S-aaaa1111\n"),
          (3, "Three", ["serpette:confirmed"], None, "Body\n"),
          (4, "Four", ["serpette:specified"], None, "Body\n"),
          (5, "Step of two", [], 2, "Body\n")]
# issue, branch, file it changes, how it ended: merged, squashed, open or declined
PULLS = [(2, "serpette/002-two", "app/a.py", "merged"), (4, "serpette/004-four", "app/b.py", "open")]


class Base(unittest.TestCase):
    platform = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        self.repo.mkdir()
        self.env = dict(ENV)
        for name in ("a", "b", "c"):
            self.write(f"app/{name}.py", f"def {name}():\n    return 1\n\n\ndef helper_{name}():\n    return 2\n")
        self.git("init", "-q", "-b", "main")
        self.git("config", "commit.gpgsign", "false")
        self.commit("init")
        self.write(".git/info/exclude", ".serpette/\n")
        self.write(".serpette/config.yaml", f"profile: repo\nplatform: {self.platform}\n")
        self.build(ISSUES, PULLS)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, path, text):
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / path).write_text(text)

    def git(self, *args):
        done = subprocess.run(["git", *args], cwd=self.repo, env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def branch(self, name, path, how):
        """Cut a branch that shortens one file and end it as a person would. Returns the merge commit, if any."""
        self.git("checkout", "-q", "-b", name)
        self.write(path, (self.repo / path).read_text().split("\n\n\n")[0] + "\n")
        self.commit(f"remove helper in {path}")
        self.git("checkout", "-q", "main")
        if how == "merged":
            self.git("merge", "-q", "--no-ff", "-m", f"Merge {name}", name)
        elif how == "squashed":
            self.git("merge", "-q", "--squash", name)
            self.commit(f"{name} (squashed)")
        return self.git("rev-parse", "HEAD") if how in ("merged", "squashed") else None

    def run_script(self, script, *args, code=0):
        done = subprocess.run([sys.executable, str(SCRIPTS / script), *args], cwd=self.repo, env=self.env,
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, code, done.stderr + done.stdout)
        self.stderr = done.stderr
        return json.loads(done.stdout) if done.stdout.strip().startswith("{") else done.stdout.strip() or done.stderr

    def numbers(self, rows, key="issue"):
        return [int(r[key]) for r in rows]


class Rules:
    """The checks both platforms must pass. Mixed into a Base subclass that knows how to build and read a tracker."""

    def test_merged_pull_closes_its_finding_and_its_steps_once(self):
        out = self.run_script("backlog.py")
        self.assertEqual(self.numbers(out["merged_now"]), [2])
        self.assertEqual({n: self.issue(n)["state"] for n in (2, 3, 5)}, {2: "closed", 3: "open", 5: "closed"})
        self.assertIn("serpette/002-two is merged into main", self.issue(2)["text"])
        writes = self.writes()
        again = self.run_script("backlog.py")
        self.assertEqual(again["merged_now"], [])
        self.assertEqual(self.writes(), writes, "a second run with nothing changed must write nothing")

    def test_part_of_a_finding_with_a_stage_of_its_own_outlives_the_merge(self):
        """Steps are a list inside the finding's issue now. A child issue that has a stage label is a
        finding split off from another (the part that keeps behaviour): merging the other's branch says
        nothing about it."""
        self.build(ISSUES + [(6, "Part of two that keeps behaviour", ["serpette:confirmed"], 2, "Body\n")],
                   [(2, "serpette/002-again", "app/c.py", "merged")])
        out = self.run_script("backlog.py")
        self.assertEqual({n: self.issue(n)["state"] for n in (2, 5, 6)}, {2: "closed", 5: "closed", 6: "open"})
        self.assertIn((6, "specify"), [(int(r["issue"]), r["start_at"]) for r in out["in_flight"]])
        again = self.run_script("backlog.py")
        self.assertEqual(again["merged_now"], [], "the open part must not make the merge look new every run")
        self.assertIn(6, self.numbers(again["in_flight"]))

    def test_tracker_is_sorted_the_same_way(self):
        out = self.run_script("backlog.py")
        self.assertEqual(self.numbers(out["waiting_for_merge"]), [4])
        self.assertEqual([(int(r["issue"]), r["start_at"]) for r in out["in_flight"]], [(4, "verify"), (3, "plan")])
        self.assertEqual([q["title"] for q in out["queue"]], ["Dead helper in a.py"])
        self.assertEqual([q["title"] for q in out["queue_waiting_on_branch"]], ["Copy in b.py"])
        self.assertEqual((out["available"], out["problems"], out.get("stopped")), (3, [], None))

    def test_take_fills_slots_part_way_first_then_from_the_queue_and_opens_no_issue(self):
        issues, ledger = self.count_issues(), self.issue(1)["text"]
        out = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertEqual([(int(w["issue"]), w["start_at"]) for w in out["work"][:2]], [(4, "verify"), (3, "plan")])
        new = out["work"][2]
        self.assertEqual((new["item"], new["title"], new["start_at"]), ("1", "Dead helper in a.py", "investigate"))
        self.assertIn("`app/a.py` has a helper nothing calls.", new["text"])
        self.assertEqual((out["investigations"], self.count_issues(), self.issue(1)["text"]), (1, issues, ledger),
                         "taking a queue item opens no issue and leaves the ledger as it was")
        again = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertEqual([w["start_at"] for w in again["work"]], ["verify", "plan", "investigate"])
        self.assertEqual(again["work"][2]["item"], "1", "an item nobody resolved is still the top of the queue")

    def big_queue(self, size=73):
        items = "".join(f"{n}. **Finding number {n} in the queue**. Signals: S-{n:08x}. `app/c.py` repeats something.\n\n"
                        for n in range(1, size + 1))
        self.rewrite(1, LEDGER, f"Ledger.\n\n## Queue\n\n{items}## Held\n\nNothing.\n")

    def test_a_queue_of_73_takes_no_more_than_the_slots(self):
        self.big_queue()
        issues = self.count_issues()
        out = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertEqual((out["slots"], len(out["work"]), out["investigations"]), (3, 3, 1), "two part-way, one from the queue")
        self.assertEqual(self.count_issues(), issues)
        refused = self.run_script("backlog.py", "resolve", "--item", "2", "--verdict", "rejected", "--reason", "x", code=1)
        self.assertIn("not on this run's work list", refused)
        self.run_script("backlog.py", "resolve", "--item", "1", "--verdict", "rejected", "--reason", "a deliberate copy")
        again = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertEqual(again["investigations"], 0, "a second take in the same run does not hand out the slot again")
        self.run_script("change_budget.py", "--record", "full")
        later = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertEqual([w.get("item") for w in later["work"]][2], "2", "the next run gets its own slots")

    def test_a_fast_lane_group_left_part_way_is_on_the_list_and_uses_no_slot(self):
        self.big_queue()
        self.label(4, "serpette:fast-lane")
        out = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertEqual([(int(w["issue"]), w["start_at"], w.get("fast_lane", False)) for w in out["work"][:2]],
                         [(4, "verify", True), (3, "plan", False)])
        self.assertEqual((out["slots"], out["investigations"]), (3, 2), "the three slots go to the finding and two queue items")

    def test_a_second_take_keeps_what_the_first_handed_out_and_the_finding_it_confirmed(self):
        self.big_queue()
        self.write(".serpette/config.yaml", f"profile: repo\nplatform: {self.platform}\nmax_deep_dives: 5\n")
        first = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertEqual([w.get("item") for w in first["work"]], [None, None, "1", "2", "3"])
        self.write(".serpette/evidence.md", "Checked.\n")
        found = self.run_script("backlog.py", "resolve", "--item", "1", "--verdict", "confirmed", "--evidence", ".serpette/evidence.md")
        again = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertEqual([w["item"] for w in again["work"] if "item" in w], ["2", "3"], "nothing is dropped and nothing is added")
        self.assertIn((int(found["issue"]), "plan"), [(int(w["issue"]), w["start_at"]) for w in again["work"] if "issue" in w],
                      "the finding this run confirmed goes on to its plan without a second slot")
        self.assertEqual(self.run_script("backlog.py", "resolve", "--item", "3", "--verdict", "rejected", "--reason", "x")["verdict"], "rejected")

    def test_a_run_cut_short_leaves_the_next_run_its_slots(self):
        self.big_queue()
        self.run_script("backlog.py", "take", "--run-type", "full")
        self.run_script("backlog.py", "resolve", "--item", "1", "--verdict", "rejected", "--reason", "a deliberate copy")
        self.run_script("change_budget.py")  # the next run starts; nobody recorded the one before
        later = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertEqual((later["investigations"], [w.get("item") for w in later["work"]][2]), (1, "2"))

    def test_verdicts_given_at_the_same_moment_are_all_kept(self):
        self.big_queue(12)
        self.write(".serpette/config.yaml", f"profile: repo\nplatform: {self.platform}\nmax_deep_dives: all\n")
        self.run_script("backlog.py", "take", "--run-type", "full")
        self.write(".serpette/evidence.md", "Checked.\n")
        issues = self.count_issues()
        calls = [["--item", str(n), "--verdict", "confirmed", "--evidence", ".serpette/evidence.md"] for n in (1, 2, 3, 4)] \
            + [["--item", str(n), "--verdict", "rejected", "--reason", "meant to differ"] for n in (5, 6, 7, 8)]
        running = [subprocess.Popen([sys.executable, str(SCRIPTS / "backlog.py"), "resolve", *call], cwd=self.repo, env=self.env,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for call in calls]
        results = [(p.communicate(), p.returncode) for p in running]
        self.assertEqual([code for _, code in results], [0] * 8, results)
        ledger = self.issue(1)["text"]
        promoted = re.findall(r"(?m)^\d+\. Promoted to issue (\d+)", ledger)
        self.assertEqual((len(set(promoted)), ledger.count("meant to differ. Rejected on"), self.count_issues()), (4, 4, issues + 4), ledger)
        left = self.run_script("backlog.py")
        self.assertEqual([q["item"] for q in left["queue"]], ["9", "10", "11", "12"])

    def test_the_verifiers_verdict_is_recorded_by_script(self):
        self.write(".serpette/review.md", "| 1 | Tests | pass |\n")
        out = self.run_script("backlog.py", "review", "--issue", "4", "--verdict", "pass", "--evidence", ".serpette/review.md")
        self.assertEqual((int(out["issue"]), out["label"]), (4, "serpette:verified"))
        labels = self.issue(4)["labels"]
        self.assertTrue("serpette:verified" in labels and "serpette:specified" not in labels, labels)
        after = self.run_script("backlog.py")
        self.assertEqual((self.numbers(after["in_flight"]), self.numbers(after["waiting_for_merge"])), ([3], [4]),
                         "verified and waiting for a person: no later run takes it up again")
        self.run_script("backlog.py", "review", "--issue", "4", "--verdict", "fail", "--evidence", ".serpette/review.md")
        self.assertIn("blocked", self.run_script("backlog.py")["stopped"], "a failed check stops the line")
        refused = self.run_script("backlog.py", "review", "--issue", "99", "--verdict", "pass", "--evidence", ".serpette/review.md", code=1)
        self.assertIn("no open issue 99", refused)

    def test_a_person_who_asks_for_everything_is_told_how_much_that_is(self):
        self.big_queue()
        issues = self.count_issues()
        out = self.run_script("backlog.py", "take", "--run-type", "backlog", "--all")
        self.assertEqual((out["slots"], out["investigations"]), ("all", 73))
        self.assertIn("73 investigations will start", out["note"])
        self.assertEqual(self.count_issues(), issues, "and still no issue is opened for an item nobody has confirmed")

    def test_a_rejected_finding_opens_no_issue_and_stays_in_the_ledger_with_its_reason(self):
        self.rewrite(1, "nothing calls.", "nothing calls. Signals: S-aaaa1111")
        issues = self.count_issues()
        self.run_script("backlog.py", "take", "--run-type", "full")
        out = self.run_script("backlog.py", "resolve", "--item", "1", "--verdict", "rejected",
                              "--reason", "loaded by name from config; see docs/decisions/0003")
        self.assertEqual((out["verdict"], self.count_issues()), ("rejected", issues))
        ledger = self.issue(1)["text"]
        self.assertRegex(ledger, r"## Rejected\n\n- \*\*Dead helper in a\.py\*\* \(S-aaaa1111\): loaded by name from config; "
                                 r"see docs/decisions/0003\. Rejected on \d{4}-\d\d-\d\d\.")
        self.assertNotIn("1. **Dead helper", ledger)
        self.run_script("change_budget.py", "--record", "full")
        later = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertNotIn("Dead helper in a.py", [w["title"] for w in later["work"]], "a rejected finding is not taken again")
        self.assertIn("Dead helper in a.py", [r["title"] for r in later["rejected"]])

    def test_a_confirmed_finding_becomes_one_issue(self):
        self.run_script("backlog.py", "take", "--run-type", "full")
        self.write(".serpette/evidence.md", "Nothing imports `helper_a`; added in the first commit and never called.\n")
        out = self.run_script("backlog.py", "resolve", "--item", "1", "--verdict", "confirmed", "--evidence", ".serpette/evidence.md",
                              "--needs-human")
        issue = self.issue(int(out["issue"]))
        self.assertEqual(sorted(issue["labels"]), ["serpette:confirmed", "serpette:needs-human"])
        self.assertIn("`app/a.py` has a helper nothing calls.", issue["text"])
        self.assertIn("Nothing imports `helper_a`", issue["text"])
        self.assertRegex(issue["text"], r"Confirmed from ledger issue 0*1, queue item 1, on \d{4}-\d\d-\d\d\.")
        self.assertRegex(self.issue(1)["text"], rf"1\. Promoted to issue {out['issue']} on \S+: Dead helper in a\.py")
        after = self.run_script("backlog.py")
        found = (int(out["issue"]), "Dead helper in a.py")
        self.assertIn(found, [(int(w["issue"]), w["title"]) for w in after["confirmed_not_planned"]],
                      "nobody has been asked anything yet, so it waits for a plan, not for a person")
        self.assertIn((found[0], "plan"), [(int(w["issue"]), w["start_at"]) for w in after["in_flight"]])
        self.assertNotIn(found[0], self.numbers(after["waiting_for_person"]))
        self.assertNotIn("Dead helper in a.py", [q["title"] for q in after["queue"]])
        self.write(".serpette/config.yaml", f"profile: repo\nplatform: {self.platform}\naction: report\n")
        report = self.run_script("backlog.py")
        self.assertNotIn(found[0], self.numbers(report["in_flight"]), "a run that only reports plans nothing")
        self.assertIn(found[0], self.numbers(report["confirmed_not_planned"]))

    def test_a_title_nobody_can_read_is_refused_and_the_item_stays_in_the_ledger(self):
        self.write(".serpette/evidence.md", "Checked.\n")
        for bad in ("app/a.py", "same-name match, similarity 0.0, 5 lines: helper_a, helper_c", "application/octet-stream", "identify()"):
            self.rewrite(1, "**Dead helper in a.py**", f"**{bad}**")
            self.run_script("backlog.py", "take", "--run-type", "full")
            issues, ledger = self.count_issues(), self.issue(1)["text"]
            refused = self.run_script("backlog.py", "resolve", "--item", "1", "--verdict", "confirmed",
                                      "--evidence", ".serpette/evidence.md", code=1)
            self.assertIn("cannot be used", refused, bad)
            self.assertEqual((self.count_issues(), self.issue(1)["text"]), (issues, ledger), bad)
            self.rewrite(1, f"**{bad}**", "**Dead helper in a.py**")
        self.rewrite(1, "**Dead helper in a.py**", "**app/a.py**")
        self.run_script("backlog.py", "take", "--run-type", "full")
        out = self.run_script("backlog.py", "resolve", "--item", "1", "--verdict", "confirmed", "--evidence", ".serpette/evidence.md",
                              "--title", "Nothing calls the helper in app/a.py")
        self.assertEqual(out["title"], "Nothing calls the helper in app/a.py")

    def test_issues_an_earlier_version_closed_as_rejected_are_still_read(self):
        self.label(3, "serpette:rejected")
        out = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertIn(3, [int(r["issue"]) for r in out["rejected"] if "issue" in r])
        self.assertNotIn(3, [int(w["issue"]) for w in out["work"] if "issue" in w])
        self.build(ISSUES + [(6, "Opened by an earlier version", ["serpette:hypothesis"], None, "Body\n")], [])
        self.write(".serpette/config.yaml", f"profile: repo\nplatform: {self.platform}\nmax_deep_dives: all\n")
        out = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertIn((6, "investigate"), [(int(w["issue"]), w["start_at"]) for w in out["work"] if "issue" in w])

    BOARD = ("| | |\n| --- | --- |\n"
             "| Pull requests merged / opened | 1 / 2 |\n"
             "| Rules given one definition | 1 |\n"
             "| Questions answered / asked | 1 / 2 |\n"
             "| Findings confirmed / rejected | 3 / 1 |\n"
             "| Net lines added (+) or removed (-) | production -4, tests 0, docs 0 |\n"
             "| Cost | $2.00 in total, $2.00 per merged pull request |\n"
             "| Since | 2026-07-01 |\n")

    def known_situation(self):
        """One pull merged for a rule that had two definitions, one waiting, one finding rejected, two questions, one answered."""
        self.rewrite(2, "Signals: S-aaaa1111", "Kind: knowledge-drift\n\nSignals: S-aaaa1111")
        self.run_script("backlog.py", "take", "--run-type", "full")
        self.run_script("backlog.py", "resolve", "--item", "1", "--verdict", "rejected", "--reason", "kept on purpose")
        self.label(3, "serpette:needs-human")
        for about, question in (("app/a.py#a", "Is a() meant to return 1?"), ("app/c.py#c", "Is c() still used by the partner feed?")):
            self.run_script("questions.py", "add", "--kind", "intended", "--about", about, "--finding", "3",
                            "--why", "The plan waits on this.", "--question", question)
        asked = self.repo / ".serpette/questions.md"
        asked.write_text(asked.read_text().replace("- [ ] A:", "- [x] A:", 1))
        self.publish_questions()
        self.write(".serpette/state.json", json.dumps({"first_run_date": "2026-07-01", "cost": {
            "usd": 2.0, "tokens": 1000000, "calls": 1, "unpriced_calls": 0, "through": "2026-07-01T00:00:00+00:00"}}))

    def test_the_scoreboard_counts_a_known_situation(self):
        self.known_situation()
        self.assertEqual(self.run_script("scoreboard.py") + "\n", self.BOARD)
        self.assertEqual(self.run_script("scoreboard.py") + "\n", self.BOARD, "the same state gives the same text")

    def test_the_scoreboard_never_prints_zero_for_what_nobody_counted(self):
        self.known_situation()
        self.rewrite(2, "Kind: knowledge-drift\n\n", "")
        (self.repo / ".serpette/state.json").unlink()
        board = self.run_script("scoreboard.py")
        for line in ("| Rules given one definition | not recorded |", "| Cost | not recorded |", "| Since | not recorded |"):
            self.assertIn(line, board)
        self.assertIn("| Pull requests merged / opened | 1 / 2 |", board, "what can be counted still is")

    def test_quiet_day_takes_only_what_the_setting_allows(self):
        self.write(".serpette/config.yaml", f"profile: repo\nplatform: {self.platform}\nquiet_day_backlog: 1\n")
        out = self.run_script("backlog.py", "take", "--run-type", "backlog")
        self.assertEqual([(int(w["issue"]), w["start_at"]) for w in out["work"]], [(4, "verify")])

    def test_the_cap_on_investigations_can_be_lifted(self):
        self.write(".serpette/config.yaml", f"profile: repo\nplatform: {self.platform}\nmax_deep_dives: 1\n")
        self.assertEqual(len(self.run_script("backlog.py", "take", "--run-type", "full")["work"]), 1)
        self.write(".serpette/config.yaml", f"profile: repo\nplatform: {self.platform}\nmax_deep_dives: all\n")
        out = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertEqual((out["slots"], len(out["work"]), out["queue"], out["investigations"]), ("all", 3, [], 1),
                         "everything part-way and everything in the queue that no open branch holds")
        self.assertIn("1 investigations will start", out["note"])

    def test_finding_outside_the_reach_is_listed_and_never_worked(self):
        self.label(3, "serpette:outside-reach")
        out = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertEqual(self.numbers(out["outside_reach"]), [3])
        self.assertNotIn(3, [int(w["issue"]) for w in out["work"] if "issue" in w])

    def test_blocked_issue_stops_new_work(self):
        self.label(3, "serpette:blocked")
        out = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertEqual((self.numbers(out["blocked"]), out["work"], out["available"]), ([3], [], 0))
        self.assertIn("blocked", out["stopped"])

    def test_too_many_branches_waiting_stops_new_work(self):
        self.write(".serpette/config.yaml", f"profile: repo\nplatform: {self.platform}\nmax_open_pulls: 1\n")
        out = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertEqual(out["work"], [])
        self.assertIn("max_open_pulls", out["stopped"])

    def test_reviewed_finding_is_not_part_way(self):
        self.review(4)
        out = self.run_script("backlog.py")
        self.assertEqual(self.numbers(out["in_flight"]), [3])

    def test_own_merged_branches_do_not_set_off_a_run(self):
        self.write(".serpette/config.yaml", f"profile: repo\nplatform: {self.platform}\nchange_threshold_lines: 5\n")
        self.write(".serpette/state.json", json.dumps({"last_run_commit": self.start, "last_full_run_date": TODAY}))
        self.assertEqual(self.run_script("change_budget.py"), "skip")
        self.assertRegex(self.stderr, r"changed_lines=0 files=1 own_merged_lines_left_out=[1-9]")
        self.write(".serpette/config.yaml", f"profile: repo\nplatform: {self.platform}\nchange_threshold_lines: 5\nquiet_day_backlog: 1\n")
        self.assertEqual(self.run_script("change_budget.py"), "backlog")

    def test_ledger_that_cannot_be_read_by_rule_is_a_problem(self):
        self.rewrite(1, "## Queue", "## Later")
        self.assertIn("has no `## Queue` section", self.run_script("backlog.py")["problems"][0])
        self.label(3, "serpette:ledger")
        self.assertRegex(self.run_script("backlog.py")["problems"][0], r"2 open ledger issues \(0*1, 0*3\)")

    def test_books_balance_only_when_the_issue_names_the_signal(self):
        self.write(".serpette/signals.json", json.dumps([
            {"id": "S-aaaa1111", "kind": "dead-code", "locations": ["app/a.py"], "evidence": "unused"},
            {"id": "S-bbbb2222", "kind": "dead-code", "locations": ["app/b.py"], "evidence": "unused"}]))
        self.write(".serpette/dispositions.txt", "S-aaaa1111 issue 2\nS-bbbb2222 discard too small\n")
        self.assertEqual(self.run_script("scan.py", "--account")["signals"], 2)
        self.write(".serpette/dispositions.txt", "S-aaaa1111 issue 3\nS-bbbb2222 ledger\n")
        refused = self.run_script("scan.py", "--account", code=1)
        self.assertIn("issue 3 does not exist or does not name S-aaaa1111", refused)
        self.assertIn("no issue labelled serpette:ledger names S-bbbb2222", refused)
        self.write(".serpette/dispositions.txt", "S-aaaa1111 issue 77\nS-bbbb2222 discard too small\n")
        self.assertIn("issue 77 does not exist", self.run_script("scan.py", "--account", code=1))


TODAY = __import__("datetime").date.today().isoformat()


class LocalTracker(Rules, Base):
    platform = "local"

    def build(self, issues, pulls):
        self.start = self.git("rev-parse", "HEAD")
        for number, title, labels, parent, body in issues:
            self.write(f".serpette/issues/{number:03d}-x.md",
                       f"---\nid: {number:03d}\ntitle: {title}\nlabels: [{', '.join(labels)}]\nstate: open\n"
                       f"parent: {'' if parent is None else f'{parent:03d}'}\n---\n\n{body}\n## Comments\n")
        for issue, branch, path, how in pulls:
            self.branch(branch, path, how)
            self.write(f".serpette/pulls/{issue:03d}.md",
                       f"---\nissue: {issue:03d}\nbranch: {branch}\nbase: main\nbase_commit: {self.start}\nstatus: open\n---\n\nx\n")

    def count_issues(self):
        return len(list((self.repo / ".serpette/issues").glob("*.md")))

    def publish_questions(self):
        pass  # on the local platform the file is the list

    def test_saving_writes_the_scoreboard_to_a_file_and_counts_each_cost_once(self):
        self.known_situation()
        (self.repo / ".serpette/state.json").write_text(json.dumps({"first_run_date": "2026-07-01"}))
        self.run_script("log_cost.py", "add", "--run", "r1", "--phase", "scan", "--model", "sonnet", "--tokens", "1000000")
        self.assertIn("scoreboard written", self.run_script("run_state.py", "save"))
        first = (self.repo / ".serpette/scoreboard.md").read_bytes()
        self.assertIn(self.BOARD.replace("$2.00 in total,", "$2.00 in total (an estimate for 1 of 1 runs, and a low one),").encode(), first)
        self.run_script("run_state.py", "save")
        self.assertEqual((self.repo / ".serpette/scoreboard.md").read_bytes(), first, "written twice from the same state, byte for byte")
        self.run_script("log_cost.py", "add", "--run", "r2", "--phase", "plan", "--model", "some-other-model", "--tokens", "5")
        self.run_script("run_state.py", "save")
        self.assertIn("| Cost | price unknown for 1 of 2 calls; $2.00 for the rest |", (self.repo / ".serpette/scoreboard.md").read_text())
        self.run_script("run_state.py", "save")
        self.assertIn("for 1 of 2 calls", (self.repo / ".serpette/scoreboard.md").read_text(), "records sharing a second are counted once each")

    def test_a_branch_nobody_wrote_a_pull_file_for_still_waits_for_a_person(self):
        self.write(".serpette/issues/006-x.md", "---\nid: 006\ntitle: Fast lane: delete one item\nlabels: [serpette:fast-lane, serpette:specified]\n"
                   "state: open\nparent:\n---\n\n1. `fast_lane.py --check backend-code` prints `\"pass\": true`.\n\n## Comments\n")
        self.branch("serpette/fast-backend-code", "app/c.py", "open")
        out = self.run_script("backlog.py")
        self.assertIn({"issue": "006", "branch": "serpette/fast-backend-code", "files": ["app/c.py"]}, out["waiting_for_merge"])
        self.assertIn(("006", "verify", True), [(r["issue"], r["start_at"], r.get("fast_lane")) for r in out["in_flight"]],
                      "the branch is there, so the change was made: what is left is the check")
        self.write(".serpette/review.md", "All pass.\n")
        self.run_script("backlog.py", "review", "--issue", "6", "--verdict", "pass", "--evidence", ".serpette/review.md")
        self.assertNotIn("006", [r["issue"] for r in self.run_script("backlog.py")["in_flight"]])
        self.git("merge", "-q", "--no-ff", "-m", "Merge", "serpette/fast-backend-code")
        self.assertEqual([m["issue"] for m in self.run_script("backlog.py")["merged_now"]], ["006"])
        self.assertEqual((self.issue(6)["state"], self.run_script("backlog.py")["merged_now"]), ("closed", []), "and the merge is remembered")

    def issue(self, number):
        text = next((self.repo / ".serpette/issues").glob(f"{number:03d}-*.md")).read_text()
        return {"state": re.search(r"(?m)^state: (\w+)", text).group(1), "text": text,
                "labels": re.search(r"(?m)^labels: \[(.*)\]", text).group(1).split(", ")}

    def label(self, number, name):
        path = next((self.repo / ".serpette/issues").glob(f"{number:03d}-*.md"))
        path.write_text(path.read_text().replace("labels: [", f"labels: [{name}, ", 1))

    def review(self, number):
        self.write(f".serpette/reviews/{number:03d}.md", "approved\n")

    def rewrite(self, number, old, new):
        path = next((self.repo / ".serpette/issues").glob(f"{number:03d}-*.md"))
        path.write_text(path.read_text().replace(old, new))

    def writes(self):
        return {str(p): p.read_text() for p in sorted((self.repo / ".serpette").rglob("*.md"))}


class GitHubTracker(Rules, Base):
    platform = "github"

    def build(self, issues, pulls):
        self.start = self.git("rev-parse", "HEAD")
        bin_dir = Path(self.tmp.name) / "bin"
        bin_dir.mkdir(exist_ok=True)
        (bin_dir / "gh").write_text(f"#!{sys.executable}\n" + (EVALS / "stub_gh.py").read_text())
        (bin_dir / "gh").chmod(0o755)
        self.data, self.log = Path(self.tmp.name) / "github.json", Path(self.tmp.name) / "gh.log"
        self.log.write_text("")
        self.env.update(PATH=f"{bin_dir}{os.pathsep}{self.env['PATH']}", STUB_GH_DATA=str(self.data),
                        STUB_GH_LOG=str(self.log))
        rows = [{"number": number, "title": title, "state": "OPEN", "comments": [],
                 "body": (f"Part of #{parent}\n\n" if parent else "") + body,
                 "labels": [{"name": name} for name in labels or ["serpette:step"]]} for number, title, labels, parent, body in issues]
        prs = []
        for issue, branch, path, how in pulls:
            commit = self.branch(branch, path, how)
            if how != "open":
                self.git("branch", "-D", branch)  # the repository deletes branches when a pull is closed
            prs.append({"number": len(issues) + len(prs) + 1, "headRefName": branch, "baseRefName": "main",
                        "state": {"open": "OPEN", "declined": "CLOSED"}.get(how, "MERGED"),
                        "body": f"Removes a helper.\n\nCloses #{issue}\n" if issue else "Removes a helper.\n",
                        "closingIssuesReferences": [{"number": issue}] if issue else [],
                        "mergeCommit": {"oid": commit} if commit else None, "additions": 0, "deletions": 4,
                        "files": [{"path": path, "additions": 0, "deletions": 4}], "reviews": []})
        self.data.write_text(json.dumps({"issues": rows, "pulls": prs}))

    def edit(self, change):
        data = json.loads(self.data.read_text())
        change(data)
        self.data.write_text(json.dumps(data))

    def count_issues(self):
        return len(json.loads(self.data.read_text())["issues"])

    def publish_questions(self):
        body = (self.repo / ".serpette/questions.md").read_text()
        self.edit(lambda d: d["issues"].append({"number": 9, "title": "serpette: questions for a person", "state": "OPEN",
                                                "body": body, "labels": [{"name": "serpette:questions"}], "comments": []}))

    def test_a_tracker_that_cannot_be_read_gives_not_recorded(self):
        self.env["STUB_GH_FAIL"] = "gh: not logged in"
        board = self.run_script("scoreboard.py")
        self.assertEqual(board.count("not recorded"), 7, board)
        self.assertNotRegex(board, r"\| 0")

    def issue(self, number):
        row = next(i for i in json.loads(self.data.read_text())["issues"] if i["number"] == number)
        return {"state": row["state"].lower(), "labels": [l["name"] for l in row["labels"]],
                "text": "\n".join([row["body"]] + [c["body"] for c in row["comments"]])}

    def label(self, number, name):
        self.edit(lambda d: next(i for i in d["issues"] if i["number"] == number)["labels"].append({"name": name}))

    def review(self, number):
        self.edit(lambda d: next(p for p in d["pulls"] if p["closingIssuesReferences"] == [{"number": number}])
                  ["reviews"].append({"state": "COMMENTED"}))

    def rewrite(self, number, old, new):
        self.edit(lambda d: [i.update(body=i["body"].replace(old, new)) for i in d["issues"] if i["number"] == number])

    def writes(self):
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        return [c for c in calls if c[1] in ("close", "edit", "create")]

    def ask(self, comment=None, tick=None):
        """A question about finding 3, published as the questions issue; the local copy stays unanswered."""
        self.label(3, "serpette:needs-human")
        asked = self.run_script("questions.py", "add", "--kind", "intended", "--about", "app/a.py#a", "--finding", "3",
                                "--why", "The plan waits on this.", "--question", "Is a() meant to return 1?")
        body = (self.repo / ".serpette/questions.md").read_text()
        if tick:
            body = body.replace(f"- [ ] {tick}:", f"- [x] {tick}:")
        self.edit(lambda d: d["issues"].append({
            "number": 9, "title": "serpette: questions for a person", "state": "OPEN", "body": body,
            "labels": [{"name": "serpette:questions"}],
            "comments": [{"body": f"{asked['id']}: {comment}"}] if comment else []}))
        return asked["id"]

    def test_an_answer_ticked_on_the_questions_issue_is_seen_without_being_fetched_by_hand(self):
        """On a real repository a person ticked five boxes and the next run, a skip, reported none answered:
        nothing had told it to fetch the issue before asking for the status."""
        qid = self.ask(tick="B")
        status = self.run_script("questions.py", "status")
        self.assertEqual(status["findings"], [{"finding": "3", "action": "replan", "questions": [qid]}])
        self.assertEqual(status["open"], [])
        self.assertIn("- [x] B:", (self.repo / ".serpette/questions.md").read_text())
        self.assertEqual(self.writes(), [], "reading answers writes nothing to the tracker")

    def test_publishing_opens_the_questions_issue_once_and_keeps_an_answer_given_meanwhile(self):
        self.assertIsNone(self.run_script("questions.py", "publish")["issue"], "no question, no issue")
        self.assertEqual(self.writes(), [])
        self.label(3, "serpette:needs-human")
        qid = self.run_script("questions.py", "add", "--kind", "intended", "--about", "app/a.py#a", "--finding", "3",
                              "--why", "The fix waits on this.", "--question", "Is a() meant to return 1?")["id"]
        out = self.run_script("questions.py", "publish")
        self.assertEqual((out["open"], out["answer_in"]), (1, f"issue #{out['issue']}"))
        self.assertIn(qid, self.issue(int(out["issue"]))["text"])
        self.assertIn("serpette:questions", self.issue(int(out["issue"]))["labels"])
        self.assertEqual(self.run_script("questions.py", "status")["findings"][0]["action"], "wait")
        self.edit(lambda d: [i.update(body=i["body"].replace("- [ ] B:", "- [x] B:")) for i in d["issues"] if i["number"] == int(out["issue"])])
        again = self.run_script("questions.py", "publish")
        self.assertEqual((again["issue"], again["open"]), (out["issue"], 0), "the same issue, and the tick is not written over")
        self.assertIn("- [x] B:", self.issue(int(out["issue"]))["text"])

    def test_a_named_scope_reads_its_own_questions_issue(self):
        qid = self.ask(tick="B")
        self.write(".serpette/config.yaml", "profile: repo\nplatform: github\nscope_name: payments\n")
        self.assertEqual(self.run_script("questions.py", "status")["findings"], [], "that issue and finding belong to no named scope")
        self.scoped("payments", 3, 9)
        self.assertEqual(self.run_script("questions.py", "status")["findings"], [{"finding": "3", "action": "replan", "questions": [qid]}])

    def test_an_answer_given_in_a_comment_is_seen_too(self):
        self.ask(comment="A")
        self.assertEqual(self.run_script("questions.py", "status")["findings"][0]["action"], "close")

    def test_an_unanswered_question_waits(self):
        self.ask()
        status = self.run_script("questions.py", "status")
        self.assertEqual((status["findings"][0]["action"], len(status["open"])), ("wait", 1))

    def test_status_without_the_tracker_is_a_refusal_not_an_empty_list(self):
        self.ask(tick="B")
        self.env["STUB_GH_FAIL"] = "1"
        self.assertIn("questions.py:", self.run_script("questions.py", "status", code=1))

    def scoped(self, name, *numbers):
        for number in numbers:
            self.label(number, f"serpette:scope/{name}")

    def test_a_named_scope_sees_only_its_own_issues_and_marks_what_it_opens(self):
        """Two teams on one repository: each run sorts its own findings and promotes from its own ledger."""
        self.scoped("payments", 1, 2, 3, 5)
        self.write(".serpette/config.yaml", "profile: repo\nplatform: github\nscope_name: payments\n")
        out = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertEqual([int(r["issue"]) for r in out["in_flight"]], [3], "issue 4 belongs to another scope")
        self.assertEqual(self.numbers(out["waiting_for_merge"]), [], "and so does its pull request")
        self.assertEqual([q["title"] for q in out["queue_waiting_on_branch"]], ["Copy in b.py"], "which still holds the file it changes")
        self.assertEqual([c for c in self.writes() if c[1] == "create"], [], "taking opens nothing")
        self.write(".serpette/evidence.md", "Checked.\n")
        self.run_script("backlog.py", "resolve", "--item", "1", "--verdict", "confirmed", "--evidence", ".serpette/evidence.md")
        created = [c for c in self.writes() if c[1] == "create"]
        self.assertEqual(len(created), 1)
        self.assertIn("serpette:scope/payments", created[0])

    def test_a_run_without_a_scope_name_leaves_named_scopes_alone(self):
        self.scoped("orders", 3)
        self.assertNotIn(3, [int(r["issue"]) for r in self.run_script("backlog.py")["in_flight"]])

    def test_a_file_someone_elses_open_pull_request_changes_is_held(self):
        self.edit(lambda d: d["pulls"].append({
            "number": 90, "headRefName": "feature/new-pricing", "baseRefName": "main", "state": "OPEN", "body": "Pricing.",
            "closingIssuesReferences": [], "mergeCommit": None, "additions": 5, "deletions": 1,
            "files": [{"path": "app/a.py", "additions": 5, "deletions": 1}], "reviews": []}))
        out = self.run_script("backlog.py")
        self.assertEqual(out["queue"], [])
        self.assertEqual({q["title"]: q["branch"] for q in out["queue_waiting_on_branch"]}["Dead helper in a.py"], ["feature/new-pricing"])
        self.assertEqual(self.numbers(out["waiting_for_merge"]), [4], "it is not one of serpette's, so it does not count against the cap")

    def test_squash_merge_with_the_branch_deleted_is_recognised(self):
        self.build(ISSUES, [(2, "serpette/002-two", "app/c.py", "squashed")])
        out = self.run_script("backlog.py")
        self.assertEqual((self.numbers(out["merged_now"]), out["branch_missing"]), ([2], []))
        self.assertEqual(self.issue(2)["state"], "closed")

    def test_issue_github_closed_already_still_gets_its_steps_closed(self):
        self.edit(lambda d: d["issues"][1].update(state="CLOSED"))
        self.run_script("backlog.py")
        self.assertEqual([c[:3] for c in self.writes()], [["issue", "close", "5"]])

    def test_pull_closed_without_merge_is_declined_and_left_alone(self):
        self.build(ISSUES, [(3, "serpette/003-three", "app/c.py", "declined")])
        out = self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertEqual(self.numbers(out["declined"]), [3])
        self.assertNotIn(3, [int(w["issue"]) for w in out["work"] if "issue" in w])
        self.assertEqual(self.writes(), [], "nothing is written: the declined finding is left alone, and taking opens no issue")
        self.assertEqual(self.issue(3), {"state": "open", "labels": ["serpette:confirmed"], "text": "Body\n"})

    def test_pull_that_names_no_issue_is_a_problem_and_still_counts_as_waiting(self):
        self.build(ISSUES, [(None, "serpette/fast-code", "app/b.py", "open")])
        out = self.run_script("backlog.py")
        self.assertRegex(out["problems"][0], r"pull 6 \(serpette/fast-code\) names no issue")
        self.assertEqual([q["title"] for q in out["queue_waiting_on_branch"]], ["Copy in b.py"])

    def test_closed_pull_that_names_no_issue_does_not_hide_the_tracker(self):
        for how in ("merged", "declined"):
            self.build(ISSUES, [(None, f"serpette/fast-{how}", "app/c.py", how)])
            out = self.run_script("backlog.py")
            self.assertEqual((self.numbers(out["in_flight"]), out["ledger"]), ([2, 4, 3], ["1"]), how)
            self.assertEqual(len(out["queue"]), 2, how)
            self.git("reset", "-q", "--hard", self.start)

    def test_pull_merged_into_another_branch_is_not_done(self):
        self.edit(lambda d: d["pulls"][0].update(baseRefName="release"))
        out = self.run_script("backlog.py")
        self.assertEqual((out["merged_now"], self.issue(2)["state"]), ([], "open"))
        self.assertIn("was merged into release, not main", out["problems"][0])
        self.assertNotIn(2, self.numbers(out["in_flight"]))

    def test_a_confirmed_finding_is_one_create_and_one_ledger_edit_and_a_rejected_one_is_one_edit(self):
        self.rewrite(1, "## Held", "3. **Third thing in c.py**. `app/c.py` has it.\n\n## Held")
        self.write(".serpette/config.yaml", "profile: repo\nplatform: github\nmax_deep_dives: all\n")
        self.run_script("backlog.py", "take", "--run-type", "full")
        self.assertEqual([c for c in self.writes() if c[1] != "close"], [], "taking writes nothing to the tracker")
        self.write(".serpette/evidence.md", "Checked.\n")
        self.run_script("backlog.py", "resolve", "--item", "1", "--verdict", "confirmed", "--evidence", ".serpette/evidence.md")
        self.run_script("backlog.py", "resolve", "--item", "3", "--verdict", "rejected", "--reason", "meant to differ")
        calls = [c for c in self.writes() if c[1] != "close"]
        self.assertEqual([c[:2] for c in calls], [["issue", "create"], ["issue", "edit"], ["issue", "edit"]])
        self.assertEqual(calls[0][calls[0].index("--title") + 1], "Dead helper in a.py")
        self.assertEqual(calls[0][calls[0].index("--label") + 1], "serpette:confirmed")
        self.assertEqual((calls[1][2], calls[2][2]), ("1", "1"))

    def test_a_label_the_repository_lacks_is_created_before_the_issue_that_needs_it(self):
        self.run_script("backlog.py", "take", "--run-type", "full")
        self.write(".serpette/evidence.md", "Checked.\n")
        self.run_script("backlog.py", "resolve", "--item", "1", "--verdict", "confirmed", "--evidence", ".serpette/evidence.md", "--needs-human")
        calls = [c[:3] for c in self.writes() if c[1] == "create"]
        self.assertEqual(calls[0], ["label", "create", "serpette:needs-human"], "gh refuses an issue with a label nobody created")
        self.assertEqual(calls[1][:2], ["issue", "create"])

    def test_a_verdict_github_will_not_take_from_the_author_is_left_as_a_comment(self):
        self.env["STUB_GH_OWN_PULLS"] = "1"
        self.write(".serpette/review.md", "All pass.\n")
        self.run_script("backlog.py", "review", "--issue", "4", "--verdict", "pass", "--evidence", ".serpette/review.md")
        reviews = next(p for p in json.loads(self.data.read_text())["pulls"] if p["closingIssuesReferences"] == [{"number": 4}])["reviews"]
        self.assertEqual([(r["state"], "Verdict: approved." in r["body"]) for r in reviews], [("COMMENTED", True)])
        self.assertIn("serpette:verified", self.issue(4)["labels"])
        refused = self.run_script("backlog.py", "review", "--issue", "3", "--verdict", "pass", "--evidence", ".serpette/review.md", code=1)
        self.assertIn("no open pull request closes #3", refused)

    def test_other_peoples_pulls_are_ignored(self):
        self.edit(lambda d: [p.update(headRefName="feature/" + p["headRefName"]) for p in d["pulls"]])
        out = self.run_script("backlog.py")
        self.assertEqual((out["merged_now"], out["waiting_for_merge"]), ([], []))

    def test_gh_that_fails_is_a_refusal_not_a_guess(self):
        self.env["STUB_GH_FAIL"] = "gh: To get started with GitHub CLI, please run: gh auth login"
        self.assertIn("gh label list failed: gh: To get started", self.run_script("backlog.py", code=1))
        self.assertIn("gh label list failed", self.run_script("scan.py", "--account", code=1))
        self.write(".serpette/config.yaml", "profile: repo\nplatform: github\nchange_threshold_lines: 3\n")
        self.write(".serpette/state.json", json.dumps({"last_run_commit": self.start, "last_full_run_date": TODAY}))
        self.assertEqual(self.run_script("change_budget.py"), "incremental")
        self.assertIn("own merged lines not left out", self.stderr)
        self.write(".serpette/config.yaml", "profile: repo\nplatform: github\n")
        self.assertIn("change_budget.py: gh label list failed", self.run_script("change_budget.py", code=1))

    def test_gh_not_installed_is_a_refusal(self):
        git_only = Path(self.tmp.name) / "git-only"
        git_only.mkdir()
        (git_only / "git").symlink_to(shutil.which("git"))
        self.env["PATH"] = str(git_only)
        self.assertIn("gh CLI is not installed", self.run_script("backlog.py", code=1))

    def test_gitlab_is_told_plainly(self):
        self.write(".serpette/config.yaml", "profile: repo\nplatform: gitlab\n")
        self.assertIn("local and github platforms only", self.run_script("backlog.py", code=1))
        self.assertEqual(self.writes(), [])


class GitHubRestTracker(GitHubTracker):
    """The same checks where the gh commands are refused and only `gh api` answers, as in a Claude Code
    cloud session: the scripts fall back to REST and the rules do not change."""

    def build(self, issues, pulls):
        super().build(issues, pulls)
        self.env["STUB_GH_NO_GRAPHQL"] = "1"

    def writes(self):
        """The REST writes, named as the gh commands they stand for."""
        found = []
        for call in (json.loads(line) for line in self.log.read_text().splitlines()):
            if call[0] != "api" or call[3] == "GET":
                continue
            parts, sent = call[1].removeprefix("repos/{owner}/{repo}/").split("/"), call[-1]
            if parts == ["labels"]:
                found.append(["label", "create", sent["name"]])
            elif parts == ["issues"]:
                found.append(["issue", "create", "--title", sent["title"], *[x for name in sent["labels"] for x in ("--label", name)]])
            elif parts[2:] != ["comments"]:
                found.append(["issue", "close" if sent.get("state") == "closed" else "edit", parts[1]])
        return found

    def test_the_gh_commands_are_tried_first_and_rest_serves_the_rest(self):
        self.run_script("backlog.py")
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(calls[0][:2], ["label", "list"])
        self.assertEqual({c[0] for c in calls[1:]}, {"api"}, "one refusal is enough: no command is tried twice")


class SavedState(Base):
    """A run in the cloud starts from a fresh checkout each day; the run state has to come from somewhere."""
    platform = "github"

    def build(self, issues, pulls):
        GitHubTracker.build(self, [], [])  # the change budget reads the tracker on a quiet day
        self.remote = Path(self.tmp.name) / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.remote)], check=True)
        self.git("remote", "add", "origin", str(self.remote))
        self.git("push", "-q", "origin", "main")

    def saved(self, *args):
        return subprocess.run(["git", "--git-dir", str(self.remote), *args], capture_output=True, text=True).stdout.strip()

    def test_no_saved_state_gives_a_full_run(self):
        self.assertIn("no saved state", self.run_script("run_state.py", "restore"))
        self.assertEqual(self.run_script("change_budget.py"), "full")

    def test_state_survives_a_fresh_checkout_even_after_a_skip(self):
        self.write(".serpette/state.json", json.dumps({"last_run_commit": self.git("rev-parse", "HEAD"),
                                                       "last_full_run_date": TODAY}))
        self.write("app/a.py", "def a():\n    return 3\n")
        self.commit("small change")
        self.assertEqual(self.run_script("change_budget.py"), "skip")
        state = (self.repo / ".serpette/state.json").read_text()
        self.assertIn("carried_over", state)
        self.assertIn("saved", self.run_script("run_state.py", "save"))
        self.assertEqual(self.git("status", "--porcelain"), "", "saving must not touch the working folder or the branch")
        self.assertEqual(self.saved("ls-tree", "--name-only", "serpette-state"), "README.md\nstate.json")

        fresh = Path(self.tmp.name) / "fresh"
        subprocess.run(["git", "clone", "-q", str(self.remote), str(fresh)], check=True, capture_output=True)
        self.repo = fresh
        self.write(".serpette/config.yaml", "profile: repo\nplatform: github\n")  # the team commits its config; here it is written again
        self.assertIn("restored", self.run_script("run_state.py", "restore"))
        self.assertEqual((fresh / ".serpette/state.json").read_text(), state)

        self.assertIn("unchanged", self.run_script("run_state.py", "save"))
        self.write(".serpette/state.json", state.replace("carried_over", "carried"))
        self.run_script("run_state.py", "save")
        self.assertEqual(self.saved("rev-list", "--count", "serpette-state"), "2")

    def test_serpette_working_files_are_not_new_work_and_stay_out_of_commits(self):
        """An agent told to commit before ending pushed .serpette/ to the base branch, and the next
        run took its own 1,960 lines of records for changed code."""
        self.write(".git/info/exclude", "")
        self.write(".serpette/state.json", json.dumps({"last_run_commit": self.git("rev-parse", "HEAD"),
                                                       "last_full_run_date": TODAY}))
        self.write(".serpette/signals.json", "line\n" * 500)
        self.git("add", "-f", ".serpette/signals.json")
        self.git("commit", "-q", "-m", "run records")
        self.assertEqual(self.run_script("change_budget.py"), "skip")
        self.assertIn("changed_lines=0", self.stderr)
        self.write(".serpette/ranking.json", "{}\n")
        self.assertEqual(self.git("status", "--porcelain", "-uall"), "?? .serpette/config.yaml",
                         "only the config is the team's to commit")
        self.run_script("change_budget.py")
        self.assertEqual((self.repo / ".git/info/exclude").read_text().count(".serpette/*"), 1, "written once")

    def test_two_scopes_keep_their_state_apart_on_the_one_branch(self):
        for name, commit in (("payments", "aaa"), ("orders", "bbb"), ("", "ccc")):
            self.write(".serpette/config.yaml", "profile: repo\nplatform: github\n" + (f"scope_name: {name}\n" if name else ""))
            self.write(".serpette/state.json", json.dumps({"last_run_commit": commit}))
            self.assertIn("saved", self.run_script("run_state.py", "save"))
        self.assertEqual(self.saved("ls-tree", "--name-only", "serpette-state").split(),
                         ["README-orders.md", "README-payments.md", "README.md", "state-orders.json", "state-payments.json", "state.json"])
        self.write(".serpette/config.yaml", "profile: repo\nplatform: github\nscope_name: payments\n")
        self.run_script("run_state.py", "restore")
        self.assertIn("aaa", (self.repo / ".serpette/state.json").read_text())
        self.assertIn("payments", self.saved("show", "serpette-state:README-payments.md"))

    def test_nothing_to_save_is_not_a_failure(self):
        self.assertIn("nothing to save", self.run_script("run_state.py", "save"))

    def test_a_person_can_read_the_state_on_the_branch(self):
        head = self.git("rev-parse", "HEAD")
        self.write(".serpette/state.json", json.dumps({"last_run_commit": head, "last_full_run_date": "2026-07-01",
                                                       "last_run_date": "2026-07-08", "last_run_type": "incremental",
                                                       "carried_over": {"lines": 12, "checked": "2026-07-09"}}))
        self.run_script("run_state.py", "save")
        page = self.saved("show", "serpette-state:README.md")
        for said in (f"`{head[:7]}`", "2026-07-08 (incremental)", "Last full run: 2026-07-01",
                     "12 (counted 2026-07-09)", "state.json", "## So far", "| Pull requests merged / opened |", "| Since |"):
            self.assertIn(said, page)
        self.assertIn("unchanged", self.run_script("run_state.py", "save"), "the same state and scoreboard push nothing")

    def test_state_that_cannot_be_read_is_not_saved(self):
        self.write(".serpette/state.json", "{half")
        self.assertIn("not valid JSON", self.run_script("run_state.py", "save", code=1))
        self.assertEqual(self.saved("branch", "--list", "serpette-state"), "")

    def test_a_missing_branch_leaves_the_state_on_disk_alone(self):
        self.write(".serpette/state.json", "{}\n")
        self.assertIn("keeping", self.run_script("run_state.py", "restore"))
        self.assertEqual((self.repo / ".serpette/state.json").read_text(), "{}\n")

    def test_on_the_local_platform_nothing_leaves_the_machine(self):
        self.write(".serpette/config.yaml", "profile: repo\nplatform: local\n")
        self.write(".serpette/state.json", "{}\n")
        self.assertIn("platform local", self.run_script("run_state.py", "save"))
        self.assertIn("platform local", self.run_script("run_state.py", "restore"))
        self.assertTrue((self.repo / ".serpette/scoreboard.md").exists(), "the scoreboard is a file here")
        self.assertEqual(self.saved("branch", "--list", "serpette-state"), "")


if __name__ == "__main__":
    unittest.main()
