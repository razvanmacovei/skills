"""A Done task whose worker the manager stopped and removed keeps its whole page: the session is gone from
claude agents, so the page finds it by the row's "(worker <name> <id>, ...)" note or the Notify log's "retired worker
<name> (<id>); journal <file>" line, and its journal by the worker prompt's journals/<task slug>.md (the Roster is
empty). Fixture follows the case job export skips empty orders APP-194 (worker ow-job-export-skips-rows bbbb2222).
Reopen tells the manager, who staffs a successor that resumes from the journal.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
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
import data  # noqa: E402

TASK = "job export skips empty orders APP-194"
SLUG = "job-export-skips-empty-orders-app-194"
WORKER, WID = "ow-job-export-skips-rows", "bbbb2222"
PROJECTS = """# Projects

## Active

- running task | a worker runs it | inbox 09:00 | #repo shop-ui

## Parked by the owner

## Done (move rows here, newest first)

- {day} 11:27 job export skips empty orders APP-194 | PR #2001 merged into dev | inbox 10:34 | #repo shop-jobs #tracker APP-194{note}
"""
NOTE = " (worker ow-job-export-skips-rows bbbb2222, PR opened and merged by the manager, removed by the manager)"
LEDGER = """# Ledger
## Manager
- session: overwatch, id e420e1b0
## Roster

| project | goal | priority | source | status | grants | model | journal |
| --- | --- | --- | --- | --- | --- | --- | --- |

## Live sessions

| title | name | id | project | model | mode | started | last journal | last check | goal |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |

## Notify log
- {day} 10:35 spawned ow-job-export-skips-rows on job export skips empty orders APP-194 (claude-opus-5-6, repo shop-jobs)
- {day} 11:27 retired worker ow-job-export-skips-rows (bbbb2222); journal job-export-skips-empty-orders-app-194.md
"""
JOURNAL = """# job export skips empty orders APP-194 journal
updated: {day} 11:26 by ow-job-export-skips-rows
## Plan
- [x] 10:40 Read protocol and card
- [x] 11:16 PR #2001 opened by the manager
- [x] 11:25 merged into dev
## State
- DONE. PR https://github.com/example/shop-jobs/pull/2001 merged into dev as cccc3333
## Done
- 11:25 merged
## Proof
- shots in journals/shots-shop-jobs/secret-scan/
"""
RUNNING_JOURNAL = """# running task journal
updated: {day} 11:30 by running-task
## Plan
- [x] 11:00 read the code
- [ ] write the fix
- [ ] tests for both pages
- [ ] rebuild the container
"""


class RetiredTaskTest(unittest.TestCase):
    def setUp(self, note=NOTE):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        day = datetime.date.today().isoformat()
        for name, text in (("projects.md", PROJECTS.format(day=day, note=note)), ("ledger.md", LEDGER.format(day=day)),
                           ("journals/" + SLUG + ".md", JOURNAL.format(day=day)),
                           ("journals/running-task.md", RUNNING_JOURNAL.format(day=day))):
            with open(os.path.join(self.dir, name), "w") as f:
                f.write(text)
        os.makedirs(os.path.join(self.dir, "journals", "shots-shop-jobs", "secret-scan"))
        with open(os.path.join(self.dir, "journals", "shots-shop-jobs", "secret-scan", "gate-red.png"), "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n")
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        self.streams, self.sent = [], []
        live = [{"name": "running-task", "id": "aaaa1111", "sessionId": "aaaa1111-0", "kind": "background",
                 "status": "busy", "startedAt": 1, "cwd": "/x"},
                {"name": "overwatch", "id": "e420e1b0", "sessionId": "e420e1b0-0", "kind": "interactive", "status": "idle",
                 "startedAt": 1}]

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": live}  # the retired worker is in neither list
            if path.startswith("/stream"):
                self.streams.append(path)
                if WORKER in path or WID in path:
                    return {"events": [{"ts": day + " 11:26:58", "kind": "said", "text": "DONE, PR merged"}],
                            "last_activity": day + " 11:27:25"}
                return {"events": [], "last_activity": ""}
            if path.startswith("/facts"):
                return {"facts": {WID: {"model": "claude-opus-5-6", "first": day + " 10:35:51", "last_at": day + " 11:26:58",
                                        "tool_calls": 139, "subagents": 3, "turns": 24, "msgs_in": [], "msgs_out": [],
                                        "journal_writes": []}}}
            if path.startswith("/prs"):
                return {"prs": {"shop-jobs:2001": {"state": "MERGED", "title": "secret scan",
                                                          "url": "https://github.com/example/shop-jobs/pull/2001"}}}
            if path == "/send":
                self.sent.append(body)
                return {"ok": True, "to": body["to"]}
            return {"text": "", "repos": []}
        self.server.bridge = fake
        self.server.bridge_cached = lambda path, timeout=60: fake(path)

    def tearDown(self):
        for t in threading.enumerate():
            if t.name == "relay-to-manager":
                t.join(5)
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def page(self):
        return self.server.task_page({}, SLUG).split("<main")[1]

    def test_past_workers_from_the_row_and_the_notify_log(self):
        p = data.parse_row("- t | g | s | #repo x" + NOTE)
        self.assertEqual(data.past_workers(p, "", ()), [(WORKER, WID)])
        log = "- 11:27 retired worker {} ({}); journal {}.md\n- 11:08 retired worker other-one (e4f09998); journal other.md".format(
            WORKER, WID, SLUG)
        bare = data.parse_row("- t | g | s | #repo x")
        self.assertEqual(data.past_workers(bare, log, [SLUG + ".md"]), [(WORKER, WID)])
        self.assertEqual(data.past_workers(bare, log, []), [])  # another task's journal: not this task's worker

    def test_the_done_page_shows_the_removed_worker_its_console_prs_and_journal(self):
        html = self.page()
        self.assertNotIn("No worker yet", html)
        self.assertIn("{} {} · removed by the manager".format(WORKER, WID), html)
        self.assertIn("Opus 5.6", html)
        self.assertIn("<span class=\"num\">139</span> tool calls", html)
        # the console reads its transcript from disk (by id when known, else by name)
        self.assertTrue(any(WID in s or WORKER in s for s in self.streams), self.streams)
        self.assertIn('DONE, PR merged', html)  # its last words, rendered like a live console
        self.assertIn('href="https://github.com/example/shop-jobs/pull/2001"', html)
        self.assertIn('data-journal-open>journal</a>', html)
        self.assertIn("PR #2001 opened by the manager", html)  # the plan's steps on the timeline
        self.assertIn(">Reopen</button>", html)
        # its Screenshots stay too: the journal names its shots folder
        self.assertIn('<h2 id="shots-h">Screenshots', html)
        self.assertIn("shots-shop-jobs/secret-scan/gate-red.png", html)

    def test_reopen_moves_the_row_and_tells_the_manager(self):
        row = next(l for l in open(os.path.join(self.dir, "projects.md")).read().split("\n") if l.startswith("- ") and SLUG[:3] in l)
        loc = self.server.act_projects_move({"section": ["done"], "row": [row], "target": ["active"],
                                             "back": ["/task/" + SLUG]})
        for t in threading.enumerate():
            if t.name == "relay-to-manager":
                t.join(5)
        self.assertIn("Active", loc)
        ctx = self.server.gather()
        self.assertEqual(ctx["tasks"][TASK]["section"], "active")
        self.assertEqual(len(self.sent), 1)
        self.assertRegex(self.sent[0]["text"], r"^REOPEN \d\d:\d\d: {} \(moved back to Active from the UI; staff a successor "
                                               r"that resumes from journals/{}\.md\)$".format(TASK, SLUG))
        html = self.page()  # the history stays on the page
        self.assertIn("{} {} · removed by the manager".format(WORKER, WID), html)

    def test_a_done_move_does_not_tell_the_manager(self):
        row = "- running task | a worker runs it | inbox 09:00 | #repo shop-ui"
        self.server.act_projects_move({"section": ["active"], "row": [row], "target": ["done"], "back": ["/tasks"]})
        self.assertEqual(self.sent, [])

    def test_a_running_task_finds_its_journal_by_slug_and_shows_the_steps_to_come(self):
        html = self.server.task_page({}, "running-task").split("<main")[1]
        ahead = html.split('aria-label="Steps to come"')[1].split("</ol>")[0]
        self.assertIn("tests for both pages", ahead)
        self.assertIn("rebuild the container", ahead)
        self.assertIn("write the fix", html.split('class="ev k-step-now')[1].split("</li>")[0])


class StepsToComeTest(unittest.TestCase):
    """The timeline goes on after now with what is left: the journal Plan's unticked steps,
    then the ledger's next when it is not one of them; muted, no time, a hollow mark; the compact view shows them."""

    def setUp(self):
        RetiredTaskTest.setUp(self)
        with open(os.path.join(self.dir, "ledger.md")) as f:
            text = f.read()
        old = text[text.index("## Live sessions"):text.index("## Notify log")]
        # the generated table (bin/render-ledger.sh) carries the manager's now / next per worker
        self.write_live = lambda nxt: self._write("ledger.md", text.replace(old, (
            "## Live sessions\n\n| name | id | title | project | model | state | started | active | journal | progress | now "
            "| next | blocked-on | goal |\n" + "| --- " * 14 + "|\n| running-task | aaaa1111 | Running | running task | opus "
            "| busy | 09:00 | 11:30 | 11:30 1/4 | - | 11:30 working | {} | - | g |\n\n").format(nxt)))

    tearDown = RetiredTaskTest.tearDown

    def _write(self, name, text):
        with open(os.path.join(self.dir, name), "w") as f:
            f.write(text)

    def ahead(self):
        html = self.server.task_page({}, "running-task").split("<main")[1]
        return html.split('aria-label="Steps to come"')[1].split("</ol>")[0]

    def test_next_after_plan_rule(self):
        zones = {"now": {"text": "write the fix"}, "upcoming": [{"text": "tests for both pages"}, {"text": "rebuild the container"}]}
        self.assertEqual(data.next_after_plan("send DONE to the manager", zones), "send DONE to the manager")
        self.assertEqual(data.next_after_plan("11:40 Rebuild the  container", zones), "")  # already a step
        self.assertEqual(data.next_after_plan("tests", zones), "")  # contained in one
        self.assertEqual(data.next_after_plan("", zones), "")
        self.assertEqual(data.next_after_plan("none", zones), "")

    def test_the_ledger_next_follows_the_open_steps_with_a_hollow_mark(self):
        self.write_live("send DONE to the manager")
        ahead = self.ahead()
        rows = re.findall(r'<li class="ev k-step-next[^"]*".*?</li>', ahead, re.S)
        self.assertEqual([re.search(r'<span class="ev-label">(.*?)</span>', r).group(1) for r in rows],
                         ["tests for both pages", "rebuild the container", "send DONE to the manager"])
        last = rows[-1]
        self.assertIn("is-ledger-next", last)
        self.assertIn('<span class="step-n num"></span>', last)  # hollow, no number
        self.assertIn('<time class="num"></time>', last)  # no time

    def test_a_ledger_next_that_is_a_plan_step_is_not_repeated(self):
        self.write_live("rebuild the container")
        rows = re.findall(r'<li class="ev k-step-next[^"]*".*?</li>', self.ahead(), re.S)
        self.assertEqual(sum("rebuild the container" in r for r in rows), 1)
        self.assertNotIn("is-ledger-next", "".join(rows))

    def test_a_parked_task_shows_its_steps_to_come_without_show_all(self):
        with open(os.path.join(self.dir, "projects.md")) as f:
            text = f.read()
        row = "- running task | a worker runs it | inbox 09:00 | #repo shop-ui\n"
        self._write("projects.md", text.replace(row, "").replace("## Parked by the owner\n", "## Parked by the owner\n\n" + row))
        html = self.server.task_page({}, "running-task").split("<main")[1]
        self.assertIn('<ol class="timeline is-ahead" aria-label="Steps to come">', html)
        self.assertIn("tests for both pages", html.split('aria-label="Steps to come"')[1])


class RetiredFromNotifyLogOnlyTest(RetiredTaskTest):
    """The same page when the row carries no worker note: the Notify log's retired line names it."""

    def setUp(self):
        super().setUp(note="")

    def test_past_workers_from_the_row_and_the_notify_log(self):
        pass  # covered once above


if __name__ == "__main__":
    unittest.main()
