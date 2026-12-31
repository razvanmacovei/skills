"""Tests for the manager's status: resolved from the ledger by session id first, then by name, live sessions only;
green working, green idle, orange waiting, grey not running, on the Manager page and the nav dot alike.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import importlib
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import data  # noqa: E402
import views  # noqa: E402

LEDGER = """# Overwatch ledger

## Manager

- session: overwatch, id e420e1b0 (ListAgents ref fef1f6), interactive, permission mode auto
- previous manager: fix-tunnel-state-connection e40e4a95, wrapped up cleanly 08:36

## Live sessions

| name | project | goal | last check |
| --- | --- | --- | --- |
"""

MANAGER_SID = "e420e1b0-4fa0-4d1d-96f1-e427d8d95496"


def mgr(status="idle", started=1000):
    return {"name": "overwatch", "kind": "interactive", "status": status, "state": None, "startedAt": started,
            "sessionId": MANAGER_SID, "cwd": "/work"}


# the same name, an older background run that was stopped; claude agents --all still lists it
STOPPED = {"name": "overwatch", "kind": "background", "status": None, "state": "stopped", "startedAt": 500,
           "id": "e47809b0", "sessionId": "e47809b0-0f6b-45e2-a7ee-e464f1c5a492"}
OTHER = {"name": "work-21", "kind": "interactive", "status": "busy", "state": None, "startedAt": 2000,
         "sessionId": "e45b3b84-5b4b-40bd-9295-e4733b95f09a", "cwd": "/work"}


class ResolveTest(unittest.TestCase):
    def setUp(self):
        self.s = data.sections(LEDGER)

    def test_ref_is_the_session_bullet_not_the_list_ref_or_the_previous_manager(self):
        self.assertEqual(data.manager_ref(self.s), ("overwatch", "e420e1b0"))
        self.assertEqual(data.manager_name(self.s), "overwatch")
        self.assertEqual(data.manager_ref(data.sections("## Manager\n\n- session: boss\n")), ("boss", ""))
        self.assertEqual(data.manager_ref({}), ("", ""))

    def test_three_live_states(self):
        for status, want in (("busy", ("working", "working")), ("idle", ("live", "idle")),
                             ("waiting", ("waiting", "waiting"))):
            m, workers, _ = data.workers([OTHER, mgr(status)], [STOPPED, OTHER, mgr(status)], self.s)
            self.assertEqual(m["sessionId"], MANAGER_SID)
            self.assertEqual(data.manager_state(m), want)
            self.assertEqual(workers, [])

    def test_not_running_with_a_stopped_session_of_the_same_name(self):
        # the manager is down: only another interactive session is live; the stopped "overwatch" must not count,
        # and neither must the other interactive session (the old code took the first interactive one)
        m, _, finished = data.workers([OTHER], [STOPPED, OTHER], self.s)
        self.assertIsNone(m)
        self.assertEqual(data.manager_state(m), ("done", "not running"))
        self.assertEqual(finished, [])  # a stopped session with the manager's name is a stray fork, never a task
        # even if the stopped row turned up in the live list, it is not the manager
        self.assertIsNone(data.find_manager([STOPPED, OTHER], data.manager_ref(self.s)))

    def test_id_wins_over_name_and_name_is_the_fallback(self):
        renamed = dict(mgr("busy"), name="something-else")
        impostor = dict(OTHER, name="overwatch", status="idle")
        self.assertIs(data.find_manager([impostor, renamed], ("overwatch", "e420e1b0")), renamed)
        # ledger id out of date (a new manager took the name): the live session with the name
        self.assertIs(data.find_manager([OTHER, impostor], ("overwatch", "deadbeef")), impostor)
        # no ledger reference: no manager at all
        self.assertIsNone(data.find_manager([OTHER, mgr()], ("", "")))

    def test_stray_forks_are_never_workers_or_the_manager(self):
        copy = dict(mgr("waiting"), kind="background", name="overwatch (2)", id="e49d5988", sessionId="e49d5988-x")
        bg_named = dict(mgr("idle"), kind="background", id="44445555", sessionId="44445555-x")
        marked = dict(OTHER, name="ow-x", kind="background", role="stray", sessionId="66667777-x")
        m, workers, finished = data.workers([copy, bg_named, marked, mgr("idle")], [copy, bg_named, marked, mgr("idle")],
                                            data.sections(LEDGER.replace("e420e1b0", "deadbeef")))
        self.assertEqual((m["sessionId"], workers, finished), (MANAGER_SID, [], []))
        # the ledger id names nobody live: the newest live INTERACTIVE session with the name, never a fork
        self.assertIsNone(data.find_manager([copy, bg_named], ("overwatch", "deadbeef")))
        # the bridge's role wins over everything
        lead = dict(OTHER, role="manager")
        self.assertIs(data.find_manager([mgr("idle"), lead], ("overwatch", "e420e1b0")), lead)

    def test_a_background_manager_is_not_also_a_worker(self):
        bg = dict(mgr("busy"), kind="background", id="e420e1b0")
        m, workers, _ = data.workers([bg], [bg], self.s)
        self.assertIs(m, bg)
        self.assertEqual(workers, [])

    def test_clock(self):
        now = datetime.datetime(2026, 10, 23, 12, 0)
        self.assertEqual(data.clock("2026-10-23 10:16:30", now), "10:16")
        self.assertEqual(data.clock("2026-10-22 23:05:00", now), "22 Oct 23:05")
        self.assertEqual(data.clock("", now), "")


def nav_dot(html):
    """The manager's dot on the dock's Settings item (the Manager block lives at the top of Settings)."""
    item = re.search(r'<a class="dock-item" href="/settings"[^>]*>.*?</a>', html, re.S).group(0)
    return re.search(r'class="dot dot-(\w+) dock-dot"', item).group(1), re.search(r'title="Manager: ([^"]+)"', item).group(1)


class NavDotTest(unittest.TestCase):
    def test_nav_dot_follows_the_same_state(self):
        self.assertEqual(nav_dot(views.page("x", "", "/", {"manager": {"status": "busy"}})), ("working", "working"))
        self.assertEqual(nav_dot(views.page("x", "", "/", {"manager": {"status": "idle"}})), ("live", "idle"))
        self.assertEqual(nav_dot(views.page("x", "", "/", {"manager": {"status": "waiting"}})), ("waiting", "waiting"))
        self.assertEqual(nav_dot(views.page("x", "", "/", {"manager": None})), ("done", "not running"))


class ManagerPageTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, "ledger.md"), "w") as f:
            f.write(LEDGER)
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        self.live, self.all, self.facts_keys = [], [], []
        today = datetime.date.today().isoformat()

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents?all"):
                return {"sessions": self.all}
            if path.startswith("/agents"):
                return {"sessions": self.live}
            if path == "/capacity":
                return {"text": ""}
            if path == "/repos":
                return {"repos": []}
            if path.startswith("/facts"):
                key = path.split("keys=")[1]
                self.facts_keys.append(key)
                return {"facts": {key: {"model": "claude-opus-5-6", "first": "", "last_at": today + " 10:16:30",
                                        "first_prompt": "", "last": {}, "turns": 1, "tool_calls": 0, "subagents": 0}}}
            if path.startswith("/stream"):
                return {"events": [], "last_activity": ""}
            return {}
        self.server.bridge = fake

    def tearDown(self):
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def head(self, html):
        return html.split('data-live="head">')[1].split("</header>")[0]

    def test_live_states_on_the_page(self):
        for status, cls, word in (("busy", "working", "working"), ("idle", "live", "idle"), ("waiting", "waiting", "waiting")):
            self.live, self.all = [OTHER, mgr(status)], [STOPPED, OTHER, mgr(status)]
            self.server._bridge_cache.clear()  # /agents is cached for the live regions
            self.facts_keys = []
            html = self.server.manager_page({})
            head = self.head(html)
            self.assertIn('<span class="dot dot-{}"'.format(cls), head)
            self.assertIn(word, re.sub(r"<[^>]+>", "", head))
            self.assertIn("last active 10:16", re.sub(r"<[^>]+>", "", head))
            self.assertNotIn("ow manager start", head)
            self.assertEqual(nav_dot(html), (cls, word))
            self.assertIn('id="term"', html)
            self.assertEqual(self.facts_keys[0], "e420e1b0")  # the head reads facts by session id, not by the shared name

    def test_not_running_shows_grey_last_active_and_the_start_command(self):
        self.live, self.all = [OTHER], [STOPPED, OTHER]
        html = self.server.manager_page({})
        head = self.head(html)
        text = re.sub(r"<[^>]+>", "", head)
        self.assertIn('<span class="dot dot-done"', head)
        self.assertIn("not running", text)
        self.assertIn("last active 10:16", text)  # from the ledger id's transcript, not the stopped namesake's
        self.assertEqual(self.facts_keys, ["e420e1b0"])
        self.assertIn('data-copy="ow manager start"', head)
        self.assertNotIn("work-21", html.split('<main id="main"')[1])  # another interactive session is not the manager
        self.assertNotIn('id="term"', html)
        self.assertEqual(nav_dot(html), ("done", "not running"))

    def test_bridge_down_is_unknown_not_not_running(self):
        def down(path, body=None, timeout=60):
            raise self.server.BridgeDown("connection refused")
        self.server.bridge = down
        html = self.server.manager_page({})
        head = self.head(html)
        self.assertIn('<span class="dot dot-off"', head)
        self.assertIn("unknown", re.sub(r"<[^>]+>", "", head))
        self.assertNotIn("not running", head)
        self.assertNotIn("ow manager start", head)  # never invite a second manager while the state is unknown
        self.assertEqual(nav_dot(html), ("off", "unknown"))


if __name__ == "__main__":
    unittest.main()
