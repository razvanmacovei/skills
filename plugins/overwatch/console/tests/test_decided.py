"""Who answered a worker's question: the three answer sources and their order, the
timeline and Progress showing a question as answered, the Answer action on the task page, Needs you holding only
unanswered questions, and every line the UI appends pushed to the manager at once (14:20).
Fixtures are the real overwatch-ui-settings-2 run (worker e41393e4, manager e4c31a8c): its QUESTION at 14:11:55,
the manager's "DECISION overwatch-ui-settings-2: yes, ..." at 14:12:05 and the unstamped decisions.md line.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import time
import importlib
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, HERE)
import data  # noqa: E402
import views  # noqa: E402

NOW = datetime.datetime(2026, 10, 23, 15, 0)
TASK = "overwatch ui settings 2"
WORKER = "overwatch-ui-settings-2"
QUESTION = ("QUESTION overwatch-ui-settings-2: Dashboard is 760 px (.dash) and Tasks 880 px (.page); Settings now "
            "matches Tasks. Make the Dashboard 880 too? (recommendation: yes, one line in style.css)")
WORKER_FACTS = {"first": "2026-10-23 14:02:30", "msgs_in": [], "journal_writes": [], "msgs_out": [
    {"ts": "2026-10-23 14:04:06", "to": "uds:/tmp/cc-socks/71889.sock", "text": "STARTED overwatch-ui-settings-2 (no git)"},
    {"ts": "2026-10-23 14:11:55", "to": "uds:/tmp/cc-socks/71889.sock", "text": QUESTION},
    {"ts": "2026-10-23 14:11:57", "to": "uds:/tmp/cc-socks/71889.sock", "text": "DONE overwatch-ui-settings-2: rows gone"}]}
MANAGER_FACTS = {"msgs_out": [
    {"ts": "2026-10-23 14:05:00", "to": "other-worker", "text": "DECISION other task: no"},
    {"ts": "2026-10-23 14:12:05", "to": WORKER, "text": "DECISION overwatch-ui-settings-2: yes, make the Dashboard 880 px "
                                                         "as well, in THIS session"}]}
# an unstamped line ("manager call" is not "manager HH:MM"), so it carries no time and no author
UNSTAMPED = {"date": "2026-10-23", "project": TASK, "text": "Dashboard widened to 880 px like Tasks and Settings so all views "
             "share one width (manager call inside the owner's 13:59 ask, one CSS line, reversible)."}
JOURNAL_Q = ("Dashboard (760) and Tasks (880) are not the same width today; Settings takes the Tasks container (.page). "
             "Make the Dashboard 880 too? (recommendation: yes, one line in style.css, but outside this narrow brief)")


def q_at(ts="2026-10-23 14:11:55", worker=WORKER):
    return {"worker": worker, "at": data.parse_local(ts)}


def answer(time, ref="worker " + WORKER, kind="answer", task=TASK, text="yes", pending=True):
    line = "- 2026-10-23 {} | {} | {} | {} | re: {} | status: pending".format(time, kind, task, text, ref)
    return {"date": "2026-10-23", "time": time, "kind": kind, "task": task, "text": text, "re": ref, "pending": pending,
            "line": line}


class SourcesTest(unittest.TestCase):
    def resolve(self, msgs=(), answers_=(), decisions=(), q=None):
        return data.question_answer(q or q_at(), TASK, [WORKER], msgs, answers_, decisions, NOW)

    def test_a_the_managers_decision_message(self):
        a = self.resolve(data.manager_decisions(MANAGER_FACTS))
        self.assertEqual((a["by"], a["source"], a["at"].strftime("%H:%M:%S")), ("manager", "message", "14:12:05"))
        self.assertTrue(a["text"].startswith("yes, make the Dashboard"))  # the "DECISION <name>:" prefix is gone
        self.assertEqual(data.answer_words(a), "answered by the manager 14:12")

    def test_a_matches_task_name_worker_name_or_the_address(self):
        for name, to in (("overwatch ui settings 2", "x"), (WORKER, "x"), ("something else", WORKER)):
            msgs = [{"name": name, "to": to, "at": data.parse_local("2026-10-23 14:12:05"), "text": "ok"}]
            self.assertIsNotNone(self.resolve(msgs), name)
        other = [{"name": "other task", "to": "other-worker", "at": data.parse_local("2026-10-23 14:12:05"), "text": "no"}]
        self.assertIsNone(self.resolve(other))

    def test_b_owners_answers_line(self):
        a = self.resolve(answers_=[answer("14:13")])
        self.assertEqual((a["by"], a["source"]), ("owner", "answers"))
        self.assertEqual(data.answer_words(a), "answer sent 14:13, waiting for the manager")
        a = self.resolve(answers_=[answer("14:13", ref="-", pending=False)])  # Write to the manager counts as well
        self.assertEqual(data.answer_words(a), "answered by the owner 14:13")

    def test_b_ignores_other_refs_kinds_tasks_and_earlier_lines(self):
        for a in (answer("14:13", ref="queue 14:00"), answer("14:13", kind="approval"), answer("14:13", task="other"),
                  answer("14:10"), answer("14:13", ref="worker someone-else")):
            self.assertIsNone(self.resolve(answers_=[a]), a["line"])
        self.assertIsNotNone(self.resolve(answers_=[answer("14:11")]))  # same minute as the question counts

    def test_c_stamped_decisions_line(self):
        for stamp, who in (("(manager 14:20, one CSS line)", "manager"), ("(owner 14:21)", "owner")):
            d = {"date": "2026-10-23", "project": TASK, "text": "Dashboard 880 px " + stamp}
            a = self.resolve(decisions=[d])
            self.assertEqual((a["by"], a["source"]), (who, "decision"))
        early = {"date": "2026-10-23", "project": TASK, "text": "old call (manager 14:00, why)"}
        self.assertIsNone(self.resolve(decisions=[early]))

    def test_c_unstamped_line_closes_only_from_the_next_day(self):
        self.assertIsNone(data.DECISION_TIME.search(UNSTAMPED["text"]))  # "13:59" is not next to "manager"
        self.assertIsNone(self.resolve(decisions=[UNSTAMPED]))  # same day: no time, so the question stays open
        a = self.resolve(decisions=[dict(UNSTAMPED, date="2026-10-24")])
        self.assertEqual((a["by"], data.answer_words(a)), ("", "decision recorded 24 Oct"))

    def test_precedence_message_then_answers_then_decisions(self):
        msgs = [{"name": WORKER, "to": WORKER, "at": data.parse_local("2026-10-23 14:30:00"), "text": "manager says"}]
        ans = [answer("14:20", text="owner says")]
        dec = [{"date": "2026-10-23", "project": TASK, "text": "decided (owner 14:15)"}]
        self.assertEqual(self.resolve(msgs, ans, dec)["text"], "manager says")  # (a) wins although it is the latest
        self.assertEqual(self.resolve((), ans, dec)["text"], "owner says")  # (b) before (c)
        self.assertEqual(self.resolve((), (), dec)["source"], "decision")

    def test_decision_entries_carry_the_author(self):
        text = "## Answers\n- 2026-10-23 | t | yes (manager 14:12, reversible).\n- 2026-10-23 | t | no (owner 9:05)\n"
        got = [(d["time"], d["by"]) for d in data.decision_entries(text, "Answers")]
        self.assertEqual(got, [("14:12", "manager"), ("09:05", "owner")])


class TimelineAnsweredTest(unittest.TestCase):
    def timeline(self, manager_msgs, decisions=(UNSTAMPED,), answers_=()):
        return data.task_timeline(TASK, [TASK, WORKER], [], {WORKER: WORKER_FACTS}, "", answers_, list(decisions),
                                  now=NOW, manager_msgs=manager_msgs)

    def test_the_real_run_shows_who_answered(self):
        evs = self.timeline(data.manager_decisions(MANAGER_FACTS))
        got = [(e["at"].strftime("%H:%M"), e["kind"], e["label"]) for e in evs]
        self.assertIn(("14:11", "question", "question 1 from overwatch-ui-settings-2"), got)
        self.assertIn(("14:12", "answered", "answer to question 1 · by the manager"), got)
        self.assertNotIn("decision recorded", [g[2] for g in got])  # the unstamped line folds into the answer
        q = next(e for e in evs if e["kind"] == "question")
        self.assertEqual(q["answered"], "answered by the manager 14:12")
        told = next(e for e in evs if e["kind"] == "answered")
        self.assertIn("Dashboard widened", told["note"])
        html = views.timeline_panel({"timeline": evs, "info": {}}, now=NOW)
        self.assertIn('class="ev k-question is-answered"', html)
        self.assertIn("· answered by the manager 14:12", html)

    def test_without_an_answer_the_question_stays_open_and_the_line_is_recorded(self):
        evs = self.timeline([])
        q = next(e for e in evs if e["kind"] == "question")
        self.assertEqual(q["label"], "question 1 from overwatch-ui-settings-2")
        self.assertFalse(q.get("answered"))
        self.assertIn("decision recorded", [e["label"] for e in evs])
        html = views.timeline_panel({"timeline": evs, "info": {}}, now=NOW)
        self.assertIn('class="ev k-question"', html)
        self.assertNotIn("is-answered", html)

    def test_a_stamped_line_names_its_author(self):
        d = {"date": "2026-10-23", "project": TASK, "text": "Dashboard 880 (manager 14:13, one CSS line)"}
        evs = self.timeline([], decisions=[d])
        self.assertIn(("14:13", "answer to question 1 · decided by the manager"), [(e["at"].strftime("%H:%M"), e["label"]) for e in evs])
        self.assertEqual(next(e for e in evs if e["kind"] == "question")["answered"], "answered by the manager 14:13")

    def test_owners_answer_line_is_labelled_as_the_answer(self):
        evs = self.timeline([], decisions=[], answers_=[answer("14:14")])
        self.assertIn("answer to question 1 · by the owner, waiting for the manager", [e["label"] for e in evs])


class ProgressSplitTest(unittest.TestCase):
    def test_the_journal_question_matches_the_message_worded_differently(self):
        self.assertTrue(data.same_question(JOURNAL_Q, QUESTION))
        self.assertFalse(data.same_question(JOURNAL_Q, "QUESTION x: rename the bridge log file? (recommendation: no)"))

    def test_open_and_answered_split(self):
        told = {"by": "manager", "source": "message", "at": data.parse_local("2026-10-23 14:12:05"), "text": "yes, 880"}
        asked = [{"text": QUESTION, "answer": told}]
        other = "Keep the old favicon? (recommendation: yes)"
        got = data.split_questions([JOURNAL_Q, other], asked)
        self.assertEqual([bool(q["answer"]) for q in got], [True, False])
        # an unmatched question takes an answer for the task given at or after the journal's last write
        got = data.split_questions([other], [], data.parse_local("2026-10-23 14:20:00"), lambda at: told if at else None)
        self.assertTrue(got[0]["answer"])

    def test_panel_shows_only_open_ones_in_the_box_and_answered_ones_muted(self):
        told = {"by": "manager", "source": "message", "at": data.parse_local("2026-10-23 14:12:05"), "text": "yes, 880"}
        journal = "# j\nupdated: 2026-10-23 14:11 by w\n## Plan\n- [ ] a\n## Open questions for the owner\n- {}\n".format(JOURNAL_Q)
        ctx = {"progress": data.journal_progress(journal), "journal": {"name": "w.md"}, "task": TASK,
               "questions": [{"n": 1, "text": JOURNAL_Q, "answer": told, "ref": "worker " + WORKER}]}
        html = views.questions_panel(ctx)
        self.assertEqual(html, "")  # the orange box is gone: nothing waits for the owner (who answered is on the timeline)
        ctx["questions"][0]["answer"] = None
        html = views.questions_panel(ctx)
        self.assertIn("prog-questions", html)
        self.assertIn('data-ref="worker overwatch-ui-settings-2"', html)  # Answer opens the dialog for this worker
        self.assertNotIn("prog-answered", html)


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
- 2026-10-23 09:01 worker side-run (abcd1234) launched for side task
"""
PROJECTS = """# Projects

## Active

- side task | the side goal | inbox 09:00 | #repo x (worker side-run, added from the UI 09:00)

## Parked by the owner

## Done (move rows here, newest first)
"""


def join_relays():
    for t in threading.enumerate():
        if t.name == "relay-to-manager":
            t.join(5)


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        for name, text in (("projects.md", PROJECTS), ("ledger.md", LEDGER)):
            with open(os.path.join(self.dir, name), "w") as f:
                f.write(text)
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        self.today = datetime.date.today().isoformat()
        self.worker = {"name": "side-run", "id": "abcd1234", "sessionId": "abcd1234-0000", "kind": "background",
                       "status": "busy", "startedAt": 1, "cwd": "/x"}
        self.manager = {"name": "overwatch", "id": "e420e1b0", "sessionId": "e420e1b0-0000", "kind": "interactive",
                        "status": "idle", "startedAt": 1}
        self.live = [self.worker, self.manager]
        self.manager_out = []
        self.sent, self.send_fails = [], 0
        # the worker started an hour ago and asked 30 minutes ago: an answer saved now comes after the question
        base = datetime.datetime.now() - datetime.timedelta(hours=1)
        self.at = lambda minutes, seconds=0: (base + datetime.timedelta(minutes=minutes, seconds=seconds)).strftime(
            "%Y-%m-%d %H:%M:%S")
        self.ask = self.at(30, 10)

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": self.live}
            if path == "/capacity":
                return {"text": ""}
            if path == "/repos":
                return {"repos": []}
            if path.startswith("/prs"):
                return {"prs": {}}
            if path.startswith("/stream"):
                return {"events": [], "last_activity": ""}
            if path == "/send":
                if self.send_fails:
                    self.send_fails -= 1
                    raise self.server.BridgeDown("bridge down")
                self.sent.append(body)
                return {"ok": True, "to": body["to"]}
            if path.startswith("/facts"):
                return {"facts": {
                    "side-run": {"first": self.at(0), "msgs_in": [], "journal_writes": [], "msgs_out": [
                        {"ts": self.ask, "to": "overwatch", "text": "QUESTION side task: keep the footer link? (recommendation: yes)"}]},
                    "e420e1b0": {"msgs_out": self.manager_out}}}
            return {}
        self.server.bridge = fake

    def tearDown(self):
        join_relays()
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def write(self, name, text):
        with open(os.path.join(self.dir, name), "w") as f:
            f.write(text)

    def read(self, name):
        with open(os.path.join(self.dir, name)) as f:
            return f.read()

    def needs_section(self, html):
        return html.split('data-live="needyou"')[1].split('data-live="running"')[0]

    def callout(self):
        return self.server.task_page({}, "side-task").split('data-live="callout"')[1].split("</section>")[0]

    def test_an_unanswered_worker_question_sits_on_its_task_page_not_the_dashboard(self):
        # the manager answers a worker first: the Dashboard lists only what it puts to the owner (2026-10-26 10:52)
        self.assertNotIn("keep the footer link?", self.needs_section(self.server.dashboard_page({})))
        callout = self.callout()
        self.assertIn("keep the footer link?", callout)
        self.assertIn('<span class="need-by">from side-run', callout)
        self.assertIn('data-compose-open data-ref="worker side-run"', callout)

    def test_a_question_the_manager_answered_is_not_in_needs_you(self):
        self.manager_out = [{"ts": self.at(31), "to": "side-run", "text": "DECISION side task: yes, keep it"}]
        self.assertNotIn("keep the footer link?", self.callout())
        ctx = self.server.gather()
        q = next(n for n in ctx["needs"] if n.get("worker") == "side-run")
        self.assertFalse(q["open"])
        self.assertEqual(q["answered_by"]["by"], "manager")

    def test_an_earlier_decision_does_not_answer_a_later_question(self):
        self.manager_out = [{"ts": self.at(20), "to": "side-run", "text": "DECISION side task: earlier"}]
        self.assertIn("keep the footer link?", self.callout())

    def test_answer_in_place_writes_the_answers_line_and_shows_it_sent(self):
        html = self.server.task_page({}, "side-task")
        callout = html.split('data-live="callout"')[1].split("</section>")[0]
        self.assertIn('data-compose-open data-ref="worker side-run" data-re="re: keep the footer link? (recommendation: yes):"', callout)
        self.assertIn("compose=1&amp;ref=worker+side-run", callout)  # the same dialog without JavaScript
        opened = self.server.task_page({"compose": ["1"], "ref": ["worker side-run"], "re": ["re: keep the footer link?:"]}, "side-task")
        dialog = re.search(r'<dialog class="compose.*?</dialog>', opened, re.S).group(0)
        self.assertIn('<input type="hidden" name="ref" value="worker side-run">', dialog)
        self.assertIn(">re: keep the footer link?: </textarea>", dialog)
        bad = self.server.task_page({"compose": ["1"], "ref": ["queue | 09:00"]}, "side-task")
        self.assertIn('<input type="hidden" name="ref" value="-">', re.search(r'<dialog.*?</dialog>', bad, re.S).group(0))
        self.server.act_answer_save({"kind": ["answer"], "task": ["side task"], "ref": ["worker side-run"],
                                     "text": ["re: keep the footer link?: yes"], "back": ["/task/side-task"]})
        lines = [l for l in self.read("answers.md").split("\n") if l.startswith("- 20")]
        self.assertEqual(len(lines), 1)
        self.assertRegex(lines[0], r"^- \d{4}-\d{2}-\d{2} \d{2}:\d{2} \| answer \| side task \| re: keep the footer link\?: yes "
                                   r"\| re: worker side-run \| status: pending$")
        html = self.server.task_page({}, "side-task")
        callout = html.split('data-live="callout"')[1].split("</section>")[0]
        self.assertIn("answer sent", callout)
        self.assertIn("waiting for the manager", callout)
        self.assertNotIn("keep the footer link?", self.needs_section(self.server.dashboard_page({})))  # answered by the owner

    def test_the_waiting_kind_closes_once_answered(self):
        self.worker["status"] = "waiting"
        self.write("ledger.md", LEDGER.replace("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n",
                                               "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
                                               "| t | side-run | abcd1234 | side task | opus | auto | 09:00 | - | 09:40 waiting, needs a call | g |\n"))
        ctx = self.server.gather()
        waiting = [n for n in ctx["needs"] if n["kind"] == "waiting"]
        self.assertTrue(waiting)
        self.assertTrue(waiting[0]["open"])
        self.manager_out = [{"ts": self.today + " 09:45:00", "to": "side-run", "text": "DECISION side-run: go ahead"}]
        ctx = self.server.gather()
        self.assertFalse(next(n for n in ctx["needs"] if n["kind"] == "waiting")["open"])

    # ---- item 6: every appended line reaches the manager at once

    def test_three_write_paths_push_to_the_manager(self):
        self.server.act_inbox_save({"text": ["widen the console"], "back": ["/"]})
        join_relays()
        self.server.act_answer_save({"kind": ["answer"], "task": ["side task"], "ref": ["-"], "text": ["use blue"],
                                     "back": ["/"]})
        join_relays()
        self.assertEqual([b["to"] for b in self.sent], ["role:manager"] * 2)  # the bridge resolves the socket, never a bare name
        texts = [b["text"] for b in self.sent]
        self.assertRegex(texts[0], r"^EVENT inbox \d{2}:\d{2}: widen the console \(appended to inbox\.md\)$")
        self.assertRegex(texts[1], r"^EVENT answer \d{2}:\d{2}: side task: use blue$")
        line = next(l for l in self.read("inbox.md").split("\n") if "widen the console" in l)
        self.assertEqual(self.server.relay_state(line)["state"], "sent")
        html = self.server.dashboard_page({})
        self.assertRegex(html, r'<span class="idea-state">sent to the manager \d{2}:\d{2}</span>')

    def test_a_failing_send_keeps_the_line_and_the_page(self):
        self.send_fails = 5
        loc = self.server.act_inbox_save({"text": ["keep me"], "back": ["/"]})
        self.assertIn("ok=", loc)
        join_relays()
        self.assertIn("keep me", self.read("inbox.md"))
        self.assertEqual(self.send_fails, 3)  # one try and one retry, no more
        line = next(l for l in self.read("inbox.md").split("\n") if "keep me" in l)
        self.assertEqual(self.server.relay_state(line)["state"], "later")
        self.assertIn("the manager will see it at its next pass", self.server.dashboard_page({}))

    def test_no_send_when_no_manager_is_live(self):
        self.live = [self.worker, dict(self.manager, sessionId="99999999-0000", id="99999999", name="someone")]
        self.server._bridge_cache.clear()
        self.server.act_inbox_save({"text": ["nobody home"], "back": ["/"]})
        join_relays()
        self.assertEqual(self.sent, [])
        line = next(l for l in self.read("inbox.md").split("\n") if "nobody home" in l)
        self.assertEqual(self.server.relay_state(line)["state"], "down")
        self.assertIn("the manager is not running; the line is saved and taken at its next pass",
                      self.server.dashboard_page({}))

    def test_the_bridge_refusing_a_dead_manager_is_final_and_says_not_running(self):
        refused = []
        real = self.server.bridge

        def fake(path, body=None, timeout=60):
            if path != "/send":
                return real(path, body, timeout)
            refused.append(body)
            raise self.server.UserError("the manager is not running; the line is saved and taken at its next pass",
                                        "not_live")
        self.server.bridge = fake
        self.server.act_inbox_save({"text": ["dead manager"], "back": ["/"]})
        join_relays()
        self.assertEqual(len(refused), 1)  # a not_live refusal is never retried
        line = next(l for l in self.read("inbox.md").split("\n") if "dead manager" in l)
        self.assertEqual(self.server.relay_state(line)["state"], "down")
        self.assertIn("dead manager", self.read("inbox.md"))  # the line stays: the manager takes it at its next pass

    # ---- a withdraw or an edit reaches the manager the same way

    def line_of(self, name, needle):
        return next(l for l in self.read(name).split("\n") if needle in l)

    def test_withdrawing_an_idea_tells_the_manager_and_the_page_says_so(self):
        self.server.act_inbox_save({"text": ["build the   thing"], "back": ["/"]})
        join_relays()
        loc = self.server.act_inbox_withdraw({"old": [self.line_of("inbox.md", "build the thing")], "back": ["/"]})
        join_relays()
        self.assertIn("ok=Withdrawn", loc)
        self.assertNotIn("build the thing", self.read("inbox.md"))
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(self.sent[1]["to"], "role:manager")
        self.assertRegex(self.sent[1]["text"], r"^WITHDRAWN \d{2}:\d{2}: build the thing$")
        # gone from the page at once: no struck note waits for the manager's next pass
        self.assertNotIn("build the thing", self.server.dashboard_page({}))
        self.assertFalse(hasattr(self.server, "WITHDRAWN"))

    def test_a_withdraw_the_manager_beat_sends_nothing(self):
        self.server.act_inbox_save({"text": ["taken already"], "back": ["/"]})
        join_relays()
        line = self.line_of("inbox.md", "taken already")
        self.write("inbox.md", self.read("inbox.md").replace(line, line + " | status: taken 09:10, task: side task"))
        with self.assertRaises(self.server.sf.StateError):
            self.server.act_inbox_withdraw({"old": [line], "back": ["/"]})
        join_relays()
        self.assertEqual(len(self.sent), 1)

    def test_editing_an_idea_tells_the_manager_with_the_old_start(self):
        self.server.act_inbox_save({"text": ["x" * 70 + " old tail"], "back": ["/"]})
        join_relays()
        old = self.line_of("inbox.md", "old tail")
        self.server.act_inbox_save({"old": [old], "text": ["the new idea"], "back": ["/"]})
        join_relays()
        self.assertEqual(len(self.sent), 2)
        self.assertRegex(self.sent[1]["text"], r"^EDITED \d{2}:\d{2}: the new idea \(" + "x" * 60 + r"\)$")
        new = self.line_of("inbox.md", "the new idea")
        self.assertEqual(self.server.relay_state(new)["state"], "sent")
        self.assertRegex(self.server.dashboard_page({}), r'<span class="idea-state">sent to the manager \d{2}:\d{2}</span>')
        loc = self.server.act_inbox_save({"old": [new], "text": ["the  new idea "], "back": ["/"]})  # same once normalised
        join_relays()
        self.assertEqual(len(self.sent), 2)
        self.assertIn("Nothing+changed", loc)
        self.assertEqual(self.line_of("inbox.md", "the new idea"), new)

    def test_withdrawing_and_editing_an_answer_tell_the_manager(self):
        self.server.act_answer_save({"kind": ["answer"], "task": ["side task"], "ref": ["-"], "text": ["use blue"],
                                     "back": ["/"]})
        join_relays()
        old = self.line_of("answers.md", "use blue")
        self.server.act_answer_save({"kind": ["answer"], "task": ["side task"], "ref": ["-"], "text": ["use blue"],
                                     "old": [old], "back": ["/"]})
        join_relays()
        self.assertEqual(len(self.sent), 1)  # an unchanged save is not news
        self.server.act_answer_save({"kind": ["answer"], "task": ["side task"], "ref": ["-"], "text": ["use green"],
                                     "old": [old], "back": ["/"]})
        join_relays()
        self.assertRegex(self.sent[1]["text"], r"^EDITED \d{2}:\d{2}: side task: use green \(use blue\)$")
        loc = self.server.act_answer_withdraw({"old": [self.line_of("answers.md", "use green")], "back": ["/"]})
        join_relays()
        self.assertIn("ok=Withdrawn", loc)
        self.assertNotIn("use green", self.read("answers.md"))
        self.assertRegex(self.sent[2]["text"], r"^WITHDRAWN \d{2}:\d{2}: side task: use green$")
        self.assertEqual([b["to"] for b in self.sent], ["role:manager"] * 3)  # the bridge resolves the socket, never a bare name

    def test_a_failing_withdraw_send_keeps_the_withdraw_and_the_page(self):
        self.server.act_inbox_save({"text": ["drop me"], "back": ["/"]})
        join_relays()
        self.send_fails = 5
        loc = self.server.act_inbox_withdraw({"old": [self.line_of("inbox.md", "drop me")], "back": ["/"]})
        join_relays()
        self.assertIn("ok=", loc)
        self.assertEqual(self.send_fails, 3)
        self.assertNotIn("drop me", self.read("inbox.md"))
        self.assertNotIn("drop me", self.server.dashboard_page({}))  # the page never waits for the manager

    def test_a_worker_named_on_an_active_row_is_not_taken_by_a_done_prefix_row(self):
        self.worker["name"] = "overwatch-ui-withdraw"
        self.write("projects.md", PROJECTS.replace("## Parked by the owner", "- overwatch ui withdraw push | g | owner 16:55 | "
                                                  "#repo x (worker overwatch-ui-withdraw abcd1234 spawned 16:56)\n\n"
                                                  "## Parked by the owner").replace(
            "## Done (move rows here, newest first)\n", "## Done (move rows here, newest first)\n\n"
                                                        "- overwatch ui | the first UI | 2026-10-22 20:08 | done\n"))
        self.write("ledger.md", LEDGER.replace("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n",
                                               "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
                                               "| t | overwatch-ui-withdraw | abcd1234 | overwatch UI, withdraw and edit "
                                               "pushes to the manager | opus | auto | 16:56 | - | 16:56 reading | g |\n"))
        info = self.server.gather()["task_info"]
        self.assertEqual([w["name"] for w in info["overwatch ui withdraw push"]["workers"]], ["overwatch-ui-withdraw"])
        self.assertEqual(info["overwatch ui withdraw push"]["state"], "running")
        self.assertEqual(info["overwatch ui"]["workers"], [])

    def test_settings_help_line(self):
        self.assertIn("Safety-net pass; events from workers and the UI wake the manager at once.", self.server.settings_page({}))


if __name__ == "__main__":
    unittest.main()
