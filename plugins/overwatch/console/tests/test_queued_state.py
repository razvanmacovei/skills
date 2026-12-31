"""An Active row the manager cannot staff yet reads queued, not starting: the manager appends
"(queued: after <KEY or row>, <why>)" to the row, and the homepage, the Tasks list and the task page say queued, why,
and the row or card it waits for. Starting stays for a taken idea the manager is getting going. Fixture follows the
the case: APP-346 and APP-348 staffed from the 12:04 inbox, APP-347 queued behind APP-346 (same repo), APP-349
queued behind APP-346 and APP-348; all four rows came from today's inbox, which alone used to make them "starting".
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, HERE)
import data  # noqa: E402
import test_task_page  # noqa: E402

SCOPE = "job zone placement scope resolver APP-346"
CARTCAP = "api cart capacity and size price fields APP-348"
GUESTORDERS = "job guestorders by shop by id APP-347"
READINESS = "zone readiness endpoint and badge APP-349"
FRESH = "fresh idea row"
WHY_347 = "same repo shop-jobs and the card depends on the resolver"
ROWS = """- {scope} | add a PlacementScope resolver | APP-346 | #repo shop-jobs #tracker APP-346
- {guestorders} | group guestorders of one shop; depends on APP-346 (same repo, staff after it merges) | APP-347 | #repo shop-jobs #tracker APP-347 (queued: after APP-346, {why})
- {cartcap} | size price fields | APP-348 | #repo shop-api #tracker APP-348
- {readiness} | readiness endpoint; depends on APP-346 and APP-348 | APP-349 | #repo shop-ui (queued: after APP-346 and APP-348, same repo as 346 and the card depends on the resolver and the typed price fields)
- {fresh} | g | inbox | #repo y
""".format(scope=SCOPE, guestorders=GUESTORDERS, cartcap=CARTCAP, readiness=READINESS, fresh=FRESH, why=WHY_347)


class NoteTest(unittest.TestCase):
    def test_the_managers_note_reads_after_and_why(self):
        p = data.parse_row([l for l in ROWS.split("\n") if l.startswith("- " + GUESTORDERS)][0])
        self.assertEqual(data.queued_note(p), {"after": "APP-346", "why": WHY_347})
        p = data.parse_row([l for l in ROWS.split("\n") if l.startswith("- " + READINESS)][0])
        self.assertEqual(data.queued_note(p)["after"], "APP-346 and APP-348")
        self.assertEqual(data.queued_line({"after": "APP-346", "why": "busy"}), "after APP-346 · busy")

    def test_a_note_without_after_or_why(self):
        self.assertEqual(data.queued_note(data.parse_row("- t | g | s | #repo x (Queued: repo busy)")),
                         {"after": "", "why": "repo busy"})
        self.assertEqual(data.queued_note(data.parse_row("- t | g | s | #repo x (queued: after other row)")),
                         {"after": "other row", "why": ""})
        self.assertIsNone(data.queued_note(data.parse_row("- t | g | s | #repo x (worker t, added 09:00)")))
        self.assertEqual(data.queued_line({"after": "", "why": "repo busy"}), "repo busy")

    def test_waits_name_the_row_whose_own_card_it_is(self):
        rows = {l[2:].split(" | ")[0]: data.parse_row(l) for l in ROWS.split("\n") if l}
        # the APP-347 row mentions APP-346 in its goal; the row that owns APP-346 is the scope resolver
        self.assertEqual(data.queued_waits("APP-346 and APP-348", rows),
                         [{"label": "APP-346", "task": SCOPE, "key": "APP-346"},
                          {"label": "APP-348", "task": CARTCAP, "key": "APP-348"}])
        self.assertEqual(data.queued_waits("APP-999", rows), [{"label": "APP-999", "task": "", "key": "APP-999"}])
        self.assertEqual(data.queued_waits("Fresh Idea Row", rows), [{"label": "Fresh Idea Row", "task": FRESH, "key": ""}])
        self.assertEqual(data.queued_waits("", rows), [])


class QueuedStateTest(unittest.TestCase):
    """End to end through gather(): projects.md rows, today's taken inbox lines, the ledger Roster."""

    def setUp(self):
        test_task_page.TaskPageTest.setUp(self)
        path = os.path.join(self.dir, "projects.md")
        with open(path) as f:
            text = f.read()
        with open(path, "w") as f:
            f.write(text.replace("## Active\n\n", "## Active\n\n" + ROWS))
        now = datetime.datetime.now()
        day, at = now.strftime("%Y-%m-%d"), (now - datetime.timedelta(minutes=5)).strftime("%H:%M")
        with open(os.path.join(self.dir, "inbox.md"), "w") as f:
            f.write("# Inbox\n\n## Lines\n" + "".join(
                "- {} {} | idea {} | status: new | status: taken {}, task: {}\n".format(day, at, i, at, t)
                for i, t in enumerate((SCOPE, GUESTORDERS, CARTCAP, READINESS, FRESH))))
        # a Roster line that alone would say "preparing": the note still wins
        ledger = os.path.join(self.dir, "ledger.md")
        with open(ledger) as f:
            text = f.read()
        with open(ledger, "w") as f:
            f.write(text.replace("| prep task |", "| {} | g | 1 | APP-347 | prompt written 12:05, spawn next | none | opus | none |\n"
                                                  "| prep task |".format(GUESTORDERS)))

    def tearDown(self):
        test_task_page.TaskPageTest.tearDown(self)

    def row(self, html, name):
        m = re.search(r'<li class="tl-row s-([a-z]+)"><a class="tl-main" href="[^"]*">(?:(?!</li>).)*?'
                      r'<span class="tl-name">{}</span>(?:(?!</li>).)*</li>'.format(re.escape(name)), html, re.S)
        self.assertIsNotNone(m, name)
        return m

    def test_gather_says_queued_with_why_and_what_it_waits_for(self):
        info = self.server.gather()["task_info"]
        q = info[GUESTORDERS]
        self.assertEqual((q["state"], q["start"]), ("queued", ""))
        self.assertEqual((q["queued"]["after"], q["queued"]["why"]), ("APP-346", WHY_347))
        self.assertEqual(q["queued"]["waits"], [{"label": "APP-346", "task": SCOPE, "key": "APP-346",
                                                 "state": info[SCOPE]["state"]}])
        self.assertEqual(info[READINESS]["state"], "queued")
        self.assertEqual([w["task"] for w in info[READINESS]["queued"]["waits"]], [SCOPE, CARTCAP])
        # rows the manager took today without a note are still being started
        for t in (SCOPE, CARTCAP, FRESH):
            self.assertEqual((info[t]["state"], info[t]["start"], info[t]["queued"]), ("starting", "preparing", None), t)

    def test_a_live_worker_wins_over_the_note(self):
        self.session["name"] = data.worker_name(GUESTORDERS)
        info = self.server.gather()["task_info"][GUESTORDERS]
        self.assertEqual((info["state"], info["queued"]), ("running", None))

    def test_tasks_list_row_reads_queued_with_the_reason(self):
        html = self.server.tasks_page({})
        row = self.row(html, GUESTORDERS)
        self.assertEqual(row.group(1), "queued")
        self.assertIn(">after APP-346 · {}</span>".format(WHY_347), row.group(0))
        self.assertIn('<span class="tl-state">queued</span>', row.group(0))
        self.assertIn("dot-idle", row.group(0))
        queued = self.server.tasks_page({"f": ["queued"]}).split('data-live="tasks"')[1]
        names = re.findall(r'<span class="tl-name">([^<]+)</span>', queued)
        self.assertEqual(sorted(names), sorted([GUESTORDERS, READINESS]))

    def test_dashboard_lists_it_as_queued_with_the_reason(self):
        running = self.server.dashboard_page({}).split('data-live="running"')[1]
        row = self.row(running, READINESS)
        self.assertEqual(row.group(1), "queued")
        self.assertIn("after APP-346 and APP-348 · same repo as 346", row.group(0))
        self.assertIn(' title="after APP-346 and APP-348 · same repo as 346', row.group(0))  # the line clips; hover reads it all
        self.assertEqual(self.row(running, FRESH).group(1), "starting")

    def test_task_page_says_queued_why_and_links_what_it_waits_for(self):
        html = self.server.task_page({}, data.slug(GUESTORDERS)).split("<main")[1]
        self.assertIn('<span class="state s-queued"><span class="dot dot-idle" aria-hidden="true"></span>queued</span>', html)
        self.assertIn("after APP-346", html.split('class="facts"')[1].split("</p>")[0])
        self.assertNotIn("Waiting to start", html)
        card = html.split("queued-card")[1].split("</div>")[0]
        self.assertIn("<b>Queued</b> · after ", card)
        self.assertIn('<a href="{}">{}</a>'.format(self.server.views.task_href(SCOPE), SCOPE), card)
        self.assertIn("https://tracker.example.com/browse/APP-346", card)
        self.assertIn('<p class="queued-why">{}</p>'.format(WHY_347), card)

    def test_a_row_without_the_note_still_reads_starting(self):
        html = self.server.task_page({}, data.slug(FRESH)).split("<main")[1]
        self.assertIn('<span class="state s-starting">', html)
        self.assertIn("Waiting to start", html)
        self.assertNotIn("queued-card", html)


if __name__ == "__main__":
    unittest.main()
