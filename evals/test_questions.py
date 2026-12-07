#!/usr/bin/env python3
"""Deterministic checks for scripts/questions.py. Run: python evals/test_questions.py"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "skills" / "serpette-run" / "scripts" / "questions.py"
ISSUE = "---\nid: {id}\ntitle: t\nlabels: [serpette:confirmed, serpette:needs-human]\nstate: open\nparent:\n---\n\nBody\n"


class QuestionsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        env = {**os.environ, "GIT_AUTHOR_NAME": "Sam", "GIT_COMMITTER_NAME": "Sam",
               "GIT_AUTHOR_EMAIL": "sam@example.com", "GIT_COMMITTER_EMAIL": "sam@example.com",
               "GIT_AUTHOR_DATE": "2026-07-08T12:00:00", "GIT_COMMITTER_DATE": "2026-07-08T12:00:00"}
        for path, text in {"app/legacy_export.py": "def build_edi_852():\n    pass\n",
                           "app/metrics.py": "def net_revenue(g, t, r):\n    return g - t - r\n\ndef sell_through(a, b):\n    return a / b\n",
                           "dbt/scorecard.sql": "select gross - trade as net_revenue, sold / shipped as sell_through\n",
                           "web/netRevenue.ts": "export const netRevenue = (g, t) => g - t;\n"}.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        for command in (["git", "init", "-q"], ["git", "add", "."], ["git", "commit", "-qm", "init"]):
            subprocess.run(command, cwd=self.repo, env=env, check=True)
        (self.repo / ".serpette").mkdir()
        (self.repo / ".serpette/config.yaml").write_text("profile: repo\nplatform: local\n")
        for number in ("003", "004"):
            (self.repo / ".serpette/issues").mkdir(parents=True, exist_ok=True)
            (self.repo / f".serpette/issues/{number}-x.md").write_text(ISSUE.format(id=number))

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, *args, code=0):
        done = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(done.returncode, code, done.stderr + done.stdout)
        return json.loads(done.stdout) if done.stdout.strip().startswith("{") else done.stderr

    def add_export(self, finding="003", **extra):
        return self.run_script("add", "--kind", "still-needed", "--about", "app/legacy_export.py", "--finding", finding,
                               "--why", "Deleting removes 22 lines.", "--date", "2026-12-03", **extra)

    def add_revenue(self, *about, finding="004", flags=(), code=0):
        about = about or ("app/metrics.py#net_revenue", "dbt/scorecard.sql#net_revenue")
        args = [x for a in about for x in ("--about", a)]
        return self.run_script("add", "--kind", "which-is-right", *args, "--finding", finding, "--why", "Reports differ.",
                               "--question", "Does net revenue subtract returns?", "--option", "Yes", "--option", "No",
                               "--date", "2026-12-03", *flags, code=code)

    def file(self):
        return self.repo / ".serpette/questions.md"

    def tick(self, qid, letter):
        head, _, rest = self.file().read_text().partition(f"## {qid}")
        self.file().write_text(head + f"## {qid}" + rest.replace(f"- [ ] {letter}:", f"- [x] {letter}:", 1))

    def test_add_is_fixed_format_and_byte_stable(self):
        first = self.add_export()
        text = self.file().read_text()
        self.assertEqual(first["status"], "added")
        self.assertIn("Does anyone outside this repository still need `app/legacy_export.py`?", text)
        self.assertIn("- Who probably knows: Sam (last changed `app/legacy_export.py`, 2026-07-08)", text)
        self.assertIn("- [ ] A: Yes: keep it\n- [ ] B: No: remove it", text)
        self.file().unlink()
        self.assertEqual(self.add_export()["id"], first["id"])
        self.assertEqual(self.file().read_text(), text)

    def test_same_question_worded_differently_is_not_added_twice(self):
        first = self.add_revenue()
        again = self.add_revenue("app/metrics.py:1#net_revenue", "web/netRevenue.ts#netRevenue", finding="009")
        self.assertEqual((again["status"], again["id"]), ("open", first["id"]))
        status = self.run_script("status")
        self.assertEqual(len(status["open"]), 1)
        self.assertEqual(status["open"][0]["findings"], ["004", "009"])

    def test_same_file_other_subject_is_refused_until_judged(self):
        first = self.add_revenue()
        about = ("app/metrics.py#sell_through", "dbt/scorecard.sql#sell_through")
        self.assertEqual(self.add_revenue(*about, code=1)["candidates"][0]["id"], first["id"])
        self.assertEqual(self.add_revenue(*about, flags=("--new",))["status"], "added")
        self.assertEqual(self.add_revenue("app/metrics.py", flags=("--same", first["id"]))["id"], first["id"])
        self.assertEqual(len(self.run_script("status")["open"]), 2)
        other = self.add_revenue(flags=("--new",))
        self.assertEqual(other["status"], "added")
        self.assertNotEqual(other["id"], first["id"])

    def test_bad_anchor_is_refused(self):
        self.assertIn("not a file", self.add_revenue("app/missing.py", code=1))
        self.assertIn("does not appear", self.add_revenue("app/metrics.py#gross_margin", code=1))
        self.assertIn("at least two places", self.add_revenue("app/metrics.py#net_revenue", code=1))

    def test_answer_becomes_record_and_is_never_asked_again(self):
        export, revenue = self.add_export(), self.add_revenue()
        status = self.run_script("status")
        self.assertEqual([f["action"] for f in status["findings"]], ["wait", "wait"])
        self.tick(export["id"], "A")
        head, _, tail = self.file().read_text().rpartition("Answer:\n")
        self.file().write_text(head + "Answer: with returns, do not restate\n" + tail)
        status = self.run_script("status")
        self.assertEqual(status["open"], [])
        self.assertEqual({f["finding"]: f["action"] for f in status["findings"]}, {"003": "close", "004": "replan"})
        self.assertEqual(status["records_to_write"], 2)
        written = self.run_script("records", "--date", "2026-12-04")["written"]
        self.assertEqual(written, ["docs/decisions/0001-still-needed-legacy-export.md",
                                   "docs/decisions/0002-which-is-right-metrics.md"])
        record = (self.repo / written[0]).read_text()
        self.assertIn(f"Answers: {export['id']} still-needed app/legacy_export.py", record)
        self.assertIn("## Decision\n\nA: Yes: keep it", record)
        self.assertEqual(self.run_script("records")["written"], [])
        again = self.add_export(finding="011")
        self.assertEqual((again["status"], again["effect"]), ("answered", "keep"))
        # The tracker folder is lost; only the committed decision records remain.
        self.file().unlink()
        self.assertEqual(self.add_export(finding="012"), {"status": "answered", "id": export["id"], "record": written[0]})
        self.assertEqual(self.add_revenue("web/netRevenue.ts#netRevenue", "app/metrics.py#net_revenue")["id"], revenue["id"])
        self.assertFalse(self.file().exists())

    def test_two_boxes_ticked_stays_open(self):
        export = self.add_export()
        self.tick(export["id"], "A")
        self.tick(export["id"], "B")
        status = self.run_script("status")
        self.assertEqual(status["unclear"][0]["id"], export["id"])
        self.assertEqual(status["findings"][0]["action"], "wait")
        self.assertEqual(status["needs_human_without_question"], ["004"])

    def test_malformed_file_is_refused_and_left_alone(self):
        self.add_export()
        broken = self.file().read_text().replace("- Kind: still-needed", "- Kind: maybe").replace("## Q-", "## Question ")
        self.file().write_text(broken)
        self.assertIn("malformed", self.run_script("status", code=2))
        self.assertIn("malformed", self.add_revenue(code=2))
        self.assertEqual(self.file().read_text(), broken)

    def test_pull_takes_answers_from_tracker_and_comments(self):
        export, revenue = self.add_export(), self.add_revenue()
        body = self.repo / "body.md"
        body.write_text(self.file().read_text().replace("- [ ] B: No: remove it", "- [x] B: No: remove it"))
        comments = self.repo / "comments.txt"
        comments.write_text(f"Thanks.\n{revenue['id']}: a\n{export['id']}: ignored, already ticked\n")
        taken = self.run_script("pull", "--body", str(body), "--comments", str(comments))
        self.assertEqual(taken["answers_taken"], sorted([export["id"], revenue["id"]]))
        answered = {a["id"]: a for a in self.run_script("status")["answered"]}
        self.assertEqual(answered[export["id"]]["effect"], "go")
        self.assertEqual(answered[revenue["id"]]["answer"], "A: Yes")
        # A stale copy of the body must not undo an answer.
        body.write_text(body.read_text().replace("- [x] B", "- [ ] B"))
        self.run_script("pull", "--body", str(body))
        self.assertEqual(len(self.run_script("status")["answered"]), 2)


if __name__ == "__main__":
    unittest.main()
