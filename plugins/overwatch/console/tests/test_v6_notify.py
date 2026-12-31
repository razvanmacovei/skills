"""v6 notifications (transitions between two snapshots, never for the state the page loaded with; only a new need
that reaches the owner), the tab icon's pool colour (red needs you, green running, grey idle). The "since your last visit" card was removed again.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import importlib
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import data  # noqa: E402
import views  # noqa: E402

TODAY = datetime.date.today().isoformat()
PROJECTS = """# Projects

## Active

- alpha | first | s | #repo shop-ui
- beta | second | s | #repo shop-ui

## Parked by the owner

## Done (move rows here, newest first)

- 2026-10-01 09:00 old | long ago | s | #repo x
"""
LEDGER = """# Ledger

## Manager

- session: overwatch, id e420e1b0

## Roster

| project | worker | status | journal |
| --- | --- | --- | --- |
| alpha | alpha | active | journals/alpha.md |

## Decision queue

{queue}

## Notify log

{notes}
"""
JOURNAL = """# alpha journal
## State
- shop-ui PR #1500 open
{ready}
"""
MANAGER_SID = "e420e1b0-4fa0-4d1d-96f1-e427d8d95496"


class Fixture(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        os.makedirs(os.path.join(self.dir, "prompts"))
        self.write("projects.md", PROJECTS)
        self.ledger()
        self.write("journals/alpha.md", JOURNAL.format(ready=""))
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        self.pr = {"state": "OPEN", "title": "a change", "url": "https://github.com/example/shop-ui/pull/1500"}
        self.manager = {"name": "overwatch", "kind": "interactive", "status": "busy", "sessionId": MANAGER_SID, "startedAt": 1}
        self.workers = []
        self.bridge_up = True

        def fake(path, body=None, timeout=60):
            if not self.bridge_up:
                raise self.server.BridgeDown("down")
            if path.startswith("/agents"):
                return {"sessions": ([self.manager] if self.manager else []) + self.workers}
            if path == "/repos":
                return {"repos": [{"name": "shop-ui", "path": "/x/shop-ui"}]}
            if path == "/capacity":
                return {"text": ""}
            if path.startswith("/prs"):
                return {"prs": {"shop-ui:1500": dict(self.pr)}}
            return {}
        self.server.bridge = fake
        self.server.bridge_cached = lambda path, timeout=60: fake(path)

    def tearDown(self):
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def write(self, name, text):
        with open(os.path.join(self.dir, name), "w") as f:
            f.write(text)

    def ledger(self, queue="", notes=""):
        self.write("ledger.md", LEDGER.format(queue=queue, notes=notes))

    def snap(self):
        return data.notify_snapshot(self.server.gather())

    def worker(self, status="busy"):
        self.workers = [{"name": "alpha", "id": "aaaa1111", "sessionId": "aaaa1111-0", "kind": "background",
                         "status": status, "startedAt": 1, "cwd": "/work/shop-ui"}]


class TransitionTest(Fixture):
    def test_nothing_on_the_state_the_page_loaded_with(self):
        self.ledger(queue="- 09:00 | alpha | which way?")
        s = self.snap()
        self.assertTrue(s["needs"])  # a question is open already ...
        self.assertEqual(data.transitions(None, s), [])  # ... and is not announced
        self.assertEqual(data.transitions(s, self.snap()), [])  # nor again when nothing changed

    def test_a_new_need_once(self):
        a = self.snap()
        self.ledger(queue="- 10:00 | alpha | which way?")
        b = self.snap()
        ev = data.transitions(a, b)
        self.assertEqual([(x["title"], x["url"]) for x in ev], [("Need you: alpha", "/task/alpha")])
        self.assertIn("which way?", ev[0]["body"])
        self.assertEqual(data.transitions(b, self.snap()), [])

    def test_a_waiting_worker_is_no_notification(self):
        # A waiting worker goes to the manager first; the owner is notified only for what the
        # manager puts to them (a queue line, a PR approval)
        self.worker("busy")
        a = self.snap()
        self.worker("waiting")
        b = self.snap()
        self.assertEqual(data.transitions(a, b), [])
        self.assertNotIn("worker alpha", b["needs"])

    def test_a_new_approval_once(self):
        self.write("journals/alpha.md", "# alpha journal\n")
        a = self.snap()
        self.write("journals/alpha.md", JOURNAL.format(ready=""))  # an open PR without the merge-dev grant
        ev = data.transitions(a, self.snap())
        self.assertEqual([(x["key"], x["title"], x["body"]) for x in ev],
                         [("need:shop-ui PR #1500", "Need you: alpha", "Approve")])
        self.assertEqual(data.transitions(self.snap(), self.snap()), [])

    def test_done_is_silent(self):
        a = self.snap()
        self.write("projects.md", PROJECTS.replace("- beta | second | s | #repo shop-ui\n", "").replace(
            "## Done (move rows here, newest first)\n", "## Done (move rows here, newest first)\n\n- {} 10:00 beta | second | s | #repo shop-ui".format(TODAY)))
        b = self.snap()
        self.assertEqual(b["tasks"]["beta"], "done")
        self.assertEqual(data.transitions(a, b), [])

    def test_pr_ready_and_merged_are_silent(self):
        a = self.snap()
        self.write("journals/alpha.md", JOURNAL.format(ready="- 10:30 PR-READY alpha shop-ui PR #1500"))
        self.ledger(notes="- {} 10:31 PR-READY alpha https://github.com/example/shop-ui/pull/1500".format(TODAY))
        b = self.snap()
        self.assertEqual(data.transitions(a, b), [])
        self.pr["state"] = "MERGED"
        c = self.snap()
        self.assertEqual(data.transitions(b, c), [])

    def test_manager_stopped_is_silent(self):
        a = self.snap()
        self.manager = None
        self.assertEqual(data.transitions(a, self.snap()), [])

    def test_server_baseline_from_the_page(self):
        page = self.server.dashboard_page({})
        sid = page.split('data-snap="', 1)[1].split('"', 1)[0]
        self.assertEqual(self.server.notify_state({"since": [sid]})["events"], [])
        self.assertEqual(self.server.notify_state({"since": ["unknown"]})["events"], [])
        self.ledger(queue="- 10:00 | beta | ok?")
        got = self.server.notify_state({"since": [sid]})
        self.assertEqual([x["title"] for x in got["events"]], ["Need you: beta"])
        self.assertEqual(self.server.notify_state({"since": [got["id"]]})["events"], [])
        json.dumps(got)


class PoolTest(Fixture):
    def test_three_colours(self):
        self.write("journals/alpha.md", "# alpha journal\n")  # no open PR: an unapproved PR is itself a need
        self.assertEqual(self.snap()["pool"], "idle")
        self.worker("busy")
        self.assertEqual(self.snap()["pool"], "running")
        self.ledger(queue="- 10:00 | beta | ok?")
        self.assertEqual(self.snap()["pool"], "needs")  # red wins over green
        page = self.server.tasks_page({})
        self.assertIn('data-pool="needs"', page)
        self.assertNotIn("data-bell", page)  # the switch moved to Settings > Notifications
        self.assertIn("data-bell", self.server.settings_page({}))
        self.assertNotIn("requestPermission", page)  # nothing asks on load: app.js asks on the switch click

    def test_the_canvas_icon_and_bell_live_in_app_js(self):
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            js = f.read()
        self.assertIn('needs: "#e5484d", running: "#30b453", idle: "#8e8e93"', js)
        bell = js.split("bell.addEventListener(\"click\"", 1)
        self.assertEqual(len(bell), 2)
        self.assertNotIn("requestPermission", bell[0])  # only inside the click handler


if __name__ == "__main__":
    unittest.main()
