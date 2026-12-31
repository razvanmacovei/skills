"""Questions, answers and denials you can tell apart: one numbered list of a task's
questions shared by the timeline, Progress and Needs you; who asked, who answered and when on every row; a denial
says what was denied and the manager's reply names it.
Fixtures follow the real overwatch-credentials-lock run (worker ow-cred-lock-fix): DENIED 14:43, the manager's
"denial noted" DECISION the same minute, a QUESTION at 14:44 answered by the manager 14:44, two journal questions.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import importlib
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import data  # noqa: E402
import views  # noqa: E402

NOW = datetime.datetime(2026, 10, 23, 15, 0)
TASK = "overwatch credentials lock"
W = "ow-cred-lock-fix"
DENIED = ("DENIED ow-cred-lock-fix: mutation check of the new bridge tests (copy the unpatched ow_bridge.py into my "
          "job scratch dir after rm -rf of that dir) was denied by the classifier; no reason text shown.")
QUESTION = "QUESTION ow-cred-lock-fix: check whether the `claude --bg` launcher orphans the lock too? I cannot spawn."
REPLY = "DECISION ow-cred-lock-fix: denial noted, not retried as sent."
ANSWER = "DECISION ow-cred-lock-fix: I will do a real spawn for your proof. Start your watcher now."
J1 = "Upstream /bug for claude 2.1.309 (short-lived `claude agents` exits holding the lock): file it?"
J2 = "README test count line (184) is stale (221 now); left alone"


def facts(question_ts="2026-10-23 14:44:10", reply_ts="2026-10-23 14:43:40"):
    return {W: {"first": "2026-10-23 14:31:00", "journal_writes": [], "msgs_in": [
        {"ts": reply_ts, "who": "overwatch", "text": REPLY},
        {"ts": "2026-10-23 14:44:30", "who": "overwatch", "text": ANSWER}], "msgs_out": [
        {"ts": "2026-10-23 14:43:05", "to": "overwatch", "text": DENIED},
        {"ts": question_ts, "to": "overwatch", "text": QUESTION}]}}


def manager_msgs(reply_ts="2026-10-23 14:43:40"):
    return data.manager_decisions({"msgs_out": [{"ts": reply_ts, "to": W, "text": REPLY},
                                                {"ts": "2026-10-23 14:44:30", "to": W, "text": ANSWER}]})


def questions(journal=(J1, J2), f=None, msgs=None):
    return data.task_questions(TASK, f or facts(), manager_msgs() if msgs is None else msgs, (), (), journal,
                               data.parse_local("2026-10-23 14:50:00"), W, now=NOW)


def timeline(qs=None, f=None, msgs=None, **kw):
    f = f or facts()
    msgs = manager_msgs() if msgs is None else msgs
    return data.task_timeline(TASK, [TASK, W], [], f, "", now=NOW, manager_msgs=msgs,
                              questions=qs if qs is not None else questions(f=f, msgs=msgs), **kw)


class NumberingTest(unittest.TestCase):
    def test_messages_first_then_the_journals_other_questions(self):
        qs = questions()
        self.assertEqual([(q["n"], q["msg"], q["text"][:12]) for q in qs],
                         [(1, True, "check whethe"), (2, False, "Upstream /bu"), (3, False, "README test ")])
        self.assertEqual(qs[0]["answer"]["by"], "manager")
        self.assertIsNone(qs[1]["answer"])

    def test_a_journal_question_that_is_a_message_keeps_the_message_number(self):
        qs = questions(journal=("check whether the claude --bg launcher orphans the lock too", J2))
        self.assertEqual([q["n"] for q in qs], [1, 2])
        self.assertTrue(qs[0]["journal"] and qs[0]["msg"])

    def test_a_later_message_never_renumbers_older_ones(self):
        f = facts()
        f[W]["msgs_out"].append({"ts": "2026-10-23 14:55:00", "to": "overwatch", "text": "QUESTION x: one more?"})
        qs = questions(journal=(), f=f)
        self.assertEqual([(q["n"], q["text"][:5]) for q in qs], [(1, "check"), (2, "one m")])

    def test_words(self):
        self.assertEqual(data.open_count_word(1), "1 open question for you")
        self.assertEqual(data.open_count_word(2), "2 open questions for you")
        self.assertEqual(data.numbers_word([2]), "question 2")
        self.assertEqual(data.numbers_word([2, 1]), "questions 1 and 2")
        self.assertEqual(data.numbers_word([1, 2, 3]), "questions 1, 2 and 3")


class TimelineTest(unittest.TestCase):
    def rows(self, evs):
        return [(e["at"].strftime("%H:%M"), e["kind"], e["label"]) for e in evs]

    def test_the_credentials_lock_story(self):
        got = self.rows(timeline())
        self.assertEqual([g for g in got if g[1] != "start"], [
            ("14:43", "denied", "denied by the classifier"),
            ("14:43", "reply", "reply to the denial of 14:43 · by the manager"),
            ("14:44", "question", "question 1 from ow-cred-lock-fix"),
            ("14:44", "answered", "answer to question 1 · by the manager"),
            ("14:50", "question", "question 2 from ow-cred-lock-fix (journal)"),
            ("14:50", "question", "question 3 from ow-cred-lock-fix (journal)"),
        ])  # the worker's copies of the two DECISIONs are not "message from the manager" rows as well

    def test_the_denial_says_what_was_denied(self):
        d = next(e for e in timeline() if e["kind"] == "denied")
        self.assertTrue(d["detail"].startswith("mutation check of the new bridge tests"), d["detail"])
        self.assertNotIn("DENIED", d["detail"])
        self.assertNotIn("was denied by the classifier", d["detail"])
        self.assertEqual((d["by"], d["reporter"], d["replied"]), ("the classifier", W, "the manager replied 14:43"))

    def test_a_reply_to_a_denial_is_not_the_answer_to_a_question_of_the_same_minute(self):
        # DENIED 14:43:05, reply 14:43:40, QUESTION 14:43:50: the question's minute floor (14:43:00) would take the reply
        f = facts(question_ts="2026-10-23 14:43:50")
        msgs = data.manager_decisions({"msgs_out": [{"ts": "2026-10-23 14:43:40", "to": W, "text": REPLY}]})
        f[W]["msgs_in"] = f[W]["msgs_in"][:1]
        qs = questions(journal=(), f=f, msgs=msgs)
        self.assertIsNone(qs[0]["answer"])
        got = self.rows(timeline(qs, f=f, msgs=msgs))
        self.assertIn(("14:43", "reply", "reply to the denial of 14:43 · by the manager"), got)
        self.assertIn(("14:43", "question", "question 1 from ow-cred-lock-fix"), got)

    def test_a_question_between_the_denial_and_the_decision_takes_the_decision(self):
        f = facts(question_ts="2026-10-23 14:43:20")
        qs = questions(journal=(), f=f)
        self.assertEqual(qs[0]["answer"]["text"], "denial noted, not retried as sent.")
        self.assertNotIn("reply", [e["kind"] for e in timeline(qs, f=f)])

    def test_one_decision_closing_two_questions_names_both(self):
        f = facts()
        f[W]["msgs_out"].append({"ts": "2026-10-23 14:44:20", "to": "overwatch", "text": "QUESTION x: and the font?"})
        evs = timeline(f=f, qs=questions(journal=(), f=f))
        self.assertEqual([e["label"] for e in evs if e["kind"] == "answered"], ["answer to questions 1 and 2 · by the manager"])

    def test_every_row_of_the_family_has_an_author_and_a_time(self):
        ans = {"task": TASK, "date": "2026-10-23", "time": "14:51", "kind": "answer", "text": "file it", "re": "worker " + W,
               "pending": True, "line": "- l1"}
        other = {"task": TASK, "date": "2026-10-23", "time": "14:52", "kind": "comment", "text": "nice", "re": "-",
                 "pending": False, "line": "- l2"}
        f = facts()
        qs = data.task_questions(TASK, f, manager_msgs(), [ans, other], (), (J1,), data.parse_local("2026-10-23 14:50:00"),
                                 W, now=NOW)
        evs = timeline(qs, f=f, answers_=[ans, other])
        family = [e for e in evs if e["kind"] in ("question", "answered", "answer", "reply", "denied")]
        self.assertEqual(len(family), 7)  # denied, reply, q1, its answer, q2, the owner's answer, comment
        for e in family:
            self.assertTrue(e["at"], e)
            self.assertRegex(e["label"], r"\b(from ow-cred-lock-fix|by (the manager|the owner)|by the classifier|denied by the classifier)\b")
            self.assertTrue(e.get("by"), e["label"])
        self.assertIn("answer to question 2 · by the owner, waiting for the manager", [e["label"] for e in family])
        self.assertIn("comment · by the owner", [e["label"] for e in family])

    def test_the_panel_rows(self):
        html = views.timeline_panel({"timeline": timeline(), "info": {}}, now=NOW)
        self.assertIn('<span class="ev-label">denied by the classifier:</span><span class="ev-detail">mutation check', html)
        self.assertIn('question 1 from ow-cred-lock-fix <span class="ev-answered">· answered by the manager 14:44</span>', html)
        self.assertIn('question 2 from ow-cred-lock-fix (journal) <span class="ev-open">· open</span>', html)
        self.assertIn("reply to the denial of 14:43 · by the manager", html)
        self.assertNotIn("message from the manager", html)


class ProgressTest(unittest.TestCase):
    JOURNAL = "# j\nupdated: 2026-10-23 14:50 by w\n## Plan\n- [x] a\n## Open questions for the owner\n- {}\n- {}\n".format(J1, J2)

    def panel(self, qs):
        for q in qs:
            q["ref"] = "worker " + q["worker"]
        ctx = {"progress": data.journal_progress(self.JOURNAL), "journal": {"name": "w.md"}, "task": TASK, "questions": qs}
        return views.questions_panel(ctx)

    def test_count_numbers_and_one_answer_button_per_open_question(self):
        html = self.panel(questions())
        box = html.split('class="prog-questions"')[1]
        self.assertIn('<p class="prog-k">2 open questions for you</p>', box)
        items = re.findall(r'<li class="q-item">.*?</li>', box, re.S)
        self.assertEqual([re.search(r'class="q-n num"[^>]*>(\d+)<', i).group(1) for i in items], ["2", "3"])
        self.assertEqual([i.count("answer-btn") for i in items], [1, 1])
        # the inline code sits inside the one text element, so it cannot become a layout item of its own
        self.assertRegex(items[0], r'<div class="q-text">Upstream /bug[^<]*<code>claude agents</code>[^<]*</div>')
        self.assertIn("asked by ow-cred-lock-fix", items[0])

    def test_answered_ones_leave_the_box_and_the_timeline_says_who_answered(self):
        # the Progress box is gone: the box holds only what waits for the owner, the timeline
        # row of question 1 names who answered it and when, and opens to the answer
        qs = questions()
        html = self.panel(qs)
        self.assertNotIn('aria-label="question 1"', html)
        self.assertNotIn("prog-answered", html)
        tl = views.timeline_panel({"timeline": timeline(qs), "info": {}}, now=NOW)
        self.assertIn('question 1 from ow-cred-lock-fix <span class="ev-answered">· answered by the manager 14:44</span>', tl)
        self.assertIn("answered by the manager 14:44: I will do a real spawn", tl)
        self.assertEqual(self.panel([q for q in qs if q["answer"]]), "")  # nothing open: no box at all

    def test_one_open_question_is_singular(self):
        html = self.panel(questions(journal=(J1,)))
        self.assertIn("1 open question for you", html)


LEDGER = """# Ledger
## Manager
- session: overwatch, id e420e1b0
## Roster

| project | goal | priority | source | status | grants | model | journal |
| --- | --- | --- | --- | --- | --- | --- | --- |
| side task | g | 1 | inbox | active | none | opus | journals/side-run.md |

## Live sessions

| title | name | id | project | model | mode | started | last journal | last check | goal |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |

## Notify log
"""
PROJECTS = """# Projects

## Active

- side task | the side goal | inbox 09:00 | #repo x (worker side-run, added from the UI 09:00)

## Parked by the owner

## Done (move rows here, newest first)
"""


class NeedsYouTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        for name, text in (("projects.md", PROJECTS), ("ledger.md", LEDGER)):
            with open(os.path.join(self.dir, name), "w") as f:
                f.write(text)
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        today = datetime.date.today().isoformat()
        live = [{"name": "side-run", "id": "abcd1234", "sessionId": "abcd1234-0000", "kind": "background",
                 "status": "busy", "startedAt": 1, "cwd": "/x"},
                {"name": "overwatch", "id": "e420e1b0", "sessionId": "e420e1b0-0000", "kind": "interactive",
                 "status": "idle", "startedAt": 1}]
        out = [{"ts": today + " 09:30:10", "to": "overwatch", "text": "QUESTION side task: keep the footer link?"},
               {"ts": today + " 09:40:10", "to": "overwatch", "text": "QUESTION side task: rename `ow_bridge.py`?"},
               {"ts": today + " 09:50:10", "to": "overwatch", "text": "QUESTION side task: and the README count?"}]
        manager_out = [{"ts": today + " 09:31:00", "to": "side-run", "text": "DECISION side task: yes, keep it"}]

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": live}
            if path.startswith("/facts"):
                return {"facts": {"side-run": {"first": today + " 09:00:00", "msgs_in": [], "journal_writes": [],
                                               "msgs_out": out}, "e420e1b0": {"msgs_out": manager_out}}}
            if path.startswith("/stream"):
                return {"events": [], "last_activity": ""}
            return {"prs": {}, "repos": [], "text": ""}
        self.server.bridge = fake

    def tearDown(self):
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def test_two_open_questions_numbered_like_the_task_page_and_nothing_answered(self):
        # worker questions are the manager's to answer first: on the task page only
        html = self.server.dashboard_page({})
        self.assertNotIn('<li class="need', html.split('data-live="needyou"')[1].split('data-live="running"')[0])
        page = self.server.task_page({}, "side-task")
        needs = page.split('data-live="callout"')[1].split("</section>")[0]
        self.assertNotIn("keep the footer link", needs)  # question 1, answered by the manager
        heads = re.findall(r'<p class="need-head">(.*?)</p>', needs, re.S)
        self.assertEqual(len(heads), 2)
        self.assertIn('<span class="need-kind k-question">question 2</span>', heads[0])
        self.assertIn('<span class="need-kind k-question">question 3</span>', heads[1])
        self.assertIn('<span class="need-by">from side-run <span class="num">09:40</span></span>', heads[0])
        self.assertIn("question 2 from side-run", page)
        self.assertIn("question 3 from side-run", page)


if __name__ == "__main__":
    unittest.main()
