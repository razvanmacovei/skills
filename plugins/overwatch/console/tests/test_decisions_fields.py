"""Decision queue fields from the 2026-10-28 review: a queue line may also end with " | task: <row it blocks>" and
" | recommend: <option>"; both are peeled like options/details (the key still hashes "<project>|<text>", the same
literal as the skill's tests/bin/test_pass.sh). The Decisions page shows "blocks: <row link>", how long ago the
manager asked, and marks the recommended option. A text starting with "Done?" is a Done confirmation: a check mark
and a one-click Done button, answered through the same /answers/save post.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import importlib
import os
import shutil
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, HERE)
import data  # noqa: E402

MERGE = "3c4c65"  # sha1("p|Merge now?")[:6], as in test_decisions_block.py and test_pass.sh
LEDGER = """# Ledger
## Manager
- session: overwatch, id e420e1b0

## Decision queue

- 16:50 | side task | Merge now? | options: yes; no | task: other task | recommend: yes | details: CI green
- 16:55 | APP-1 | Done? APP-1 merged and live on dev | task: side task | details: https://example.invalid/browse/APP-1
- 16:58 | side task | Pick one | options: A; B | recommend: C | task: no such row

## Notify log
"""
PROJECTS = """# Projects

## Active

- side task | the side goal | inbox 09:00 | #repo shop-ui
- other task | the other goal | inbox 09:00 | #repo shop-ui

## Parked by the owner

## Done (move rows here, newest first)
"""


class Peel(unittest.TestCase):
    def test_task_and_recommend_are_peeled_and_keep_the_hash(self):
        q = data.decision_queue("- 16:50 | p | Merge now? | options: yes; no | task: row a | recommend: yes")[0]
        self.assertEqual((q["text"], q["options"], q["task"], q["recommend"], q["done"]),
                         ("Merge now?", ["yes", "no"], "row a", "yes", False))
        self.assertEqual(q["key"], "16:50 #" + MERGE)
        q = data.decision_queue("- 16:50 | p | Merge now? | recommend: no | details: d | task: t | options: yes; no")[0]
        self.assertEqual((q["key"], q["recommend"], q["task"], q["details"]), ("16:50 #" + MERGE, "no", "t", "d"))

    def test_a_recommendation_outside_the_options_is_ignored(self):
        q = data.decision_queue("- 16:50 | p | Merge now? | options: yes; no | recommend: maybe")[0]
        self.assertEqual(q["recommend"], "")

    def test_a_semicolon_inside_parentheses_does_not_split_an_option(self):
        # the manager's 20:17 line: option A carried an aside with a ";" and showed as two buttons
        line = ("- 20:17 | APP-408 | which fix? | options: A declare it outside the document (no drift; nothing else "
                "treats it as a disk); B record it as a row [x; y] | recommend: A")
        q = data.decision_queue(line)[0]
        self.assertEqual(q["options"], ["A declare it outside the document (no drift; nothing else treats it as a disk)",
                                        "B record it as a row [x; y]"])
        self.assertEqual(data.split_options("a; (b; c); ; d"), ["a", "(b; c)", "d"])
        self.assertEqual(data.split_options(""), [])

    def test_a_recommendation_may_name_the_option_by_its_label_or_its_start(self):
        opts = ["A declare it outside", "B record it as a row", "Other"]
        self.assertEqual(data.match_recommend("A", opts), opts[0])  # the letter alone
        self.assertEqual(data.match_recommend("b", opts), opts[1])  # case apart
        self.assertEqual(data.match_recommend("B record", opts), opts[1])  # the start of the text
        self.assertEqual(data.match_recommend("other", opts), "Other")
        self.assertEqual(data.match_recommend("C", opts), "")
        self.assertEqual(data.match_recommend("", opts), "")
        self.assertEqual(data.match_recommend("2", ["2 tables", "3 tables"]), "2 tables")  # a label that is a number
        q = data.decision_queue("- 20:17 | p | which? | options: A declare it; B record it | recommend: A")[0]
        self.assertEqual(q["recommend"], "A declare it")

    def test_done_lines(self):
        self.assertTrue(data.decision_queue("- 16:50 | p | Done? APP-1 live")[0]["done"])
        self.assertFalse(data.decision_queue("- 16:50 | p | Is it Done? yes")[0]["done"])
        self.assertFalse(data.decision_queue("- 16:50 | p | Done?no space")[0]["done"])

    def test_ago_words(self):
        now = datetime.datetime(2026, 10, 28, 17, 10)
        self.assertEqual(data.minutes_since("16:50", now), 20)
        self.assertEqual(data.minutes_since("23:50", now), 1040)  # yesterday's stamp
        self.assertEqual([data.ago_words(m) for m in (0, 20, 60, 125, None)],
                         ["just now", "20 min ago", "1 h ago", "2 h 5 min ago", ""])


class Pages(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        self.write("projects.md", PROJECTS)
        self.write("ledger.md", LEDGER)
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        at = datetime.datetime.combine(datetime.date.today(), datetime.time(17, 10))
        self.server._clock = lambda: at.timestamp()
        self.sent = []

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": []}
            if path == "/capacity":
                return {"text": ""}
            if path == "/repos":
                return {"repos": []}
            if path.startswith("/prs"):
                return {"prs": {}}
            if path == "/send":
                self.sent.append(body)
            return {}
        self.server.bridge = fake
        self.keys = {x["time"]: x["key"] for x in data.decision_queue(data.sections(LEDGER)["Decision queue"])}

    def tearDown(self):
        for t in threading.enumerate():
            if t.name == "relay-to-manager":
                t.join(5)
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def write(self, name, text):
        with open(os.path.join(self.dir, name), "w") as f:
            f.write(text)

    def page(self, hhmm):
        html = self.server.dashboard_page({"dec": [self.keys[hhmm].rpartition("#")[2]]})
        block = html.split('data-live="needyou"')[1].split('data-live="running"')[0]
        return block.split('data-dec="{}"'.format(self.keys[hhmm].rpartition("#")[2]))[1].split("</li>")[0]

    def test_blocks_link_and_age(self):
        import views
        p = self.page("16:50")
        self.assertIn('<span class="need-blocks">blocks: <a href="{}">other task</a></span>'.format(
            views.task_href("other task")), p)
        self.assertIn('<span class="need-ago">(20 min ago)</span>', p)
        self.assertIn("asked by the manager", p)

    def test_the_need_lands_on_the_blocked_row(self):
        ctx = self.server.gather()
        q = next(n for n in ctx["needs"] if n["ref"] == "queue " + self.keys["16:50"])
        self.assertEqual((q["task"], q["blocks"], q["recommend"], q["ago"]), ("other task", "other task", "yes", 20))

    def test_unknown_blocked_row_is_text_not_a_link(self):
        p = self.page("16:58")
        self.assertIn('<span class="need-blocks">blocks: no such row</span>', p)
        self.assertNotIn("is-recommended", p)  # recommend: C is not an option

    def test_the_recommended_option_is_marked(self):
        p = self.page("16:50")
        yes = p.split('value="yes"')[1].split("</button>")[0]
        no = p.split('value="no"')[1].split("</button>")[0]
        self.assertIn('<span class="dec-rec">recommended</span>', yes)
        self.assertIn("is-recommended", p.split('value="yes"')[0].rsplit("<button", 1)[1])
        self.assertNotIn("is-recommended", p.split('value="no"')[0].rsplit("<button", 1)[1])
        self.assertNotIn("recommended", no)

    def test_done_line_has_no_kind_label_the_question_last_and_a_one_click_done(self):
        p = self.page("16:55")
        self.assertNotIn("k-doneq", p)  # The colour says the kind; the title is the row name
        self.assertIn('<p class="need-head"><a class="need-task" href="/task/side-task">side task</a>', p)
        self.assertIn('<p class="dec-p">merged and <strong>live on dev</strong></p>', p)
        self.assertRegex(p, r'<p class="dec-ask">Close <a class="tracker" href="https://tracker.example.com/browse/APP-1"[^>]*>APP-1</a>\?</p></div>')
        self.assertNotIn("Done? ", p)
        self.assertIn('name="option" value="Done"', p)
        self.assertIn("is-recommended", p.split('value="Done"')[0].rsplit("<button", 1)[1])
        # the Done? item's title is the row it closes: no "blocks: <same row>" line under it
        self.assertNotIn("need-blocks", p)

    def test_done_click_writes_the_answer_line_with_the_hash(self):
        loc = self.server.act_answer_save({"kind": ["answer"], "task": ["side task"], "ref": ["queue " + self.keys["16:55"]],
                                           "option": ["Done"], "back": ["/"]})
        self.assertIn("ok=", loc)
        with open(os.path.join(self.dir, "answers.md")) as f:
            lines = [l for l in f.read().split("\n") if l.startswith("- 20")]
        self.assertEqual(len(lines), 1)
        self.assertIn("| answer | side task | Done | re: queue {} | status: pending".format(self.keys["16:55"]), lines[0])
        for t in threading.enumerate():
            if t.name == "relay-to-manager":
                t.join(5)
        self.assertEqual(self.sent, [])  # no live manager in the fixture: the line waits for the next pass


if __name__ == "__main__":
    unittest.main()
