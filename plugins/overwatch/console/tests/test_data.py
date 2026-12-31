"""Tests for app/data.py (ledger parsing, worker join, timeline) and escaping in app/views.py.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import data  # noqa: E402
import views  # noqa: E402

LEDGER = """# Overwatch ledger

## Manager

- session: boss-session, id e40e4a95, interactive

## Roster

| project | goal | priority | source | status | grants | model | journal |
| --- | --- | --- | --- | --- | --- | --- | --- |
| seed | seed once | 1 | x | active | merge-dev | opus 5.6 | journals/seed.md |
| gates | proxy gates | 2 | x | blocked-on-owner | none | opus 5.6 | none |

## Live sessions

| title | name | id | project | model | mode | started | last journal | last check | goal |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| shop-jobs - catalog seed | job-seed | dddd4444 | seed | opus 5.6 | auto | 19:38 | on disk | 20:25 PR #2004 open; PR-READY sent | PR to dev |
| shop-api - proxy gates | api-gates | e421c3ef | gates | opus 5.6 | auto | 20:14 | none | 20:20 waiting on the role model | gates |
| short row | short |

## Decision queue

- 20:10 | settings pane | gate it on warehouses:manage?

## Notify log
- 2026-10-22 20:27 second note
- 2026-10-22 19:26 first note
- 2026-10-21 16:01 older note

## Since-last-visit digest

- 2026-10-22 19:26: nothing staffed in between
"""

DECISIONS = """# Decisions

## Standing rules (2026-10-21)

- 2026-10-21 | ALL | rule one

## Answers
- 2026-10-22 | overwatch ui | not a git repository (owner 19:51).
- 2026-10-22 | templates | approved
"""


def session(name, kind="background", status="busy", started=1000, sid=None, cwd=""):
    sid = sid or (name * 8)[:8] + "-0000-0000-0000-000000000000"
    return {"name": name, "kind": kind, "status": status, "startedAt": started, "sessionId": sid, "id": sid[:8], "cwd": cwd}


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.s = data.sections(LEDGER)

    def test_table_pads_short_rows_and_skips_separator(self):
        rows = data.table(self.s["Live sessions"])
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["last check"], "20:25 PR #2004 open; PR-READY sent")
        self.assertEqual(rows[2]["name"], "short")
        self.assertEqual(rows[2]["goal"], "")

    def test_manager_and_queue(self):
        self.assertEqual(data.manager_name(self.s), "boss-session")
        q = data.decision_queue(self.s["Decision queue"])
        self.assertEqual(q, [{"time": "20:10", "project": "settings pane", "text": "gate it on warehouses:manage?",
                              "options": [], "details": "", "key": "20:10 #9ea236", "task": "",
                              "recommend": "", "done": False, "proposal": False, "item": "",
                              "say": "gate it on warehouses:manage?", "command": "", "fields": [], "name": "",
                              "alone": True}])

    def test_capacity_in_words(self):
        c = data.capacity("host=x cores=14 mem=36G\nload1=5 load5=5.80 load15=6\nsessions=9 workers=8 max_workers=8\n"
                          "verdict=PAUSE (workers 8 >= 8)\n")
        self.assertFalse(c["ok"])
        self.assertEqual((c["workers"], c["max"], c["load"], c["cores"]), ("8", "8", "5.80", "14"))
        self.assertEqual(c["reason"], "every slot is in use")
        self.assertTrue(data.capacity("verdict=SPAWN_OK")["ok"])


class WorkersTest(unittest.TestCase):
    def test_join_uses_live_sessions_as_truth(self):
        s = data.sections(LEDGER)
        mgr = session("boss-session", kind="interactive", status="idle", started=1)
        seed = session("job-seed", cwd="/work/shop-jobs/.claude/worktrees/seed")
        gates = session("api-gates", status="busy", started=3000)
        fresh = session("brand-new", started=4000, cwd="/work/shop-ui")
        relay = session("ow-ui-relay", started=5000)
        stopped = {"name": "old", "kind": "background", "state": "stopped", "sessionId": "e47809b0-x", "id": "e47809b0",
                   "startedAt": 10}
        manager, workers, finished = data.workers([mgr, seed, gates, fresh, relay], [stopped, mgr, seed], s)
        self.assertEqual(manager["name"], "boss-session")
        self.assertEqual([w["name"] for w in workers], ["job-seed", "api-gates", "brand-new"])
        w = workers[0]
        self.assertEqual((w["title"], w["repo"], w["check_time"]), ("Catalog seed", "shop-jobs", "20:25"))
        self.assertEqual(w["prs"], [{"n": "2004", "url": "https://github.com/example/shop-jobs/pull/2004"}])
        self.assertEqual(workers[1]["status"], "blocked")  # roster says blocked-on-owner
        self.assertEqual((workers[2]["title"], workers[2]["repo"], workers[2]["known"]), ("Brand-new", "shop-ui", False))
        self.assertEqual([f["name"] for f in finished], ["old"])


class ProjectsTest(unittest.TestCase):
    def test_parse_row(self):
        p = data.parse_row("- 2026-10-22 20:08 overwatch ui | a goal | owner 19:40 | #repo overwatch-ui #grant merge-dev "
                           "#blocked waits on PR #shared-ok (row added by the manager) (flag: exhausted) (done: shipped)")
        self.assertEqual((p["project"], p["date"], p["goal"]), ("overwatch ui", "2026-10-22 20:08", "a goal"))
        self.assertEqual([t["key"] for t in p["tags"]], ["repo", "grant", "blocked", "shared-ok"])
        self.assertEqual(p["blocked"], "waits on PR")
        self.assertEqual((p["flags"], p["done"], p["notes"]), (["exhausted"], ["shipped"], ["row added by the manager"]))


class HistoryTest(unittest.TestCase):
    def test_standing_rules_stay_out_of_answers(self):
        self.assertEqual([e["text"] for e in data.decision_entries(DECISIONS, "Answers")][0][:10], "not a git ")
        self.assertEqual(len(data.decision_entries(DECISIONS, "Standing rules (2026-10-21)")), 1)

    def test_answer_round_trip(self):
        item = {"time": "20:10", "project": "settings pane", "text": "?"}
        text = data.stamp_decision("  yes,  gate it ", "20:47", "20:10")
        self.assertEqual(text, "yes, gate it (owner 20:47, answer to the 20:10 queue item)")
        entry = {"date": "2026-10-22", "time": "20:47", "kind": "decision", "project": "settings pane", "text": text}
        self.assertTrue(data.answered(item, [entry]))
        self.assertFalse(data.answered(dict(item, time="20:11"), [entry]))
        self.assertEqual(data.decision_entries("- 2026-10-22 | settings pane | " + text)[0]["time"], "20:47")

    def test_day_labels(self):
        today = datetime.date(2026, 10, 22)
        self.assertEqual(data.day_label("2026-10-22", today), "Today")
        self.assertEqual(data.day_label("2026-10-21", today), "Yesterday")
        self.assertEqual(data.day_label("2026-10-19", today), "19 Oct 2026")
        self.assertEqual(data.day_label("2025-12-31", today), "31 Dec 2025")


class EventsTest(unittest.TestCase):
    def test_events_newest_first_and_tool_summary(self):
        text = ("transcript=/x.jsonl\nlast_activity=2026-10-22 20:44:01\n"
                'TOOL_USE  Bash {"command": "date", "description": "Current time"}\n'
                "RESULT    20:44\n"
                'TOOL_USE  Read {"file_path": "/a/b.py"}\n'
                'TOOL_USE  Bash {"command": "sed -i \'\' \'s/a/b/\' very long and clipped\n'
                "ASSISTANT Both tasks are moving.\n")
        last, evs = data.events(text)
        self.assertEqual(last, "2026-10-22 20:44:01")
        self.assertEqual([e["kind"] for e in evs], ["said", "tool", "tool", "result", "tool"])
        self.assertEqual(evs[-1]["text"], "Current time")
        self.assertEqual(evs[2]["text"], "/a/b.py")
        self.assertTrue(evs[1]["text"].endswith("..."))

    def test_age_and_sentence(self):
        now = 10 * 60 * 60000
        self.assertEqual(data.age(now - 30000, now), "just now")
        self.assertEqual(data.age(now - 55 * 60000, now), "55 min")
        self.assertEqual(data.age(now - 125 * 60000, now), "2 h 5 min")
        self.assertEqual(data.sentence("no live background session with id x"), "No live background session with id x.")


class ViewsEscapeTest(unittest.TestCase):
    def test_state_text_is_escaped(self):
        bad = "<script>alert(1)</script>"
        html = views.need_item({"kind": "question", "task": bad, "time": "20:10", "text": bad, "ref": "queue 20:10",
                                "answer": None, "open": True})
        self.assertNotIn("<script>", html)
        p = data.parse_row("- {} | {} | src | #repo x".format(bad, bad))
        ctx = {"tasks": {p["project"]: {"p": p, "section": "active", "row": ""}},
               "task_info": {p["project"]: {"state": "queued", "workers": [], "needs": [], "prs": []}}}
        row = views.task_line(ctx, p["project"])
        self.assertNotIn("<script>", row)


if __name__ == "__main__":
    unittest.main()
