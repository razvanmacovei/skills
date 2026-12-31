"""Every truncated event opens to its full text: a timeline row with more to say than its
line is focusable with aria-expanded and carries its full text in a hidden block (a folded row lists each message
with its own time); a short row stays plain. Needs you texts and the Manager page's waiting rows open the same way
when they are cut. A Notify log line counts as the task's done only when its DONE is about the task (the 15:38
line about ow-cadence-watchdog that merely names ow-ledger-plan is a manager note).
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import data  # noqa: E402
import views  # noqa: E402

NOW = datetime.datetime(2026, 10, 23, 16, 0)
LONG = ("Ownership update from the manager: a second worker (overwatch-ui-needs-state) now edits app/data.py "
        "task_state and its feeders, app/views.py and app/static; you keep _worker, task_pr_mentions and the "
        "decision-queue parsing")
TASK = "overwatch deterministic ledger"
LINE_1538 = ("2026-10-23 15:38 the owner: GO for the deterministic ledger plan as written; NO manager rotation rule at "
             "300K (removed from the plan); Notify log roll not chosen. GO relayed to ow-ledger-plan with ownership: "
             "new scripts now, bin/*.sh edits after ow-bin-capacity DONE, SKILL.md and data.py free now. "
             "ow-cadence-watchdog DONE and removed: GET /watchdog live (all clear)")


def ev(minute, kind="msg-in", label="message from the manager", detail="", **kw):
    return data._ev(datetime.datetime(2026, 10, 23, 15, minute), kind, label, detail, **kw)


def panel(evs):
    return views.timeline_panel({"timeline": evs, "info": {}}, now=NOW)


def row(html, label):
    m = re.search(r'<li class="ev [^"]*"[^>]*>(?:(?!</li>).)*?<span class="ev-label">{}(?:(?!<li class="ev ).)*'.format(
        re.escape(label)), html, re.S)
    assert m, label
    return m.group(0)


class TimelineRowTest(unittest.TestCase):
    def test_a_long_row_opens_to_its_full_text(self):
        r = row(panel([ev(40, detail=LONG)]), "message from the manager")
        m = re.search(r' tabindex="0" aria-expanded="false" aria-controls="([^"]+)" data-expand="([^"]+)"', r)
        self.assertTrue(m)
        self.assertEqual(m.group(1), m.group(2) + "-more")
        self.assertIn('<div class="ev-more" id="{}" hidden><p class="ev-full">{}</p></div>'.format(
            m.group(1), views.e(LONG)), r)
        self.assertIn("…</span>", r)  # the line itself stays clipped: nothing jumps until it is opened

    def test_a_short_row_stays_plain(self):
        r = row(panel([ev(40, kind="journal", label="journal updated")]), "journal updated")
        for gone in ("tabindex", "aria-expanded", "data-expand", "ev-more"):
            self.assertNotIn(gone, r)
        r = row(panel([ev(41, kind="note", label="manager note", detail="short and complete")]), "manager note")
        self.assertNotIn("data-expand", r)

    def test_a_folded_row_lists_each_message_with_its_own_time(self):
        first, second = ev(40, detail=LONG), ev(44, detail="Second message, also complete here")
        evs = data.task_timeline(TASK, [TASK, "ow-ledger-plan"], [], {"ow-ledger-plan": {"msgs_in": [
            {"ts": "2026-10-23 15:40:00", "who": "overwatch", "text": first["detail"]},
            {"ts": "2026-10-23 15:44:00", "who": "overwatch", "text": second["detail"]}], "msgs_out": [],
            "journal_writes": []}}, "", now=NOW)
        folded = [x for x in evs if x["count"] > 1]
        self.assertEqual(len(folded), 1)
        r = row(panel(evs), folded[0]["label"])
        self.assertIn('<ol class="ev-items"><li><time class="num">15:40</time><span>{}</span></li>'
                      '<li><time class="num">15:44</time><span>{}</span></li></ol>'.format(views.e(LONG), views.e(second["detail"])), r)
        self.assertIn('data-expand="', r)

    def test_the_answer_and_note_are_in_the_opened_row(self):
        q = ev(44, kind="question", label="question 1 from w", detail="Make it 880?", n=1,
               answer={"text": "yes, 880"}, answered="answered by the manager 15:45", note="decided 880 (owner 15:45)")
        r = row(panel([q]), "question 1 from w")
        self.assertIn('<p class="ev-extra">decisions.md: decided 880 (owner 15:45)</p>', r)
        self.assertIn('<p class="ev-extra">answered by the manager 15:45: yes, 880</p>', r)
        self.assertNotIn('class="ev-full"', r)  # the question itself fits its line

    def test_two_rows_of_the_same_kind_and_second_get_distinct_keys(self):
        html = panel([ev(40, detail=LONG), ev(40, detail=LONG + " again")])
        keys = re.findall(r'data-expand="([^"]+)"', html)
        self.assertEqual(len(keys), 2)
        self.assertEqual(len(set(keys)), 2)


class AutoExpandTest(unittest.TestCase):
    def test_needs_you_text_is_an_auto_expander_with_a_stable_key(self):
        n = {"kind": "question", "task": "t", "ref": "queue 14:52", "text": LONG, "open": True, "answer": None}
        a, b = views.need_item(n), views.need_item(dict(n))
        m = re.search(r'<p class="need-text" data-expand="(x[0-9a-f]{12})" data-expand-auto>', a)
        self.assertTrue(m)
        self.assertIn(m.group(0), b)  # the same need keeps its key across refreshes
        self.assertNotIn("tabindex", a)  # app.js adds it only when the text is really cut

    def test_static_assets_open_rows_and_keep_them_open(self):
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            js = f.read()
        self.assertIn("keepOpen(cur, function () { cur.innerHTML = fresh.innerHTML; })", js)
        self.assertIn('!a.matches("[data-expand]")', js)  # an opened, focused row does not stop the live refresh
        # a region is compared with the server's last copy, so an opened row or an armed clamp does not re-render it
        self.assertIn("last !== fresh.innerHTML", js)
        self.assertIn("cur.__server = fresh.innerHTML;", js)
        self.assertIn('ev.key !== "Enter" && ev.key !== " "', js)
        with open(os.path.join(HERE, "..", "app", "static", "style.css")) as f:
            css = f.read()
        for rule in (".ev-more[hidden] { display: none; }", ".ev.is-open > .ev-detail { visibility: hidden; }",
                     ".need-text.is-open {", ".log-text.is-open {"):
            self.assertIn(rule, css)


class NotifyDoneTest(unittest.TestCase):
    def kinds(self, line, words=(TASK, "ow-ledger-plan")):
        evs = data.task_timeline(TASK, list(words), [], {}, "- " + line, now=NOW)
        return [(x["kind"], x["label"]) for x in evs]

    def test_another_workers_done_that_names_this_task_is_a_manager_note(self):
        self.assertEqual(self.kinds(LINE_1538), [("note", "manager note")])

    def test_this_workers_done_is_done(self):
        for line in ("2026-10-23 16:30 ow-ledger-plan DONE and removed: verified",
                     "2026-10-23 16:30 ow-ledger-plan sent DONE (items 1-3)",
                     "2026-10-23 16:30 worker ow-ledger-plan (e4cc9f56) DONE",
                     "2026-10-23 16:30 DONE ow-ledger-plan: all items"):
            self.assertEqual(self.kinds(line), [("done", "done")], line)

    def test_done_names_reads_only_the_words_before_each_done(self):
        about = lambda t: "ow-ledger-plan" in t
        self.assertFalse(data.done_names("GO relayed to ow-ledger-plan with ownership: edits after ow-bin-capacity DONE",
                                         about))
        self.assertTrue(data.done_names("ow-bin-capacity DONE and removed, ow-ledger-plan DONE too", about))


if __name__ == "__main__":
    unittest.main()
