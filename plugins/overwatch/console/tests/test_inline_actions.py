"""Every action returns to the page it was clicked on with its confirmation (ok=) or its exact reason (err=), never a
bare page: the task page stays the task page (also when a move renames the task: a Done row carries its date, and the
time when the manager wrote it, in the name column), Tasks stays Tasks, Settings stays Settings; a form without a back
field returns to its Referer; an unexpected failure is answered on that page, never with an empty response; the
Settings Manager block is a live region. Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import http.client
import importlib
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import statefiles as sf  # noqa: E402

PROJECTS = """# Projects

## Active

- running task | a worker runs it | s | #repo overwatch-ui
- 10:18 legacy task | renamed by the old Reopen | s | #repo overwatch-ui

## Parked by the owner

- parked task | waits | s | #repo overwatch-ui

## Done (move rows here, newest first)

- 2026-10-24 10:18 timed task | done by the manager, with a time | s | #repo overwatch-ui
- 2026-10-23 plain task | done in the UI, date only | s | #repo overwatch-ui
"""
LEDGER = """# Ledger

## Manager

- session: overwatch, id e420e1b0

## Roster

| project | worker | status | journal |
| --- | --- | --- | --- |
"""
WORKER = {"name": "run-worker", "sessionId": "e4d1d52d-0000-0000", "id": "e4d1d52d", "kind": "background",
          "status": "busy", "state": "working", "startedAt": "1792789428316"}
MANAGER_STATUS = {"state": "not running", "tmux_session": "overwatch-manager", "strays": []}


class InlineActionsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        for name, text in {"projects.md": PROJECTS, "ledger.md": LEDGER}.items():
            with open(os.path.join(self.dir, name), "w") as f:
                f.write(text)
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        self.server.Handler.log_message = lambda *a: None
        self.calls, self.fail_bridge, self.manager = [], {}, dict(MANAGER_STATUS)

        def fake(path, body=None, timeout=60):
            self.calls.append((path, body))
            if path in self.fail_bridge:
                raise self.server.UserError(self.fail_bridge[path])
            if path.startswith("/agents"):
                return {"sessions": []}
            if path == "/repos":
                return {"repos": []}
            if path == "/capacity":
                return {"text": ""}
            if path.startswith("/facts"):
                return {"facts": {}}
            if path.startswith("/stream"):
                return {"events": []}
            if path == "/manager/status":
                return self.manager
            if path in ("/stop", "/rm"):
                return {"ok": True, "id": body["id"], "name": "run-worker"}
            if path == "/send":
                return {"ok": True, "to": body["to"]}
            if path == "/manager/remove-fork":
                return {"ok": True, "id": body["id"], "name": "overwatch (2)"}
            return {}
        self.server.bridge = fake
        self.server.bridge_cached = lambda path, timeout=60: fake(path)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), self.server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    # ------------------------------------------------------------ helpers

    def req(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        h = {"Host": "127.0.0.1", "Origin": "http://127.0.0.1:7316"}
        h.update(headers or {})
        conn.request(method, path, body=body, headers=h)
        res = conn.getresponse()
        out = (res.status, res.read().decode(), res.getheader("Location", ""), res.getheader("Content-Type", ""))
        conn.close()
        return out

    def post(self, path, fields, headers=None):
        h = {"Content-Type": "application/x-www-form-urlencoded"}
        h.update(headers or {})
        st, body, loc, _ = self.req("POST", path, urlencode(fields, doseq=True), h)
        return st, loc

    def rows(self, section):
        return sf.parse_projects(sf.read_lines(os.path.join(self.dir, "projects.md")))[section]["rows"]

    def row(self, section, name):
        return next(r for r in self.rows(section) if name in r)

    def lands(self, loc, page, ok=None, err=None):
        """The redirect names the page and its note, and that page renders with the note inline."""
        u = urlparse(loc)
        q = parse_qs(u.query)
        self.assertEqual(u.path, page, loc)
        if ok is not None:
            self.assertEqual(q.get("ok"), [ok], loc)
        if err is not None:
            self.assertIn(err, q.get("err", [""])[0], loc)
        st, body, _, _ = self.req("GET", loc)
        self.assertEqual(st, 200, loc)
        self.assertNotIn("No task called", body)
        if ok is not None:
            self.assertIn('<div class="toast" role="status">{}</div>'.format(ok), body)
        if err is not None:
            self.assertIn('<div class="notice glass" role="alert">', body)
        return body

    # ------------------------------------------------------------ the row moves on the task page

    def test_reopen_a_row_the_manager_dated_with_a_time_keeps_the_task_and_its_page(self):
        row = self.row("done", "timed task")
        st, loc = self.post("/projects/move", {"section": "done", "row": row, "target": "active", "back": "/task/timed-task"})
        self.assertEqual(st, 303)
        self.assertIn("- timed task | done by the manager, with a time | s | #repo overwatch-ui", self.rows("active"))
        body = self.lands(loc, "/task/timed-task", ok="Active, telling the manager")  # Reopen / Activate tell the manager (2026-10-26)
        self.assertIn(">timed task</h1>", body)
        self.assertIn(">Done</button>", body)  # the action bar follows the move: Done instead of Reopen
        self.assertNotIn(">Reopen</button>", body)

    def test_done_then_reopen_round_trips_on_the_same_page(self):
        row = self.row("active", "running task")
        st, loc = self.post("/projects/move", {"section": "active", "row": row, "target": "done", "back": "/task/running-task"})
        body = self.lands(loc, "/task/running-task", ok="Done")
        self.assertIn(">Reopen</button>", body)
        row = self.row("done", "running task")
        st, loc = self.post("/projects/move", {"section": "done", "row": row, "target": "active", "back": "/task/running-task"})
        self.lands(loc, "/task/running-task", ok="Active, telling the manager")  # Reopen / Activate tell the manager (2026-10-26)
        self.assertIn("- running task | a worker runs it | s | #repo overwatch-ui", self.rows("active"))

    def test_a_move_that_renames_the_task_follows_it_to_its_new_page(self):
        # a row left as "10:18 legacy task" by the old Reopen: Done dates it and the name loses the time again
        row = self.row("active", "legacy task")
        st, loc = self.post("/projects/move", {"section": "active", "row": row, "target": "done",
                                               "back": "/task/10-18-legacy-task?w=x"})
        self.assertEqual(urlparse(loc).query.split("&")[0], "w=x")  # the page's own query is kept
        self.lands(loc, "/task/legacy-task", ok="Done")

    def test_park_activate_and_flag_stay_on_the_task_page(self):
        st, loc = self.post("/projects/move", {"section": "parked", "row": self.row("parked", "parked task"),
                                               "target": "active", "back": "/task/parked-task"})
        self.lands(loc, "/task/parked-task", ok="Active, telling the manager")  # Reopen / Activate tell the manager (2026-10-26)
        st, loc = self.post("/projects/move", {"section": "active", "row": self.row("active", "parked task"),
                                               "target": "parked", "back": "/task/parked-task"})
        self.lands(loc, "/task/parked-task", ok="Parked")
        st, loc = self.post("/projects/flag", {"section": "parked", "row": self.row("parked", "parked task"),
                                               "note": "look again", "back": "/task/parked-task"})
        self.lands(loc, "/task/parked-task", ok="Flag added")

    def test_a_stale_row_says_why_on_the_same_page(self):
        st, loc = self.post("/projects/move", {"section": "active", "row": "- gone | x | s |", "target": "done",
                                               "back": "/task/running-task"})
        self.lands(loc, "/task/running-task", err="no longer in the section")

    def test_launch_again_on_a_timed_done_row_lands_on_the_task(self):
        st, loc = self.post("/task/launch", {"task": "timed task", "section": "done", "row": self.row("done", "timed task"),
                                             "worker": "timed-w", "repo": "overwatch-ui", "prompt": "p", "model": "claude-opus-5-6"})
        self.assertEqual(st, 303)
        self.lands(loc, "/task/timed-task", ok="Started timed-w")
        self.assertTrue(any(p == "/launch" for p, _ in self.calls))

    def test_delete_leaves_the_task_page_for_tasks_and_stays_on_tasks(self):
        st, loc = self.post("/projects/delete", {"section": "parked", "row": self.row("parked", "parked task"),
                                                 "back": "/task/parked-task"})
        self.lands(loc, "/tasks", ok="Task deleted")
        st, loc = self.post("/projects/delete", {"section": "done", "row": self.row("done", "plain task"),
                                                 "back": "/tasks?f=done"})
        self.assertTrue(loc.startswith("/tasks?f=done&"), loc)
        self.lands(loc, "/tasks", ok="Task deleted")

    # ------------------------------------------------------------ the worker, the manager, ticket

    def test_stop_and_remove_stay_where_they_were_clicked(self):
        st, loc = self.post("/session/stop", {"id": "e4d1d52d", "back": "/task/running-task"})
        self.lands(loc, "/task/running-task", ok="Stopped run-worker")
        st, loc = self.post("/session/rm", {"id": "e4d1d52d", "back": "/tasks"})
        self.lands(loc, "/tasks", ok="Removed run-worker")

    def test_a_refused_stop_says_the_bridge_reason_on_the_same_page(self):
        self.fail_bridge["/stop"] = "id must be the 8-hex short id or the full session id"
        st, loc = self.post("/session/stop", {"id": "zz", "back": "/task/running-task"})
        self.lands(loc, "/task/running-task", err="8-hex short id")

    def test_bridge_down_is_said_on_the_same_page(self):
        def down(path, body=None, timeout=60):
            raise self.server.BridgeDown("connection refused")
        self.server.bridge = down
        st, loc = self.post("/session/stop", {"id": "e4d1d52d", "back": "/task/running-task"})
        self.assertEqual(urlparse(loc).path, "/task/running-task")
        self.assertIn("run ow up", parse_qs(urlparse(loc).query)["err"][0])

    def test_write_to_the_manager_and_its_empty_error_stay_on_the_task_page(self):
        st, loc = self.post("/answers/save", {"kind": "answer", "task": "running task", "ref": "-", "text": "go on",
                                              "back": "/task/running-task"})
        self.lands(loc, "/task/running-task", ok="Sent")
        with open(os.path.join(self.dir, "answers.md")) as f:
            self.assertIn("| running task | go on |", f.read())
        st, loc = self.post("/answers/save", {"kind": "answer", "task": "running task", "ref": "-", "text": "",
                                              "back": "/task/running-task"})
        self.lands(loc, "/task/running-task", err="empty")

    def test_console_message_stays_on_the_task_page(self):
        st, loc = self.post("/session/send", {"to": "run-worker", "text": "hi", "back": "/task/running-task"})
        self.lands(loc, "/task/running-task", ok="Delivered to run-worker")

    def test_manager_actions_return_to_settings_with_the_note_or_the_reason(self):
        self.manager = dict(MANAGER_STATUS, state="booting")
        st, loc = self.post("/manager/start", {"back": "/settings"})
        self.lands(loc, "/settings", ok="Manager started")
        st, loc = self.post("/manager/stop", {"back": "/settings", "force": "1"})
        self.lands(loc, "/settings", ok="Manager stopped")
        st, loc = self.post("/manager/remove-fork", {"back": "/settings", "id": "e49d5988"})
        self.lands(loc, "/settings", ok="Removed the stray fork overwatch (2) e49d5988")
        self.fail_bridge["/manager/start"] = "a manager is live or booting"
        st, loc = self.post("/manager/start", {"back": "/settings"})
        self.lands(loc, "/settings", err="a manager is live or booting")

    # ------------------------------------------------------------ where "back" comes from

    def test_a_form_without_back_returns_to_its_referer(self):
        ref = {"Referer": "http://127.0.0.1:7316/task/running-task?w=run-worker"}
        st, loc = self.post("/session/stop", {"id": "e4d1d52d"}, ref)
        self.assertEqual(loc, "/task/running-task?w=run-worker&ok=Stopped+run-worker")
        st, loc = self.post("/projects/move", {"section": "active", "row": "- gone |", "target": "done"}, ref)
        self.assertTrue(loc.startswith("/task/running-task?w=run-worker&err="), loc)

    def test_back_resolution_refuses_anything_off_this_site(self):
        sb, rb = self.server.safe_back, self.server.referer_back
        self.assertEqual(sb("//evil.example/x", "/tasks"), "/tasks")
        self.assertEqual(sb("/\\evil.example", "/tasks"), "/tasks")
        self.assertEqual(sb("https://evil.example/", "/tasks"), "/tasks")
        self.assertEqual(sb("", "/tasks"), "/tasks")
        self.assertEqual(sb("/task/x?w=1", "/tasks"), "/task/x?w=1")
        self.assertEqual(rb("http://evil.example/task/x"), "")
        self.assertEqual(rb("https://127.0.0.1:7316/task/x"), "")
        self.assertEqual(rb("http://127.0.0.1:7316//evil.example"), "")
        self.assertEqual(rb(""), "")
        self.assertEqual(rb("http://localhost:7316/settings"), "/settings")
        self.assertEqual(rb("http://127.0.0.1:7316/tasks?f=done"), "/tasks?f=done")
        # without JavaScript the address still carries the last note: never shown twice
        self.assertEqual(rb("http://127.0.0.1:7316/task/x?w=k&ok=Done&err=old"), "/task/x?w=k")
        self.assertEqual(rb("http://127.0.0.1:7316/task/x?ok=Done"), "/task/x")
        # a foreign Referer on a form without back falls to the handler's default, not to that site
        st, loc = self.post("/session/stop", {"id": "e4d1d52d"}, {"Referer": "http://evil.example/x"})
        self.assertTrue(loc.startswith("/tasks?ok="), loc)

    def test_moved_back_only_rewrites_the_moved_tasks_own_page(self):
        mb = self.server.moved_back
        old, new = "- 10:18 a | g | s |", "- 2026-10-24 10:18 a | g | s |"
        self.assertEqual(mb("/task/10-18-a", old, new), "/task/a")
        self.assertEqual(mb("/task/10-18-a?w=k", old, new), "/task/a?w=k")
        self.assertEqual(mb("/tasks?f=done", old, new), "/tasks?f=done")
        self.assertEqual(mb("/task/other", old, new), "/task/other")
        self.assertEqual(mb("/task/a", "- a | g |", "- 2026-10-24 a | g |"), "/task/a")

    def test_an_unexpected_failure_is_answered_on_the_same_page(self):
        def boom(f):
            raise KeyError("section")
        self.server.POST_ROUTES["/projects/move"] = boom
        st, loc = self.post("/projects/move", {"back": "/task/running-task"})
        self.assertEqual(st, 303)
        self.lands(loc, "/task/running-task", err="Something broke: KeyError")

    def test_an_unknown_action_is_a_page_not_bare_text(self):
        st, body, _, ctype = self.req("POST", "/projects/bogus", "", {"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(st, 404)
        self.assertTrue(ctype.startswith("text/html"), ctype)
        self.assertIn('class="notice glass"', body)

    # ------------------------------------------------------------ live regions

    def test_settings_manager_block_is_a_live_region_and_the_form_is_not(self):
        self.manager = dict(MANAGER_STATUS, state="booting")
        page = self.server.settings_page({})
        main = page.split("<main", 1)[1]
        self.assertEqual(re.findall(r'data-live="([^"]+)"', main), ["manager"])
        section = main.split('id="set-manager-session"', 1)[1].split("</section>", 1)[0]
        region = section.split('data-live="manager">', 1)[1].split('data-set-row="manager_model"', 1)[0]
        self.assertIn('data-manager-state="booting"', region)  # the state line and its buttons are the region
        self.assertNotIn("<select", region)  # the Manager model never sits under a swap
        self.assertIn('<select id="s-manager_model" name="manager_model" form="settings-form"', section)
        self.assertNotIn("data-settings", region)
        self.manager = dict(MANAGER_STATUS, state="running in tmux", name="overwatch", id="e4947120")
        page = self.server.settings_page({})
        region = page.split('data-live="manager">', 1)[1].split('data-set-row="manager_model"', 1)[0]
        self.assertIn('action="/manager/stop"', region)  # Stop and Force stop arrive with the next refresh
        self.assertNotIn('action="/manager/start"', region)

    def test_the_refresh_runs_faster_while_the_manager_boots_or_stops(self):
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            js = f.read()
        self.assertIn('[data-manager-state="booting"], [data-manager-state="stopping"]', js)
        self.assertIn("delay = visible ? liveTick() : HIDDEN_TICK", js)  # the next tick after a refresh

    def test_the_task_action_bar_is_inside_the_head_live_region(self):
        page = self.server.task_page({}, "running-task")
        head = page.split('data-live="head">', 1)[1].split('<dialog', 1)[0]
        for word in (">Done</button>", ">Park</button>", "Write to the manager", "/projects/delete"):
            self.assertIn(word, head)


if __name__ == "__main__":
    unittest.main()
