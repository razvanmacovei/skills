"""One timeline on the task page: the journal's Plan checklist rides on the Timeline. Ticked
steps sit in the past at the time the journal gives (else in plan order), the first unticked step is marked now with
the worker and its latest console line under it, the steps after it come greyed below; a Done task ends at done with
nothing to come. Every step opens to its whole text, and an open row stays open across a live refresh even when it
moves from to-come to now to past. The separate Progress box is gone; the open questions keep their box.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, HERE)  # test_task_page, for its state fixture
import data  # noqa: E402
import views  # noqa: E402

NOW = datetime.datetime(2026, 10, 23, 18, 50)
TASK = "overwatch ui timeline progress"
W = "overwatch-ui-timeline"

RUNNING = """# overwatch-ui-timeline journal
updated: 2026-10-23 18:40 by overwatch-ui-timeline
## Plan
- [x] Read protocol and sources; baseline 328 OK (18:27)
- [x] Data: plan zones from the journal Plan
- [ ] View: one Timeline with steps, `now` and the steps to come
- [ ] Tests and mutation checks
- [ ] Rebuild and screenshots
## Done
- 18:27 orientation
"""

NO_PLAN = """# y journal
updated: 2026-10-22 23:10 by y
## Done
- 23:10 DONE sent
- 22:50 tests green
## Next
- deploy after the merge
"""

FACTS = {W: {"first": "2026-10-23 18:24:00",
             "journal_writes": [{"ts": "2026-10-23 18:25:10", "file": W + ".md"}, {"ts": "2026-10-23 18:40:20", "file": W + ".md"}],
             "msgs_in": [{"ts": "2026-10-23 18:35:00", "who": "overwatch", "text": "Manager is live"}],
             "msgs_out": []}}
WORKER = {"name": W, "status": "working"}
STREAM = {"events": [{"kind": "tool", "tool": "Edit", "desc": "Edit app/views.py"}]}


def zones(text, section="active"):
    return data.plan_zones(data.journal_progress(text), section)


def story(text, section="active", done_date="", plan_at=data.parse_local("2026-10-23 18:40:00")):
    plan = zones(text, section)
    return plan, data.task_timeline(TASK, [TASK, W], [], FACTS, "", done_date=done_date, journals={W + ".md"}, now=NOW,
                                     plan=plan["past"], plan_at=plan_at, plan_by=W)


def page(text, section="active", workers=(WORKER,), done_date=""):
    plan, evs = story(text, section, done_date)
    ctx = {"timeline": evs, "plan": plan, "section": section, "journal": {"name": W + ".md"}, "stream": STREAM,
           "selected": {"name": W}, "info": {"workers": list(workers), "state": "running" if workers else "done"}}
    return views.timeline_panel(ctx, now=NOW)


def row_kinds(html):
    return re.findall(r'<li class="ev (k-[a-z-]+)', html)


class ZonesTest(unittest.TestCase):
    def test_ticked_are_past_first_unticked_is_now_the_rest_to_come(self):
        z = zones(RUNNING)
        self.assertEqual([s["n"] for s in z["past"]], [1, 2])
        self.assertEqual(z["now"]["n"], 3)
        self.assertEqual([s["n"] for s in z["upcoming"]], [4, 5])
        self.assertEqual((z["done"], z["total"]), (2, 5))

    def test_a_step_ticked_out_of_order_is_past_and_now_is_the_first_unticked(self):
        z = zones("## Plan\n- [x] a\n- [ ] b\n- [x] c\n- [ ] d\n")
        self.assertEqual([s["text"] for s in z["past"]], ["a", "c"])
        self.assertEqual(z["now"]["text"], "b")
        self.assertEqual([s["text"] for s in z["upcoming"]], ["d"])

    def test_a_done_task_has_no_now_and_nothing_to_come(self):
        z = zones(RUNNING, "done")
        self.assertIsNone(z["now"])
        self.assertEqual(z["upcoming"], [])
        self.assertEqual([(s["n"], s["skipped"]) for s in z["past"]], [(1, False), (2, False), (3, True), (4, True), (5, True)])
        self.assertEqual((z["done"], z["total"]), (5, 5))

    def test_a_new_plan_item_is_simply_a_new_step(self):
        z = zones(RUNNING.replace("- [ ] Rebuild", "- [ ] Self-review\n- [ ] Rebuild"))
        self.assertEqual([s["text"] for s in z["upcoming"]], ["Tests and mutation checks", "Self-review", "Rebuild and screenshots"])

    def test_no_journal_and_no_plan(self):
        self.assertEqual(data.plan_zones(None), {"past": [], "now": None, "upcoming": [], "done": 0, "total": 0})
        z = zones(NO_PLAN)  # no Plan: Done (oldest first, with its times) then Next
        self.assertEqual([(s["text"], s["time"]) for s in z["past"]], [("tests green", "22:50"), ("DONE sent", "23:10")])
        self.assertEqual(z["now"]["text"], "deploy after the merge")

    def test_step_time(self):
        self.assertEqual(data.step_time("Measure tokens, write the plan (PLAN-READY 15:34)"), "15:34")
        self.assertEqual(data.step_time("Migration cutover 16:08 (backup sha 16bd093b)"), "16:08")
        self.assertEqual(data.step_time("9:05 started, done 9:40"), "09:40")
        self.assertEqual(data.step_time("Item 13: no claude process per request"), "")
        self.assertEqual(data.step_time("ratio 24:99 and 1:2"), "")


class StoryTest(unittest.TestCase):
    def test_past_steps_sit_at_their_time_else_in_plan_order_at_the_journal_write(self):
        _, evs = story(RUNNING)
        steps = [(e["at"].strftime("%H:%M"), e["n"], e["no_time"]) for e in evs if e["kind"] == "step"]
        self.assertEqual(steps, [("18:27", 1, False), ("18:40", 2, True)])
        order = [e["kind"] for e in evs]
        self.assertLess(order.index("plan"), order.index("step"))  # step 1 after the plan was written
        self.assertGreater(order.index("msg-in"), order.index("step"))  # the 18:35 message after step 1
        self.assertEqual(evs[-2]["kind"], "step")  # step 2 just before the 18:40 journal write that ticked it
        self.assertEqual(evs[-1]["kind"], "journal")

    def test_an_untimed_step_never_sits_after_a_later_timed_one(self):
        _, evs = story("## Plan\n- [x] a\n- [x] b at 18:30\n- [x] c\n")
        self.assertEqual([e["detail"] for e in evs if e["kind"] == "step"], ["a", "b at 18:30", "c"])

    def test_a_step_time_after_the_journal_write_is_the_day_before(self):
        _, evs = story("## Plan\n- [x] late one 23:50\n", plan_at=data.parse_local("2026-10-23 00:10:00"))
        self.assertEqual(next(e for e in evs if e["kind"] == "step")["at"], datetime.datetime(2026, 10, 22, 23, 50))

    def test_a_step_time_takes_the_journal_day_not_today(self):
        _, evs = story("## Plan\n- [x] cutover 14:00\n", "done", plan_at=data.parse_local("2026-10-20 15:00:00"))
        self.assertEqual(next(e for e in evs if e["kind"] == "step")["at"], datetime.datetime(2026, 10, 20, 14, 0))


class PanelTest(unittest.TestCase):
    def test_running_task_past_now_and_to_come(self):
        html = page(RUNNING)
        main, ahead = html.split('<ol class="timeline is-ahead"')
        self.assertEqual(row_kinds(ahead), ["k-step-next", "k-step-next"])
        self.assertIn('<span class="ev-label">Tests and mutation checks</span>', ahead)
        self.assertIn('<span class="step-n num">4</span>', ahead)
        kinds = row_kinds(main)
        self.assertEqual(kinds.count("k-step"), 2)
        self.assertEqual(kinds[-1], "k-step-now")  # now closes the story; nothing of the story below it
        self.assertNotIn("k-now", kinds)  # the step replaces the bare "worker running" line
        now = main.split('class="ev k-step-now')[1]
        self.assertIn('<time class="num">now</time><span class="ev-label">View: one Timeline with steps, <code>now</code>', now)
        self.assertRegex(now, r'<p class="ev-under"><span class="dot dot-working"[^>]*></span> <b>overwatch-ui-timeline</b> '
                              r'running <span class="ev-last">· Edit app/views.py</span></p>')
        self.assertIn('<span class="ev-label">Read protocol and sources; baseline 328 OK (18:27)</span>'
                      '<span class="ev-detail">overwatch-ui-timeline</span>', main)  # title line: what, who; time first
        self.assertIn('<span class="count num" title="plan steps done">2 of 5</span>', html)

    def test_done_task_ends_at_done_with_nothing_to_come(self):
        html = page(RUNNING, "done", workers=(), done_date="2026-10-23 18:45")
        self.assertNotIn("is-ahead", html)
        self.assertNotIn("k-step-now", html)
        kinds = row_kinds(html)
        self.assertEqual(kinds[-1], "k-done")
        self.assertEqual(kinds.count("k-step"), 5)
        self.assertEqual(html.count('class="ev k-step is-skipped"'), 3)
        self.assertIn("not ticked when the task was done", html)
        self.assertIn('<span class="count num" title="plan steps done">5 of 5</span>', html)

    def test_parked_task_marks_where_it_stopped(self):
        html = page(RUNNING, "parked", workers=())
        now = html.split('class="ev k-step-now"')[1]
        self.assertIn('<time class="num">next</time>', now)
        self.assertIn('<p class="ev-under">parked here</p>', now)

    def test_a_journal_without_a_plan_still_renders_the_timeline(self):
        html = page(NO_PLAN)
        self.assertIn("started overwatch-ui-timeline", html)
        self.assertIn("message from the manager", html)
        self.assertIn('<span class="ev-label">deploy after the merge</span>', html)
        ctx = {"timeline": data.task_timeline(TASK, [TASK, W], [], FACTS, "", now=NOW), "plan": data.plan_zones(None),
               "info": {"workers": [WORKER], "state": "running"}}
        bare = views.timeline_panel(ctx, now=NOW)  # no journal at all: the story, then the worker's now line
        self.assertEqual(row_kinds(bare)[-1], "k-now")
        self.assertNotIn("plan-bar", bare)

    def test_every_step_opens_to_its_whole_text(self):
        html = page(RUNNING)
        for kind in ("k-step", "k-step-now", "k-step-next"):
            for li in re.findall(r'<li class="ev {}[ "].*?</li>'.format(kind), html, re.S):
                self.assertIn('aria-expanded="false"', li)
                self.assertRegex(li, r'<div class="ev-more" id="step-[a-z0-9-]+-more" hidden><p class="ev-full">')
        self.assertIn("the journal gives no time for it: placed in plan order", html)
        self.assertIn("ticked in the journal by overwatch-ui-timeline", html)


class RefreshTest(unittest.TestCase):
    """app.js keepOpen reopens rows by data-expand after a refresh: a step must keep its key while it moves zones
    and while new steps appear above it."""

    def key(self, html, label):
        m = re.search(r'data-expand="([^"]+)"><span class="ev-icon"[^>]*>(?:(?!</li>).)*?<span class="ev-label">{}</span>'.format(
            re.escape(label)), html, re.S)
        self.assertTrue(m, label)
        return m.group(1)

    def test_a_step_keeps_its_key_from_to_come_to_now_to_past(self):
        label = "Tests and mutation checks"
        before = self.key(page(RUNNING), label)
        now = self.key(page(RUNNING.replace("- [ ] View", "- [x] View")), label)
        past = self.key(page(RUNNING.replace("- [ ] View", "- [x] View").replace("- [ ] Tests", "- [x] Tests")
                             .replace("## Plan\n", "## Plan\n- [x] A new first step\n")), label)
        self.assertEqual(before, now)
        self.assertEqual(before, past)

    def test_keys_are_unique(self):
        html = page(RUNNING.replace("- [ ] Rebuild and screenshots", "- [ ] Rebuild and screenshots\n- [ ] Rebuild and screenshots"))
        keys = re.findall(r'data-expand="([^"]+)"', html)
        self.assertEqual(len(keys), len(set(keys)))

    def test_the_script_keeps_open_rows_by_key(self):
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            js = f.read()
        keep = js.split("var keepOpen = function")[1].split("};")[0]
        self.assertIn('querySelectorAll("[data-expand].is-open")', keep)
        self.assertIn("setOpen(x, true)", keep)


class RosterJournalsTest(unittest.TestCase):
    """A Roster journal cell may list several journals ("journals/ow-ledger-plan.md, journals/plan-ow-ledger.md"):
    each is the task's, so a finished task still finds its journal and its plan reaches the timeline."""

    def test_every_journal_in_the_cell_maps_to_the_task(self):
        import test_task_page
        t = test_task_page.TaskPageTest("test_old_sections_are_gone_and_the_new_ones_are_live")
        t.setUp()
        try:
            path = os.path.join(t.dir, "ledger.md")
            with open(path) as f:
                text = f.read()
            with open(path, "w") as f:
                f.write(text.replace("| journals/side-run.md |", "| journals/side-run.md, journals/plan-side.md |"))
            got = t.server.gather({})["journal_task"]
            self.assertEqual(got.get("plan-side.md"), "side task")
            self.assertEqual(got.get("side-run.md"), "side task")
            self.assertFalse([k for k in got if "," in k])
        finally:
            t.tearDown()


if __name__ == "__main__":
    unittest.main()
