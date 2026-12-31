"""Tests for the task page under the console: the journal as progress (with and without a Plan section), the timeline
built from transcript facts, the Notify log, answers, decisions, ticket and gh PR times, the header composer that
replaced the four disclosures, the calm "waiting to start" console of a task that has no worker yet, and the bridge
pieces the timeline needs (check summary, message and journal facts, the short transcript miss cache).
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import importlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, os.path.join(HERE, "..", "bridge"))
sys.path.insert(0, HERE)
import data  # noqa: E402
import views  # noqa: E402

NOW = datetime.datetime(2026, 10, 23, 12, 0)

WITH_PLAN = """# x journal
updated: 2026-10-23 11:40 by x
## Plan
- [x] read the code
- [X] write the parser
  with a wrapped second line
- [ ] render it
- not a step
- [ ] rebuild
## State
- branch feat/x, PR #12 open
- CI green
## Done
- 11:40 parser
## Next
- render the panel
- then rebuild
## Open questions for the owner
- Keep the old link? Recommendation: no.
## Pitfalls hit
- trap -> fix
## Self-review
- fine
"""

WITHOUT_PLAN = """# y journal
updated: 2026-10-22 23:10 by y
## State
- worktree gone
## Done
- 23:10 DONE sent
- 22:50 tests green
- 22:30 orientation
## Next
- Nothing pending. The owner reloads the page.
- deploy after the merge
## Open questions for the owner
- none
"""


class ProgressTest(unittest.TestCase):
    def test_plan_section_is_the_checklist(self):
        p = data.journal_progress(WITH_PLAN)
        self.assertFalse(p["derived"])
        self.assertEqual([(s["done"], s["text"]) for s in p["steps"]],
                         [(True, "read the code"), (True, "write the parser"), (False, "render it"), (False, "rebuild")])
        self.assertEqual((p["done"], p["total"]), (2, 4))
        self.assertEqual(p["next"], ["render the panel", "then rebuild"])
        self.assertEqual(p["questions"], ["Keep the old link? Recommendation: no."])
        self.assertEqual(p["state"], ["branch feat/x, PR #12 open", "CI green"])
        self.assertTrue(p["details"])  # Done, Pitfalls, Self-review stay behind the journal link
        self.assertEqual(p["updated"], "2026-10-23 11:40")

    def test_without_plan_done_is_checked_oldest_first_and_next_unchecked(self):
        p = data.journal_progress(WITHOUT_PLAN)
        self.assertTrue(p["derived"])
        self.assertEqual([(s["done"], s["text"]) for s in p["steps"]],
                         [(True, "orientation"), (True, "tests green"), (True, "DONE sent"), (False, "deploy after the merge")])
        self.assertEqual(p["questions"], [])  # "none" is not a question
        self.assertEqual(p["next"], ["deploy after the merge"])  # "Nothing pending" is not a step

    def test_empty_plan_section_falls_back(self):
        p = data.journal_progress("## Plan\n(to come)\n## Done\n- a\n## Next\n- b\n")
        self.assertTrue(p["derived"])
        self.assertEqual([s["text"] for s in p["steps"]], ["a", "b"])

    def test_state_is_capped(self):
        p = data.journal_progress("## State\n" + "".join("- s{}\n".format(i) for i in range(9)))
        self.assertEqual(len(p["state"]), data.STATE_SHOWN)
        self.assertTrue(p["state_more"])

    def test_panel_markup(self):
        # the Progress box is gone: the plan's count, bar and journal link head the timeline,
        # the open questions keep their own box
        pr = data.journal_progress(WITH_PLAN)
        ctx = {"progress": pr, "plan": data.plan_zones(pr), "journal": {"name": "x.md"}, "info": {"prs": []}, "timeline": []}
        html = views.timeline_panel(ctx)
        self.assertIn('<progress class="plan-bar" value="2" max="4"', html)
        self.assertIn('<span class="count num" title="plan steps done">2 of 4</span>', html)
        self.assertIn('href="/journal?f=x.md" data-journal-open>journal</a>', html)  # the one journal link, opens the dialog
        self.assertNotIn("<details", html)  # an open disclosure would freeze the live region
        for gone in ("render the panel", "branch feat/x", "CI green", "trap -&gt; fix", ">Next<", ">State<", "prog-h"):
            self.assertNotIn(gone, html)
        qs = views.questions_panel(ctx)
        self.assertIn('class="prog-questions"', qs)
        self.assertIn("Keep the old link?", qs)
        self.assertEqual(views.questions_panel(dict(ctx, progress=data.journal_progress(WITHOUT_PLAN))), "")  # only when any
        self.assertIn("Nothing yet", views.timeline_panel({"progress": None, "info": {"prs": []}}))


def pr(n, state="merged", created="2026-10-23 10:05", merged="2026-10-23 11:30", closed="", checks=None):
    return {"repo": "shop-ui", "n": n, "url": "https://github.com/example/shop-ui/pull/{}".format(n),
            "state": state, "title": "PR {}".format(n), "created_at": created, "merged_at": merged, "closed_at": closed,
            "checks": checks, "draft": False}


class TimelineTest(unittest.TestCase):
    NOTIFY = """
- 2026-10-23 09:58 worker ui-fix (abcd1234) launched; other-task DONE and removed
- 2026-10-23 10:20 the owner: keep the old colours (relayed to ui-fix)
- 2026-10-23 10:40 ui-fix DENIED reading a credentials file; not retried
- 2026-10-23 11:55 shop-ui PR #77 merged to dev by the manager as e483c539
- 2026-10-23 11:45 ui-fix DONE and removed: colours fixed
- 2026-10-23 11:46 ui-fix-other PARKED (a different worker whose name only starts the same)
"""
    FACTS = {"ui-fix": {
        "first": "2026-10-23 10:00:05",
        "journal_writes": [{"ts": "2026-10-23 10:03:00", "file": "ui-fix.md"}, {"ts": "2026-10-23 10:30:00", "file": "ui-fix.md"},
                           {"ts": "2026-10-23 10:31:00", "file": "ui-fix.md"}, {"ts": "2026-10-23 10:32:00", "file": "elsewhere.md"}],
        "msgs_in": [{"ts": "2026-10-23 10:10:00", "who": "overwatch", "text": "Item 2: also the footer"},
                    {"ts": "2026-10-23 10:12:00", "who": "overwatch", "text": "Item 3: and the header"},
                    {"ts": "2026-10-23 10:50:00", "who": "ow-ui-relay", "text": "looks good"}],
        "msgs_out": [{"ts": "2026-10-23 10:01:00", "to": "overwatch", "text": "STARTED ui fix feat/ui-fix"},
                     {"ts": "2026-10-23 10:15:00", "to": "overwatch", "text": "QUESTION ui fix: keep colours? (recommendation: yes)"},
                     {"ts": "2026-10-23 10:41:00", "to": "overwatch", "text": "DENIED ui fix: read credentials (classifier)"},
                     {"ts": "2026-10-23 11:44:00", "to": "overwatch", "text": "DONE ui fix: colours fixed"}],
    }}

    def timeline(self, **kw):
        args = dict(task="ui fix", words=["ui fix", "ui-fix"], prs=[pr(77)], facts=self.FACTS, notify_body=self.NOTIFY,
                    answers_=[{"task": "ui fix", "date": "2026-10-23", "time": "10:18", "kind": "answer", "text": "keep them"},
                              {"task": "other", "date": "2026-10-23", "time": "10:19", "kind": "answer", "text": "no"}],
                    decisions=[{"date": "2026-10-23", "project": "ui fix", "text": "Colours stay (owner 10:20)."}],
                    tracker={"date": "2026-10-23", "time": "10:02", "status": "done APP-123 10:06", "key": "APP-123"},
                    done_date="2026-10-23 11:44", journals={"ui-fix.md"}, now=NOW)
        args.update(kw)
        return data.task_timeline(**args)

    def test_the_story_oldest_first(self):
        evs = self.timeline()
        got = [(e["at"].strftime("%H:%M"), e["kind"], e["label"], e["count"]) for e in evs]
        self.assertEqual(got, [
            ("10:00", "start", "started ui-fix", 1),          # transcript time beats the log's 09:58 "launched"
            ("10:01", "report", "reported started", 1),
            ("10:02", "tracker", "Ticket requested", 1),
            ("10:03", "plan", "plan written", 1),
            ("10:05", "pr-open", "PR opened", 1),
            ("10:06", "tracker", "Ticket created", 1),
            ("10:10", "msg-in", "message from the manager", 2),  # two in a row fold into one line
            ("10:15", "question", "question 1 from ui-fix", 1),  # answered: the stamped decision below closed it
            ("10:18", "answer", "answer · by the owner", 1),     # an answers.md line with no ref
            ("10:20", "note", "manager note", 1),             # same minute: the log line, then the decision
            ("10:20", "decision", "answer to question 1 · decided by the owner", 1),  # author and time from the "(owner 10:20)" stamp
            ("10:30", "journal", "journal updated", 2),        # elsewhere.md is another task's journal
            ("10:41", "denied", "denied by the classifier", 1),  # log line and worker message: one, at the worker's time
            ("10:50", "msg-in", "message from you", 1),
            ("11:30", "pr-merged", "PR merged", 1),            # gh dates the merge; the log line about it is dropped
            ("11:44", "done", "done", 1),                      # worker DONE, log DONE and the row date: one event
        ])

    def test_two_questions_the_worker_sent_stay_two(self):
        facts = {"w": {"msgs_out": [{"ts": "2026-10-23 10:00:00", "to": "overwatch", "text": "QUESTION t: colour?"},
                                    {"ts": "2026-10-23 10:10:00", "to": "overwatch", "text": "QUESTION t: font?"}]}}
        evs = data.task_timeline("t", ["t", "w"], [], facts, "", now=NOW)
        self.assertEqual([(e["kind"], e["detail"][-7:]) for e in evs], [("question", "colour?"), ("question", "font?")])
        self.assertEqual([e["label"] for e in evs], ["question 1 from w", "question 2 from w"])

    def test_runs_keep_their_items_and_span(self):
        run = next(e for e in self.timeline() if e["kind"] == "msg-in" and e["count"] == 2)
        self.assertEqual([i["detail"] for i in run["items"]], ["Item 2: also the footer", "Item 3: and the header"])
        self.assertEqual(run["end"].strftime("%H:%M"), "10:12")

    def test_another_worker_with_a_longer_name_is_not_this_task(self):
        texts = " ".join(e["detail"] for e in self.timeline())
        self.assertNotIn("ui-fix-other", texts)
        self.assertNotIn("other-task", texts)  # only the clause about this task is kept from a shared line

    def test_without_transcript_the_log_lines_carry_it(self):
        evs = self.timeline(facts={}, prs=[], answers_=[], decisions=[], tracker=None)
        kinds = [(e["kind"], e["label"]) for e in evs]
        # the 11:31 merge line names neither the task nor a known PR without gh, so it is not this task's
        self.assertEqual(kinds, [("start", "launched"), ("note", "manager note"), ("denied", "denied by the classifier"),
                                 ("done", "done")])

    def test_open_pr_closed_pr_and_an_open_question(self):
        evs = self.timeline(facts={}, notify_body="", answers_=[], decisions=[], tracker=None, done_date="",
                            prs=[pr(5, state="open", merged=""), pr(6, state="closed", merged="", closed="2026-10-23 11:00")],
                            needs=[{"open": True, "kind": "question", "time": "11:50", "text": "which colour?"}])
        self.assertEqual([(e["kind"], e.get("ref", {}).get("n")) for e in evs],
                         [("pr-open", 5), ("pr-open", 6), ("pr-closed", 6), ("question", None)])

    def test_panel_markup(self):
        ctx = {"timeline": self.timeline(), "info": {"workers": [{"name": "ui-fix", "status": "working"}], "state": "running"}}
        html = views.timeline_panel(ctx, now=NOW)
        self.assertIn('<ol class="timeline">', html)
        self.assertIn('class="ev k-start"', html)
        self.assertIn('<time class="num">10:10-10:12</time>', html)
        self.assertIn('×2', html)
        self.assertIn('title="10:10 Item 2: also the footer\n10:12 Item 3: and the header"', html)
        self.assertIn('class="prc prc-merged"', html)  # PR events carry the state chip
        self.assertIn(">APP-123<", html)
        self.assertTrue(html.rstrip().endswith("</ol></section>"))
        self.assertLess(html.index("started ui-fix"), html.index(">done<"))  # oldest at the top
        self.assertIn('class="ev k-now"', html.split(">done<")[1])  # a running task ends with "now"
        self.assertIn("Nothing yet", views.timeline_panel({"timeline": [], "info": {}}))


LEDGER = """# Ledger
## Manager
- session: overwatch, id e420e1b0
## Roster

| project | goal | priority | source | status | grants | model | journal |
| --- | --- | --- | --- | --- | --- | --- | --- |
| prep task | g | 1 | inbox | prompt written 09:12, spawn next | none | opus | none |
| side task | g | 1 | inbox | active, PR #34 open | none | opus | journals/side-run.md |

## Live sessions

| title | name | id | project | model | mode | started | last journal | last check | goal |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |

## Notify log
- 2026-10-23 09:01 worker side-run (abcd1234) launched for side task
"""
PROJECTS = """# Projects

## Active

- prep task | g | inbox | #repo x
- side task | the side goal | inbox 09:00 | #repo x #grant merge-dev (flag: check the footer) (worker side-run, added from the UI 09:00)

## Parked by the owner

## Done (move rows here, newest first)
"""


class TaskPageTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "prompts"))
        os.makedirs(os.path.join(self.dir, "journals"))
        for name, text in (("projects.md", PROJECTS), ("ledger.md", LEDGER), ("journals/side-run.md", WITH_PLAN)):
            with open(os.path.join(self.dir, name), "w") as f:
                f.write(text)
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        started = (datetime.datetime.now() - datetime.timedelta(minutes=30)).timestamp() * 1000
        self.session = {"name": "side-run", "id": "abcd1234", "sessionId": "abcd1234-0000", "kind": "background",
                        "status": "busy", "startedAt": started, "cwd": "/work/x"}
        self.calls = []
        today = datetime.date.today().isoformat()

        def fake(path, body=None, timeout=60):
            self.calls.append(path)
            if path.startswith("/agents"):
                return {"sessions": [self.session]}
            if path == "/capacity":
                return {"text": ""}
            if path == "/repos":
                return {"repos": []}
            if path.startswith("/prs"):
                return {"prs": {}}
            if path.startswith("/stream"):
                return {"events": [], "last_activity": ""}
            if path.startswith("/facts"):
                return {"facts": {"side-run": {"model": "claude-opus-5-6", "first": today + " 09:02:00", "last_at": "",
                                               "turns": 1, "tool_calls": 3, "subagents": 0, "first_prompt": "go",
                                               "msgs_in": [{"ts": today + " 09:20:00", "who": "overwatch", "text": "Item 2"}],
                                               "msgs_out": [], "journal_writes": [{"ts": today + " 09:05:00", "file": "side-run.md"}]}}}
            return {}
        self.server.bridge = fake

    def tearDown(self):
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def test_old_sections_are_gone_and_the_new_ones_are_live(self):
        html = self.server.task_page({}, "side-task")
        main = html.split("<main")[1]
        for old in ("<summary>Write to the manager</summary>", "<summary>Timeline", "<summary>Journal</summary>",
                    "<summary>Row</summary>", 'class="glass card disclosures"', '<p class="mono faint">',
                    ">Pull requests<", ">Decisions<"):
            self.assertNotIn(old, main)
        self.assertNotIn('data-live="progress"', main)  # one timeline: the Progress box is gone
        self.assertNotIn('id="prog-h"', main)
        self.assertIn('data-live="questions"', main)
        self.assertIn('data-live="timeline"', main)
        self.assertLess(main.index('id="term"'), main.index('data-live="questions"'))  # under the console
        self.assertLess(main.index('data-live="questions"'), main.index('data-live="timeline"'))  # one column, in order
        flow = main.split('<div class="task-flow">')[1]
        self.assertTrue(flow.startswith('<div class="live" data-live="questions">'))  # no gallery here: no screenshots
        tl = main.split('data-live="timeline"')[1]
        self.assertIn("Keep the old link?", flow.split('data-live="timeline"')[0])  # the open question keeps its box
        # the plan on the timeline: two ticked steps, render it in progress (now), rebuild to come
        self.assertEqual(tl.count('class="ev k-step"'), 2)
        self.assertRegex(tl, r'class="ev k-step-now is-now".*<time class="num">now</time><span class="ev-label">render it</span>')
        self.assertRegex(tl, r'class="timeline is-ahead".*<span class="ev-label">rebuild</span>')
        self.assertIn("started side-run", main)
        self.assertIn("plan written", main)
        self.assertIn("message from the manager", main)
        self.assertIn('value="2" max="4"', main)

    def test_write_to_the_manager_is_a_header_button_and_a_dialog_outside_live_regions(self):
        html = self.server.task_page({}, "side-task")
        head = html.split('data-live="head"')[1].split("</header></div>")[0]
        self.assertIn('href="/task/side-task?compose=1#compose" data-compose-open>Write to the manager</a>', head)
        dialog = re.search(r'<dialog class="compose glass-float" id="compose".*?</dialog>', html, re.S).group(0)
        self.assertNotIn(" open>", dialog.split(">")[0] + ">")  # closed until the button opens it
        self.assertIn('action="/answers/save"', dialog)
        self.assertIn('data-attach', dialog)  # paste / drop / upload as before
        for name, value in (("kind", "answer"), ("task", "side task"), ("ref", "-"), ("back", "/task/side-task")):
            self.assertIn('<input type="hidden" name="{}" value="{}">'.format(name, value), dialog)
        self.assertNotIn("<dialog", head)  # outside the head region: a refresh never touches what is being typed
        before = html[:html.index('<dialog class="compose')]
        self.assertTrue(before.endswith("</header></div>"))  # right after the closed head region, before the others
        opened = self.server.task_page({"compose": ["1"]}, "side-task")
        self.assertIn('<dialog class="compose glass-float" id="compose" data-compose aria-labelledby="compose-h" open>', opened)

    def test_row_facts_are_header_chips_and_the_goal_a_title(self):
        html = self.server.task_page({}, "side-task")
        facts = html.split('<p class="facts">')[1].split("</p>")[0]
        head = html.split('<header class="task-head">')[1].split('<div class="actions">')[0]
        self.assertNotIn("inbox 09:00", head)  # the source stays in projects.md, not in the header
        self.assertNotIn('title="Source"', html)
        self.assertIn('<span class="chip chip-grant" title="Grant">merge-dev</span>', facts)
        self.assertIn('<span class="chip chip-flag" title="Flag">check the footer</span>', facts)
        self.assertIn('<h1 title="the side goal">side task</h1>', html)

    def test_a_task_that_has_not_started_waits_calmly_without_a_transcript_call(self):
        self.calls.clear()
        html = self.server.task_page({}, "prep-task")
        self.assertIn("Waiting to start", html)
        self.assertIn("preparing", html.split("waiting-start")[1].split("</div>")[0])
        self.assertNotIn("no transcript found", html)
        self.assertNotIn('id="term"', html)
        self.assertFalse([c for c in self.calls if c.startswith("/stream")], self.calls)
        # every page reads the live workers' and the manager's questions and answers; never the waiting task's transcript
        self.assertFalse([c for c in self.calls if c.startswith("/facts") and "prep" in c], self.calls)


class BridgeTest(unittest.TestCase):
    def setUp(self):
        import ow_bridge
        self.b = ow_bridge

    def test_checks_summary_reads_both_shapes(self):
        cs = self.b.checks_summary
        run = lambda status, conclusion="": {"__typename": "CheckRun", "status": status, "conclusion": conclusion}
        ctx = lambda state: {"__typename": "StatusContext", "state": state}
        self.assertEqual(cs([run("COMPLETED", "SUCCESS"), ctx("SUCCESS"), run("COMPLETED", "SKIPPED")])["state"], "green")
        self.assertEqual(cs([run("COMPLETED", "SUCCESS"), run("IN_PROGRESS")])["state"], "pending")
        self.assertEqual(cs([ctx("PENDING"), run("COMPLETED", "SUCCESS")])["state"], "pending")
        red = cs([run("COMPLETED", "FAILURE"), ctx("ERROR"), run("IN_PROGRESS")])
        self.assertEqual((red["state"], red["failed"], red["pending"], red["total"]), ("red", 2, 1, 3))
        self.assertEqual(cs([])["state"], "none")
        self.assertEqual(cs(None)["state"], "none")
        self.assertIn("createdAt", self.b.PR_FIELDS)
        self.assertIn("statusCheckRollup", self.b.PR_FIELDS)

    def test_facts_collect_messages_and_journal_writes(self):
        recs = [
            {"type": "user", "timestamp": "2026-10-23T08:00:00Z", "message": {"content": "go"}},
            {"type": "attachment", "timestamp": "2026-10-23T08:05:00Z", "attachment": {"type": "queued_command",
             "prompt": '<cross-session-message from="uds:x" from-name="overwatch">Item 2: more</cross-session-message>'}},
            {"type": "assistant", "timestamp": "2026-10-23T08:06:00Z", "message": {"id": "m1", "content": [
                {"type": "tool_use", "id": "t1", "name": "SendMessage", "input": {"to": "overwatch", "message": "STARTED x"}},
                {"type": "tool_use", "id": "t2", "name": "Write", "input": {"file_path": "/s/journals/x.md", "content": "j"}},
                {"type": "tool_use", "id": "t3", "name": "Write", "input": {"file_path": "/s/journals/shots-x/a.md"}},
                {"type": "tool_use", "id": "t4", "name": "Read", "input": {"file_path": "/s/journals/y.md"}}]}},
        ]
        d = tempfile.mkdtemp()
        try:
            path = os.path.join(d, "t.jsonl")
            with open(path, "w") as f:
                f.write("\n".join(json.dumps(r, separators=(",", ":")) for r in recs) + "\n")  # compact, like the harness
            st = self.b.new_facts()
            self.b._facts_scan(path, st)
        finally:
            shutil.rmtree(d)
        self.assertEqual([(m["who"], m["text"]) for m in st["msgs_in"]], [("overwatch", "Item 2: more")])
        self.assertEqual([(m["to"], m["text"]) for m in st["msgs_out"]], [("overwatch", "STARTED x")])
        self.assertEqual([w["file"] for w in st["journal_writes"]], ["x.md"])
        self.assertEqual(st["turns"], 2)

    def test_a_transcript_miss_is_forgotten_after_seconds(self):
        self.assertLessEqual(self.b.MISS_TTL, 15)
        self.b._PATH_CACHE["ghost-x"] = (time.time() - self.b.MISS_TTL - 1, None)
        found = []
        orig = self.b._transcript_lookup
        self.b._transcript_lookup = lambda key, rows=None: found.append(key) or "/tmp/whatever.jsonl"
        try:
            self.assertEqual(self.b.transcript_for("ghost-x", []), "/tmp/whatever.jsonl")
        finally:
            self.b._transcript_lookup = orig
            self.b._PATH_CACHE.pop("ghost-x", None)
        self.assertEqual(found, ["ghost-x"])


if __name__ == "__main__":
    unittest.main()


class PruneTest(unittest.TestCase):
    """Images sent with messages are kept 30 days: old ones go, fresh ones, symlinks and other files stay."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.outside = tempfile.mkdtemp()
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)

    def tearDown(self):
        shutil.rmtree(self.dir)
        shutil.rmtree(self.outside)
        os.environ.pop("OW_STATE", None)

    def put(self, rel, text="x"):
        path = os.path.join(self.dir, "attachments", rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        return path

    def test_old_images_go_the_rest_stays(self):
        now = datetime.datetime(2026, 12, 1, 12, 0)
        old = self.put("2026-10-23/101010-1.png")
        old_jpg = self.put("2026-10-23/101011-1.JPG")
        side = self.put("2026-10-23/101010-1.json")      # the crop's comment sidecar goes with it
        orphan = self.put("2026-10-24/101010-9.json")    # an old sidecar without its crop goes too
        note = self.put("2026-10-23/readme.txt")         # anything else stays
        alone = self.put("2026-10-20/090000-1.webp")      # its folder ends up empty and goes too
        fresh = self.put("2026-11-15/120000-1.png")
        edge = self.put("2026-11-01/000001-1.png")         # 30.5 days ago, but the whole day counts: it stays
        target = os.path.join(self.outside, "keep.png")
        with open(target, "w") as f:
            f.write("outside")
        link_dir = os.path.join(self.dir, "attachments", "2026-01-01")
        os.symlink(self.outside, link_dir)                   # a linked old date folder: skipped
        os.symlink(target, os.path.join(self.dir, "attachments", "2026-10-23", "linked.png"))  # a linked file: skipped
        os.symlink(fresh, os.path.join(self.dir, "attachments", "2026-10-23", "inner.png"))  # even one pointing inside
        odd = self.put("misc/old.png")                       # a folder that is not a date: its mtime decides
        old_ts = (now - datetime.timedelta(days=40)).timestamp()
        os.utime(os.path.dirname(odd), (old_ts, old_ts))
        self.assertEqual(self.server.prune_attachments(now=now), 6)
        for p in (old, old_jpg, alone, odd, side, orphan):
            self.assertFalse(os.path.exists(p), p)
        for p in (note, fresh, edge, target):
            self.assertTrue(os.path.exists(p), p)
        self.assertTrue(os.path.islink(os.path.join(self.dir, "attachments", "2026-10-23", "linked.png")))
        self.assertTrue(os.path.islink(os.path.join(self.dir, "attachments", "2026-10-23", "inner.png")))
        self.assertTrue(os.path.islink(link_dir))
        self.assertFalse(os.path.exists(os.path.dirname(alone)))   # empty date folder removed
        self.assertTrue(os.path.isdir(os.path.dirname(old)))       # still holds the note and the links
        self.assertFalse(os.path.exists(os.path.dirname(orphan)))  # emptied, removed
        self.assertEqual(self.server.prune_attachments(state=self.outside), 0)  # no attachments folder: nothing to do


class DashboardIdeasTest(unittest.TestCase):
    """Item 8: no since card; under the prompt only untaken ideas; Running lists queued and unwritten tasks too."""

    def test_running_has_queued_and_unwritten_and_the_prompt_only_new_ideas(self):
        import test_v5
        ctx = test_v5.dash_ctx({"q1": ("queued", "", []), "s1": ("starting", "waiting for capacity", [])},
                               [test_v5.idea("fresh", "new"), test_v5.idea("taken one", "taken 09:05, task: brand new"),
                                test_v5.idea("old taken", "taken 09:05, task: q1")])
        html = views.dashboard(ctx)
        ideas = html.split('data-live="ideas"')[1].split("</section>")[0]
        self.assertIn("fresh", ideas)
        self.assertNotIn("taken one", ideas)
        running = html.split('data-live="running"')[1]
        for name in (">q1<", ">s1<", ">brand new<"):
            self.assertIn(name, running)
            self.assertEqual(html.count(name), 1, name)
        self.assertLess(running.index(">s1<"), running.index(">q1<"))  # starting before queued
        self.assertIn("preparing · from your idea at 09:00", running)
        self.assertNotIn("since", html.lower().replace("since=", ""))

    def test_the_since_card_is_gone(self):
        import server
        self.assertFalse(hasattr(server, "since_card"))
        self.assertFalse(hasattr(data, "since_groups"))
        self.assertFalse(hasattr(views, "since_card"))
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            self.assertNotIn("ow-last-visit", f.read())
        with open(os.path.join(HERE, "..", "app", "static", "style.css")) as f:
            self.assertNotIn(".since", f.read())


class TasksMergeTest(TaskPageTest):
    """Item 7: History folded into Tasks: dates, day blocks, pages, search, state filters, /history redirect.
    Item 14: no repo filter."""
    EXTRA = """- parked one | waits for a vendor | the owner 2026-10-20 | #repo y
"""

    def setUp(self):
        super().setUp()
        path = os.path.join(self.dir, "projects.md")
        text = open(path).read().replace("## Parked by the owner\n", "## Parked by the owner\n\n" + self.EXTRA)
        text = text.replace("## Done (move rows here, newest first)\n", "## Done (move rows here, newest first)\n\n"
                            "- 2026-10-21 18:05 old thing | finished long ago | s | #repo x\n"
                            "- 2026-10-22 22:10 templates | simpler templates | s | #repo y\n")
        with open(path, "w") as f:
            f.write(text)
        with open(os.path.join(self.dir, "journals", "templates.md"), "w") as f:
            f.write("# templates journal\nupdated: 2026-10-22 22:10 by templates\n## Done\n- the magic-word fix\n")

    def page(self, **q):
        return self.server.tasks_page({k: [v] for k, v in q.items()})

    def names(self, html):
        return re.findall(r'<span class="tl-name">([^<]+)</span>', html.split('data-live="tasks"')[1])

    def test_every_task_open_and_finished_in_day_blocks_with_times(self):
        html = self.page()
        self.assertEqual(sorted(self.names(html)), sorted(["side task", "prep task", "parked one", "old thing", "templates"]))
        self.assertIn('<h2 class="day-h">21 Oct 2026', html)
        self.assertIn('<h2 class="day-h">20 Oct 2026', html)  # the parked row's source date
        self.assertIn('<h2 class="day-h">Today', html)  # the running worker started today
        self.assertIn('<span class="tl-time num">18:05</span>', html)
        self.assertLess(html.index(">side task<"), html.index(">old thing<"))  # newest first

    def test_state_filters_with_counts_and_no_repo_filter(self):
        done = self.page(f="done")
        self.assertEqual(sorted(self.names(done)), ["old thing", "templates"])
        self.assertIn('href="/tasks?f=done" aria-current="true">Done <span class="num">2</span>', done)
        self.assertIn('href="/tasks?f=parked">Parked <span class="num">1</span>', done)
        y = self.page(repo="y")  # an old link with repo= is ignored: every task shows
        self.assertEqual(len(self.names(y)), 5)
        for gone in ('id="trepo"', "All repos", "<select", "repo="):
            self.assertNotIn(gone, y)

    def test_search_names_goals_pr_numbers_and_journals(self):
        self.assertEqual(self.names(self.page(q="vendor")), ["parked one"])           # goal
        self.assertEqual(self.names(self.page(q="magic-word")), ["templates"])        # journal text
        self.assertEqual(self.names(self.page(q="#12")), ["side task"])               # PR number from its journal
        self.assertEqual(self.names(self.page(q="12")), ["side task"])
        self.assertEqual(self.names(self.page(q="#34")), ["side task"])               # PR known only from the ledger
        self.assertEqual(self.names(self.page(q="old thing")), ["old thing"])         # name
        self.assertIn("No tasks match", self.page(q="nothing-like-this"))
        html = self.page(q="vendor", f="parked")
        self.assertIn('<input type="hidden" name="f" value="parked">', html)  # the search keeps the filter
        self.assertIn('value="vendor"', html)

    def test_pages_of_100_keep_the_day_grouping(self):
        rows = "".join("- 2026-09-{:02d} 10:{:02d} bulk {} | g | s | #repo x\n".format(1 + i // 60, i % 60, i) for i in range(120))
        path = os.path.join(self.dir, "projects.md")
        text = open(path).read().replace("## Done (move rows here, newest first)\n\n", "## Done (move rows here, newest first)\n\n" + rows)
        with open(path, "w") as f:
            f.write(text)
        one = self.page(f="done")
        two = self.page(f="done", page="2")
        self.assertEqual(len(self.names(one)), 100)
        self.assertEqual(len(self.names(two)), 22)
        self.assertIn('href="/tasks?f=done&amp;page=2" rel="next"', one)
        self.assertIn('<h2 class="day-h">1 Sep 2026', one)  # a day spanning both pages has its heading on both
        self.assertIn('<h2 class="day-h">1 Sep 2026', two)

    def test_history_is_gone_from_the_nav_and_redirects_to_done(self):
        html = self.page()
        nav = html.split('<nav class="dock"')[1].split("</nav>")[0]
        self.assertNotIn("History", nav)
        self.assertNotIn('href="/history"', html)
        with self.assertRaises(self.server.Redirect) as r:
            self.server.history_redirect({"q": ["gate"]})
        self.assertEqual(r.exception.location, "/tasks?f=done&q=gate")
        self.assertEqual(self.server.REDIRECTS["/search"], "/tasks?f=done")

    def test_task_when(self):
        p = data.parse_row("- x | g | inbox.md 2026-10-19 10:55 | #repo x")
        self.assertEqual(data.task_when(p, "active"), "2026-10-19 10:55")
        self.assertEqual(data.task_when(p, "active", journal_text="updated: 2026-10-22 08:00 by x"), "2026-10-22 08:00")
        started = datetime.datetime(2026, 10, 23, 9, 30).timestamp() * 1000
        self.assertEqual(data.task_when(p, "active", started, "updated: 2026-10-22 08:00"), "2026-10-23 09:30")
        done = data.parse_row("- 2026-10-21 18:05 y | g | s | #repo x")
        self.assertEqual(data.task_when(done, "done", started), "2026-10-21 18:05")
        self.assertEqual(data.task_when(data.parse_row("- z | g | s | #repo x"), "active", idea_stamp="2026-10-23 10:00"),
                         "2026-10-23 10:00")


class ShotDialogTest(unittest.TestCase):
    """Item 11: the comment box and Send share a baseline, no "goes to" text, prev / next and arrow keys."""

    def ctx(self, n):
        return {"gallery": ["journals/shots-x/{}.png".format(i) for i in range(n)], "comments": {}, "task": "t",
                "info": {"workers": [{"name": "w"}]}}

    def test_markup(self):
        many = views.gallery(self.ctx(3))
        self.assertNotIn("goes to", many)
        self.assertIn('data-shot-prev aria-label="Previous screenshot"', many)
        self.assertIn('data-shot-next aria-label="Next screenshot"', many)
        self.assertIn('<button type="submit" class="btn btn-primary shot-send">Send</button>', many)
        self.assertIn('rows="1"', many.split('id="shot-text"')[1].split(">")[0])
        one = views.gallery(self.ctx(1))
        self.assertNotIn("data-shot-prev", one)

    def test_script_and_style(self):
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            js = f.read()
        keys = js.split('dlg.addEventListener("keydown"')[1].split("});")[0]
        self.assertIn('"ArrowLeft"', keys)
        self.assertIn("t.value) return", keys)  # not while a comment is being written
        self.assertIn("if (!dlg.open) dlg.showModal()", js)  # stepping reuses the open dialog
        with open(os.path.join(HERE, "..", "app", "static", "style.css")) as f:
            css = f.read()
        self.assertIn(".shot-form { display: flex; gap: 8px; align-items: flex-end;", css)
        self.assertIn(".shot-send { height: 40px; }", css)


class OneColumnTest(unittest.TestCase):
    """Item 12: under the console one column, screenshots first, then progress, then the timeline; round neutral
    checkboxes; an open PR's checks ride on its timeline line."""

    def test_order_and_style(self):
        ctx = {"gallery": ["journals/shots-x/a.png", "journals/shots-x/b.png"], "comments": {}, "task": "t",
               "info": {"workers": [], "prs": []}, "progress": data.journal_progress(WITH_PLAN), "journal": {"name": "x.md"},
               "timeline": []}
        flow = '<div class="task-flow">{}{}{}</div>'.format(views.gallery(ctx), views.live("questions", views.questions_panel(ctx)),
                                                            views.live("timeline", views.timeline_panel(ctx)))
        import inspect
        src = inspect.getsource(views.task_page)
        self.assertIn('gallery(ctx), live("questions", questions_panel(ctx)), live("timeline", timeline_panel(ctx))', src)
        self.assertLess(flow.index("data-gallery"), flow.index('data-live="questions"'))
        with open(os.path.join(HERE, "..", "app", "static", "style.css")) as f:
            css = f.read()
        self.assertIn(".task-flow { display: grid; grid-template-columns: minmax(0, 1fr);", css)
        self.assertIn(".live { display: contents; }", css)  # an empty questions region is no grid item: no gap
        self.assertNotIn("task-below", css)
        done = css.split(".k-step .ev-icon {")[1].split("}")[0]  # a ticked step: round, neutral, never green
        self.assertNotIn("green", done)
        self.assertIn("var(--done-fill)", done)
        bar = css.split(".plan-bar::-webkit-progress-value {")[1].split("}")[0]
        self.assertNotIn("green", bar)

    def test_open_pr_checks_on_the_timeline(self):
        p = pr(9, state="open", merged="", checks={"state": "red", "failed": 2, "total": 5, "pending": 0})
        evs = data.task_timeline("t", ["t"], [p], {}, "", now=NOW)
        html = views.timeline_panel({"timeline": evs, "info": {}}, now=NOW)
        self.assertIn('<span class="ci ci-red">2 of 5 checks fail</span>', html)
