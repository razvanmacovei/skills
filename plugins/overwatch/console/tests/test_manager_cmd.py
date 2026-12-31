"""The manager session on the Settings page (bin/overwatch-manager through the bridge: GET /manager/status, POST
/manager/start; Start only when nothing runs; the attach command copy only) and the Decision queue keys (two lines
with the same HH:MM are two items; an answer closes exactly the one its ref names).
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import hashlib
import http.client
import importlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bridge"))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import data  # noqa: E402
import views  # noqa: E402

from test_v6_images import PROJECTS  # noqa: E402

SKILL_BIN = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "skills", "manage", "bin"))
LEDGER = """# Overwatch ledger

## Manager

- session: overwatch, id e420e1b0 (ListAgents ref fef1f6), interactive
- previous manager: overwatch e4c31a8c, died

## Decision queue

One line per open item, the format the UI reads: `- HH:MM | project | text`.

- 17:56 | side task | A: merge-dev grant for the slice PRs?
- 17:56 | side task | B: proceed at full scale now?
- 18:10 | side task | C: a lone question

## Live sessions
"""
MANAGER = {"name": "overwatch", "sessionId": "e420e1b0-0000", "kind": "interactive", "status": "idle", "startedAt": 1,
           "pid": 4242}


def status(state, **kw):
    d = {"state": state, "running": state in ("running in tmux", "live session"), "tmux_session": "overwatch-manager",
         "tmux": state in ("running in tmux", "degraded"), "in_tmux": state == "running in tmux",
         "name": "overwatch" if state in ("running in tmux", "live session") else "",
         "id": "e420e1b0" if state in ("running in tmux", "live session") else "", "attach": "ow manager attach"}
    d.update(kw)
    return d


# ---------------------------------------------------------------- bridge

class BridgeManager(unittest.TestCase):
    def setUp(self):
        import ow_bridge
        self.b = importlib.reload(ow_bridge)
        self.dir = tempfile.mkdtemp()
        self.b.agents = lambda include_all=False: [MANAGER]
        self.calls = []

    def tearDown(self):
        shutil.rmtree(self.dir)

    def fake_run(self, rc, out, err=""):
        def run(argv, timeout=60, env=None, stdin=None):
            snap = None
            if env and env.get("OW_AGENTS_JSON_FILE"):
                with open(env["OW_AGENTS_JSON_FILE"]) as f:
                    snap = json.load(f)
            self.calls.append({"argv": argv, "env": env, "snap": snap})
            return rc, out, err
        self.b.run = run

    def test_status_runs_the_command_on_the_snapshot_lockless(self):
        self.fake_run(0, json.dumps(status("live session")))
        got = self.b.manager_status()
        self.assertEqual(got["state"], "live session")
        c = self.calls[0]
        self.assertEqual(c["argv"], [os.path.join(self.b.BIN, "overwatch-manager"), "status", "--json"])
        self.assertEqual(c["snap"], [MANAGER])  # the bridge's session list, so the command runs no claude agents
        self.assertEqual(c["env"]["ANTHROPIC_CONFIG_DIR"], self.b.EMPTY_ANTHROPIC_DIR)
        self.assertFalse(os.path.exists(c["env"]["OW_AGENTS_JSON_FILE"]), "the snapshot file is removed")

    def test_status_exit_codes_one_and_two_are_answers_not_errors(self):
        for rc, state in ((1, "not running"), (2, "degraded")):
            self.fake_run(rc, json.dumps(status(state)))
            self.assertEqual(self.b.manager_status()["state"], state)

    def test_status_failure_is_a_502(self):
        for rc, out in ((0, "not json"), (3, json.dumps(status("live session"))), (0, json.dumps({"state": "odd"}))):
            self.fake_run(rc, out)
            with self.assertRaises(self.b.BridgeError) as cm:
                self.b.manager_status()
            self.assertEqual(cm.exception.status, 502)

    def test_start_runs_the_command_with_the_real_profile(self):
        self.b.ENV["ANTHROPIC_CONFIG_DIR"] = "/tmp/should-not-leak"
        try:
            self.fake_run(0, "manager started in tmux session overwatch-manager (bin/start.sh in /w)\nattach with: x\n")
            got = self.b.do_manager_start({})
        finally:
            self.b.ENV.pop("ANTHROPIC_CONFIG_DIR", None)
        c = self.calls[0]
        self.assertEqual(c["argv"], [os.path.join(self.b.BIN, "overwatch-manager"), "start"])
        self.assertNotIn("ANTHROPIC_CONFIG_DIR", c["env"])
        self.assertIsNone(c["snap"])
        self.assertTrue(got["ok"] and got["started"])
        self.fake_run(0, "manager already live: overwatch e420e1b0 (interactive, idle) outside tmux; not starting a second one")
        self.assertFalse(self.b.do_manager_start({})["started"])
        self.fake_run(1, "tmux new-session failed")
        with self.assertRaises(self.b.BridgeError) as cm:
            self.b.do_manager_start({})
        self.assertEqual(cm.exception.status, 502)

    def test_routes_over_http(self):
        self.b.manager_status = lambda: status("not running")
        started = []
        self.b.do_manager_start = lambda body: started.append(body) or {"ok": True, "output": "manager started", "started": True}
        srv = ThreadingHTTPServer(("127.0.0.1", 0), self.b.Handler)
        path = os.path.join(self.dir, ".bridge-token")
        self.b.TOKEN = self.b.load_token(path)
        self.assertEqual((len(self.b.TOKEN), os.stat(path).st_mode & 0o777), (64, 0o600))
        self.assertEqual(self.b.load_token(path), self.b.TOKEN)
        key = {"X-OW-Bridge": self.b.TOKEN}
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
            for headers in ({}, {"X-OW-Bridge": "1"}, {"X-OW-Bridge": "\xe9"}):
                conn.request("GET", "/manager/status", headers=headers)
                r = conn.getresponse()
                self.assertEqual(r.status, 403, headers)
                r.read()
            conn.request("GET", "/health")
            r = conn.getresponse()
            self.assertEqual((r.status, json.loads(r.read())["token"]), (200, True))
            conn.request("GET", "/manager/status", headers=key)
            r = conn.getresponse()
            self.assertEqual((r.status, json.loads(r.read())["state"]), (200, "not running"))
            conn.request("POST", "/manager/start", body="{}", headers={"Content-Type": "application/json"})
            r = conn.getresponse()
            self.assertEqual(r.status, 403)  # no X-OW-Bridge header
            r.read()
            self.assertEqual(started, [])
            conn.request("POST", "/manager/start", body="{}",
                         headers={"Content-Type": "application/json", **key})
            r = conn.getresponse()
            self.assertEqual((r.status, json.loads(r.read())["started"]), (200, True))
            self.assertEqual(started, [{}])
        finally:
            srv.shutdown()
            srv.server_close()


@unittest.skipUnless(os.access(os.path.join(SKILL_BIN, "overwatch-manager"), os.X_OK), "skill bin not on this machine")
class BridgeManagerRealCommand(unittest.TestCase):
    """The real bin/overwatch-manager status --json on the bridge's snapshot; tmux is a stub that knows no session."""

    def setUp(self):
        import ow_bridge
        self.b = importlib.reload(ow_bridge)
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, "ledger.md"), "w") as f:
            f.write(LEDGER)
        tmux = os.path.join(self.dir, "tmux")
        with open(tmux, "w") as f:
            f.write("#!/bin/sh\nexit 1\n")
        os.chmod(tmux, os.stat(tmux).st_mode | stat.S_IXUSR)
        self.b.BIN = SKILL_BIN
        self.b.MANAGER_CMD = os.path.join(SKILL_BIN, "overwatch-manager")
        self.b.ENV.update(OW_STATE=self.dir, OW_WORKSPACE=self.dir, OW_TMUX=tmux)

    def tearDown(self):
        for k in ("OW_STATE", "OW_WORKSPACE", "OW_TMUX"):
            self.b.ENV.pop(k, None)
        shutil.rmtree(self.dir)

    def test_live_and_not_running(self):
        self.b.agents = lambda include_all=False: [MANAGER]
        got = self.b.manager_status()
        self.assertEqual((got["state"], got["id"], got["ledger_id"], got["tmux"]), ("live session", "e420e1b0", "e420e1b0", False))
        self.b.agents = lambda include_all=False: [dict(MANAGER, sessionId="e4c31a8c-0000", name="old")]
        self.assertEqual(self.b.manager_status()["state"], "not running")  # the previous manager's id is not the manager


# ---------------------------------------------------------------- Settings view and the UI action

class SettingsManagerBlock(unittest.TestCase):
    def view(self, st=None, err=""):
        import settings as cfg
        empty = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, empty)
        ctx = {"settings": cfg.load(empty)[0],
               "settings_error": "", "manager_status": st, "manager_status_error": err}
        return views.settings_view(ctx)

    def block(self, html):
        i = html.index('id="set-manager-session"')
        return html[i:html.index("</section>", i)]

    def test_start_only_when_nothing_runs(self):
        for state in ("not running", "degraded"):
            b = self.block(self.view(status(state)))
            self.assertIn('action="/manager/start"', b, state)
            self.assertIn("Not running", b)
            self.assertIn("Start the manager in the tmux session <b>overwatch-manager</b>?", b)  # the confirm step
            self.assertNotIn("danger", b)  # starting loses nothing: no red
        self.assertIn("left without a live manager; Start replaces it", self.block(self.view(status("degraded"))))
        self.assertIn("The stale tmux session is replaced.", self.block(self.view(status("degraded"))))
        for state in ("running in tmux", "live session", "booting", "stopping"):
            b = self.block(self.view(status(state)))
            self.assertNotIn("/manager/start", b, state)
            self.assertIn('data-manager-state="{}"'.format(state), b)
        self.assertIn("overwatch e420e1b0 runs in the tmux session overwatch-manager", self.block(self.view(status("running in tmux"))))
        self.assertIn("overwatch e420e1b0 runs outside tmux", self.block(self.view(status("live session"))))

    def test_each_state_offers_only_its_buttons(self):
        want = {"not running": ["/manager/start"], "degraded": ["/manager/start"],
                "running in tmux": ["/manager/stop", "/manager/stop"], "stopping": ["/manager/stop"],
                "booting": [], "live session": []}
        for state, actions in want.items():
            b = self.block(self.view(status(state, stopping_since=1792790000 if state == "stopping" else None)))
            self.assertEqual(re.findall(r'action="(/manager/[a-z-]+)"', b), actions, state)
        run = self.block(self.view(status("running in tmux")))
        stop, force = run.split('action="/manager/stop"')[1:3]
        self.assertIn("Wrap up and stop the manager?", run)
        self.assertNotIn('name="force"', stop.split("</form>")[0])
        self.assertIn('<input type="hidden" name="force" value="1">', force.split("</form>")[0])
        self.assertEqual(run.count("btn-danger"), 2)  # both stops are destructive: red, after a confirm
        self.assertEqual(run.count('<details class="reveal confirm">'), 2)
        stopping = self.block(self.view(status("stopping", stopping_since=1792790000)))
        self.assertIn("Wrap-up sent at ", stopping)
        self.assertIn('name="force" value="1"', stopping)
        self.assertIn("A new manager is starting", self.block(self.view(status("booting"))))
        self.assertIn("wrap it up and stop it in its own terminal", self.block(self.view(status("live session"))))

    def test_stray_forks_get_a_confirmed_remove(self):
        forks = [{"id": "e49d5988", "name": "overwatch (2)", "kind": "background", "state": "blocked", "live": True,
                  "reason": "a copy of the manager (SendMessage resumed its transcript)"},
                 {"id": "44445555", "name": "overwatch", "kind": "interactive", "state": "", "live": True,
                  "reason": "a stopped session that still carries the manager name"}]
        b = self.block(self.view(status("running in tmux", strays=forks)))
        self.assertEqual(b.count("Stray fork"), 2)
        self.assertIn("overwatch (2) e49d5988 (background, blocked): a copy of the manager", b)
        self.assertEqual(re.findall(r'action="(/manager/remove-fork)"', b), ["/manager/remove-fork"])  # background only
        self.assertIn('<input type="hidden" name="id" value="e49d5988">', b)
        self.assertIn("close it in its own terminal", b)
        self.assertNotIn("Stray fork", self.block(self.view(status("running in tmux"))))

    def test_unknown_state_never_offers_start(self):
        b = self.block(self.view(None, "Can't reach the bridge on your Mac"))
        self.assertNotIn("/manager/start", b)
        self.assertIn("Unknown", b)
        self.assertIn("Can&#x27;t reach the bridge", b)

    def test_attach_command_is_copy_only(self):
        for st in (status("not running"), status("running in tmux"), None):
            b = self.block(self.view(st))
            self.assertIn('<code class="mono cmd-box">ow manager attach</code>', b)
            self.assertIn('data-copy="ow manager attach"', b)
            self.assertEqual(b.count("data-copy="), 1)
            self.assertNotIn("attach</button>", b.replace("<span>Copy</span></button>", ""))  # no run button
            self.assertEqual(b.count("<form"), {"not running": 1, "running in tmux": 2}.get((st or {}).get("state"), 0))

    def test_block_sits_outside_the_settings_form(self):
        html = self.view(status("not running"))
        # the first block of Settings, closed before the settings form opens (its own forms never nest in it)
        block = self.block(html)
        start, form = html.index('id="set-manager-session"'), html.index("<form method=\"post\" action=\"/settings/save\"")
        self.assertLess(start + len(block), form)
        self.assertLess(start, html.index('id="set-work"'))
        self.assertEqual(re.findall(r'<h2 class="set-h" id="set-([a-z-]+)"', html)[0], "manager-session")


class ServerManagerAction(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        for name, text in (("projects.md", PROJECTS), ("ledger.md", LEDGER)):
            with open(os.path.join(self.dir, name), "w") as f:
                f.write(text)
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        self.posted = []
        self.st = status("not running")
        self.answers = []

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": [MANAGER]}
            if path == "/manager/status":
                if isinstance(self.st, Exception):
                    raise self.st
                return self.st
            if path in ("/manager/stop", "/manager/remove-fork"):
                self.posted.append((path, body))
                return {"ok": True, "output": "wrap-up sent; the manager stops once the ledger Handoff is written",
                        "name": "overwatch (2)", "id": "e49d5988"}
            if path == "/manager/start":
                self.posted.append(body)
                return {"ok": True, "output": "manager started in tmux session overwatch-manager (bin/start.sh in /w)\nattach with: x"}
            if path == "/capacity":
                return {"text": ""}
            if path == "/repos":
                return {"repos": []}
            if path.startswith("/prs"):
                return {"prs": {}}
            if path.startswith("/facts"):
                return {"facts": {}}
            return {}
        self.server.bridge = fake
        self.server.bridge_cached = lambda path, timeout=60: fake(path)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_route_posts_to_the_bridge_and_says_what_happened(self):
        self.assertIs(self.server.POST_ROUTES["/manager/start"], self.server.act_manager_start)
        loc = self.server.act_manager_start({})
        self.assertEqual(self.posted, [{}])
        self.assertTrue(loc.startswith("/settings?"))
        self.assertIn("manager+started+in+tmux+session+overwatch-manager", loc)

    def test_stop_force_and_remove_fork_routes(self):
        self.assertIs(self.server.POST_ROUTES["/manager/stop"], self.server.act_manager_stop)
        self.assertIs(self.server.POST_ROUTES["/manager/remove-fork"], self.server.act_manager_remove_fork)
        loc = self.server.act_manager_stop({"back": ["/settings"]})
        self.assertIn("wrap-up+sent", loc)
        self.server.act_manager_stop({"force": ["1"]})
        self.server.act_manager_remove_fork({"id": ["e49d5988"]})
        self.assertEqual(self.posted, [("/manager/stop", {"force": False}), ("/manager/stop", {"force": True}),
                                       ("/manager/remove-fork", {"id": "e49d5988"})])

    def test_settings_page_shows_start_only_when_not_running(self):
        self.assertIn('action="/manager/start"', self.server.settings_page({}))
        self.st = status("running in tmux")
        page = self.server.settings_page({})
        self.assertNotIn('action="/manager/start"', page)
        self.assertIn('data-copy="ow manager attach"', page)
        self.st = self.server.BridgeDown("http://host.docker.internal:7317 (refused)")
        page = self.server.settings_page({})
        self.assertNotIn('action="/manager/start"', page)
        self.assertIn("run ow up in a terminal", page)

    # ---- Decision queue keys
    def answer(self, ref):
        import statefiles as sf
        sf.answers_add(os.path.join(self.dir, "answers.md"), "answer", "side task", "yes", ref)

    def queue_needs(self):
        ctx = self.server.gather({})
        return [n for n in self.server.needs(ctx) if n["kind"] == "question"]

    def test_two_same_minute_lines_are_two_items_and_one_answer_closes_one(self):
        before = self.queue_needs()
        self.assertEqual(len(before), 3)
        refs = [n["ref"] for n in before]
        self.assertEqual(len(set(refs)), 3)
        a = next(n for n in before if n["text"].startswith("A:"))
        self.assertRegex(a["ref"], r"^queue 17:56 #[0-9a-f]{6}$")
        self.assertEqual(a["queue_time"], a["ref"][len("queue "):])
        self.answer(a["ref"])
        after = {n["text"][:2]: n["open"] for n in self.queue_needs()}
        self.assertEqual(after, {"A:": False, "B:": True, "C:": True})

    def test_a_bare_time_ref_closes_only_a_lone_line(self):
        self.answer("queue 17:56")  # ambiguous: two lines carry 17:56, neither is closed by it
        self.answer("queue 18:10")  # the only 18:10 line: the old format still closes it
        after = {n["text"][:2]: n["open"] for n in self.queue_needs()}
        self.assertEqual(after, {"A:": True, "B:": True, "C:": False})

    def test_answer_form_carries_the_key(self):
        html = self.server.dashboard_page({})
        b = next(n for n in self.queue_needs() if n["text"].startswith("B:"))
        # the Need you block posts to answers.md; the key travels in ref (re: queue HH:MM #hash)
        decisions = html.split('data-live="needyou"')[1].split('data-live="running"')[0]
        self.assertIn('name="ref" value="{}"'.format(b["ref"]), decisions)
        self.assertIn('data-dec="{}"'.format(b["queue_time"].rpartition("#")[2]), decisions)


IDEA_PROJECTS = """# Projects

## Active

- overwatch manager command | manager cmd | s | #repo overwatch-ui
- overwatch manager | the base | s | #repo overwatch-ui

## Parked by the owner

## Done (move rows here, newest first)
"""


class IdeaStatuses(ServerManagerAction):
    """Item 8: a taken idea lands on its row (exact, then "<row> (" or "<row>:"), a task text with no row is starting
    for 30 minutes and then leaves the Dashboard, and "answered HH:MM, <text>" shows under the prompt for 3 minutes.
    A taken idea is never under the prompt."""

    def setUp(self):
        super().setUp()
        with open(os.path.join(self.dir, "projects.md"), "w") as f:
            f.write(IDEA_PROJECTS)
        self.day = datetime.date.today().isoformat()
        self.t = [datetime.datetime.combine(datetime.date.today(), datetime.time(12, 0)).timestamp()]
        self.server._clock = lambda: self.t[0]

    def inbox(self, *rows):
        with open(os.path.join(self.dir, "inbox.md"), "w") as f:
            f.write("# Inbox\n\n## Lines\n" + "".join("- {} 11:50 | {} | status: new | status: {}\n".format(self.day, i, st)
                                                     for i, st in rows))

    def regions(self):
        html = self.server.dashboard_page({})
        cut = lambda name: html.split('data-live="{}"'.format(name))[1].split('<div class="live"')[0]
        self.assertNotIn('data-live="done"', html)  # finished work lives in Tasks, not on the Dashboard
        return cut("ideas"), cut("running"), html.split('<main id="main"')[1]

    def test_idea_task_rule(self):
        names = ["overwatch manager command", "overwatch manager", "ui"]
        self.assertEqual(data.idea_task("overwatch manager command", names), "overwatch manager command")
        self.assertEqual(data.idea_task("overwatch manager command (item 6: queue keys)", names), "overwatch manager command")
        self.assertEqual(data.idea_task("overwatch manager: item 7", names), "overwatch manager")
        self.assertEqual(data.idea_task("overwatch manager commands", names), "")  # a longer word is another task
        self.assertEqual(data.idea_task("uix (x)", names), "")
        self.assertEqual(data.idea_task("handled by the manager (no task): a question", names), "")
        self.assertEqual(data.idea_task("", names), "")
        self.assertEqual(data.idea_task("ui (v2) (item 1)", ["ui", "ui (v2)"]), "ui (v2)")  # the longest row wins

    def test_taken_with_a_note_folds_into_the_running_task(self):
        self.inbox(("item six", "taken 11:55, task: overwatch manager command (item 6: queue keys)"),
                   ("item seven", "taken 11:56, task: overwatch manager command: item 7"))
        ideas, running, done = self.regions()
        self.assertIn(">overwatch manager command<", running)
        self.assertNotIn("item 6", running)
        self.assertNotIn("item 7", running)
        self.assertNotIn("preparing · from your idea", running)
        self.assertNotIn("item six", ideas)

    def test_no_row_is_starting_for_thirty_minutes_then_gone(self):
        self.inbox(("a question", "taken 11:55, task: handled by the manager (no task): a question"))
        self.t[0] += 24 * 60 + 59  # 12:24:59, taken 11:55: 29 min 59 s
        ideas, running, done = self.regions()
        self.assertIn("handled by the manager (no task): a question", running)
        self.assertIn("preparing · from your idea at 11:50", running)
        self.assertNotIn("a question", ideas)
        self.t[0] += 1
        ideas, running, done = self.regions()
        self.assertNotIn("a question", running)
        self.assertNotIn("a question", ideas)  # no handled note under the prompt either: taken means gone from there
        self.assertNotIn(">handled<", ideas)

    def test_taken_leaves_the_prompt_the_moment_it_is_written_answered_stays_declined_never_shows(self):
        """A note the manager took leaves the prompt at once, whether or not its task text is a
        row; an answered note keeps its few minutes and its x; a declined one is not shown, as before."""
        self.inbox(("idea with a row", "taken 12:00, task: overwatch manager command"),
                   ("idea without a row", "taken 12:00, task: handled by the manager (no task): x"),
                   ("idea answered", "answered 12:00, yes"),
                   ("idea declined", "declined 12:00, out of scope"),
                   ("idea still new", "new"))
        ideas = self.regions()[0]
        for gone in ("idea with a row", "idea without a row", "idea declined"):
            self.assertNotIn(gone, ideas)
        self.assertNotIn("idea answered", ideas)  # an answered idea is a Need you info item now, not a note here
        self.assertIn("idea answered", self.needyou())
        self.t[0] += 31 * 60  # 12:31: the no-row placeholder has left Running too, and is still not under the prompt
        ideas, running, _ = self.regions()
        self.assertNotIn("idea without a row", ideas)
        self.assertNotIn("handled by the manager", ideas + running)

    def needyou(self):
        html = self.server.dashboard_page({})
        return html.split('data-live="info"')[1].split('data-live="digest"')[0]  # answered questions are Info, not Need you

    def test_answered_is_an_info_item_until_closed_and_never_a_task(self):
        """A question typed in the prompt that needs no task is answered as an info item in Need
        you; it stays until they close it (Close appends status: closed to the inbox line), 24 h at most."""
        self.inbox(("is the bridge up?", "answered 11:55, yes, since 11:11"))
        ideas, running, done = self.regions()
        self.assertNotIn("bridge up", ideas + running)
        box = self.needyou()
        page = re.search(r'<li class="dec dec-idea" data-dec="(i[0-9a-f]{6})"[^>]*>(.*?)</li>', box, re.S)
        self.assertIsNotNone(page)
        self.assertIn('<span class="need-kind k-info">{}info</span>'.format(views.ICON["info"]), page.group(2))
        self.assertIn('answer to your question <span class="num">11:50</span>', page.group(2))
        self.assertIn('<p class="dec-asked">“is the bridge up?”</p><p class="dec-q">yes, since 11:11</p>', page.group(2))
        # Close is a small x in the card's top-right corner, a sibling right after the head (a form inside the <p>
        # would end the paragraph and drop to its own line), not a button under the text
        body = page.group(2)
        self.assertIn('</p><form method="post" action="/idea/close" class="dec-x-form">', body)
        self.assertIn('<button type="submit" class="icon-btn dec-x" data-close-item aria-label="Close" title="Close">', body)
        self.assertNotIn('<form method="post" action="/idea/close" class="dec-x-form">', body.split("</p>", 1)[0])
        self.assertNotIn(">Close</button>", page.group(2))
        self.assertNotIn("dec-form", page.group(2))
        # counted in the green info pill, never in "need you"
        pill = lambda: int((re.search(r'<b class="num">(\d+)</b>info</a>', self.server.dashboard_page({})) or re.search("()", "")).group(1) or 0)
        before = pill()
        self.t[0] += 3 * 3600  # still there hours later: it waits for Close, not for the clock
        self.assertIn("is the bridge up?", self.needyou())
        line = next(l for l in open(os.path.join(self.dir, "inbox.md")).read().split("\n") if "bridge up" in l)
        self.assertEqual(self.server.act_idea_close({"old": [line], "back": ["/"]}), "/?ok=Closed")
        self.assertRegex(open(os.path.join(self.dir, "inbox.md")).read(), r"\| status: answered 11:55, yes, since 11:11 \| status: closed \d{2}:\d{2}\n")
        self.assertNotIn("bridge up", self.needyou())
        self.assertEqual(pill(), before - 1)  # the info pill counts it while it is open (and is gone at 0)
        it = data.inbox(open(os.path.join(self.dir, "inbox.md")).read())[0]
        self.assertEqual((it["answer"], it["closed"]), ("yes, since 11:11", True))  # the answer is still read
        with self.assertRaises(self.server.sf.StateError):  # closed already: nothing to close twice
            self.server.act_idea_close({"old": [line], "back": ["/"]})

    def test_an_unclosed_answer_leaves_need_you_after_a_day(self):
        self.inbox(("is the bridge up?", "answered 11:55, yes"))
        self.t[0] += 24 * 3600 - 6 * 60  # 11:54 the next day: 23 h 59 min after the answer
        self.assertIn("bridge up", self.needyou())
        self.t[0] += 60
        self.assertNotIn("bridge up", self.needyou())

    def test_answered_status_word(self):
        it = data.inbox("- 2026-10-23 09:00 | q | status: new | status: answered 09:05, no")[0]
        self.assertEqual((it["answered_time"], it["answer"], it["task"], it["new"]), ("09:05", "no", "", False))
        it = data.inbox("- 2026-10-23 09:00 | q | status: new | status: declined 09:05, no")[0]
        self.assertEqual(it["answered_time"], "")

    LONG = ("Partly, and it helps: today a sent line is invisible for about 15 s (the relay takes 13 s) and then until "
            "the session's next tool round, so the console looks dead. Reply yes and I fold it in as item 14.")

    def test_a_long_answer_is_shown_whole_in_its_info_item(self):
        """A reply cut to an ellipsis looked lost; the info item carries all of it, wrapped."""
        self.inbox(("the console of a worker or the manager is not live", "answered 11:55, " + self.LONG))
        box = self.needyou()
        self.assertIn(self.LONG.replace("'", "&#x27;")[:60], box.replace("'", "&#x27;"))
        self.assertIn("item 14.", box)
        self.assertNotIn("…", box)
        self.assertNotIn("the console of a worker", self.regions()[0])

    def test_the_manager_page_has_no_answered_section(self):
        """The Answered list goes from the Manager page; the chip and its dialog under the
        Dashboard prompt stay, and the dialog no longer points there."""
        self.inbox(("is the bridge up?", "answered 11:58, yes"))
        self.assertIn("is the bridge up?", self.needyou())
        page = self.server.manager_page({})
        self.assertNotIn('data-live="answered"', page)
        self.assertNotIn(">Answered<", page)
        self.assertNotIn("answered-row", page)
        self.assertNotIn("/manager#answered-h", self.regions()[0])

    def test_the_prompt_is_focused_on_load_without_a_ring(self):
        """On opening the UI the prompt takes the typing at once, but the form shows no border
        or ring for it, only the caret; the buttons in it keep their :focus-visible ring."""
        html = self.server.dashboard_page({})
        self.assertRegex(html, r'<textarea id="idea" [^>]*\bautofocus\b')
        self.assertEqual(html.count("autofocus"), 1)  # nothing else on the page takes it
        with open(os.path.join(os.path.dirname(views.__file__), "static", "style.css")) as f:
            css = f.read()
        self.assertNotIn(".ask-box:focus-within", css)
        self.assertIn(":focus-visible { outline: 2px solid var(--focus);", css)

    def test_a_note_image_opens_over_the_page(self):
        """A thumbnail on a line under the prompt opens a centred view on the same page
        (Escape, a click outside or the x close it; arrows between the line's images), never another page."""
        html = self.server.dashboard_page({})
        self.assertIn('<dialog class="img-pop glass-float" data-img-pop aria-label="Attached image">', html)
        self.assertNotIn("data-img-pop", html.split('data-live="ideas"')[1].split("</section>")[0].split("<dialog")[0])
        for hook in ("data-img-pop-prev", "data-img-pop-next", "data-img-pop-close", "data-img-pop-img", "data-img-pop-pos"):
            self.assertIn(hook, html)
        thumbs = views.attach_list(["/state/attachments/2026-10-24/144625-1.png", "/state/attachments/2026-10-24/144625-2.png"], "/state")
        self.assertIn('<span class="attach-sent" data-img-group>', thumbs)
        self.assertEqual(thumbs.count("data-img-open"), 2)
        self.assertIn('aria-label="Open attached image 2 of 2"', thumbs)
        with open(os.path.join(views.STATIC_DIR, "app.js")) as f:
            js = f.read()
        part = js.split('var pop = document.querySelector("[data-img-pop]");')[1].split("// ----")[0]
        self.assertIn("ev.preventDefault();", part)  # stays on the page
        self.assertIn("ev.metaKey || ev.ctrlKey || ev.shiftKey", part)  # a modified click still opens a tab
        self.assertIn("pop.showModal();", part)
        self.assertIn("if (ev.target === pop || ev.target.closest(\"[data-img-pop-close]\")) pop.close();", part)
        self.assertIn('ev.key === "ArrowLeft"', part)

    def test_an_idea_is_sent_without_leaving_the_page(self):
        """After the black hole the page no longer reloads: the post goes by fetch, the notes
        are swapped in place, the prompt is emptied and keeps the caret; one post per send, images included."""
        with open(os.path.join(views.STATIC_DIR, "app.js")) as f:
            js = f.read()
        handler = js.split('if (!form.matches("form[data-void]")) return;')[1].split("}, true);")[0]
        self.assertIn("return postIdea(form);", handler)
        self.assertNotIn("HTMLFormElement.prototype.submit.call(form)", handler)
        self.assertIn("if (form.__posted) return;", handler)
        post = js.split("var postIdea = function (form) {")[1].split("\n  };")[0]
        self.assertIn("var body = new URLSearchParams(new FormData(form));", post)
        self.assertIn('body.set("text", form.__text || "");', post)  # the text taken at Send: the box is already empty
        self.assertIn('fetch(form.action, { method: "POST", body: body,', post)
        self.assertIn('searchParams.get("err")', post)  # a refused post keeps the text and shows the error
        self.assertIn("swap(html);", post)  # the notes under the prompt from the page the redirect leads to
        self.assertIn('ta.value = "";', post)
        self.assertIn("ta.focus({ preventScroll: true });", post)
        self.assertIn("picked.set(form, []);", post)  # the sent images leave the tray

    def test_settings_have_no_place_captions_and_merge_to_dev_says_why_it_is_off(self):
        """No "this browser" or "tmux on this Mac" captions; Merge to dev, greyed while Pull
        requests is off, says so in one line (CSS on the row's data-off, which app.js flips live with the switch)."""
        html = self.server.settings_page({})
        self.assertNotIn("this browser", html)
        self.assertNotIn("tmux on this Mac", html)
        self.assertNotIn('class="set-tag"', html)
        row = html.split('data-set-row="merge_dev_default"')[1].split('<div class="set-ctl">')[0]
        self.assertIn('<span class="when-on">The manager merges to dev once CI and review are clean.</span>', row)
        self.assertIn('<span class="when-off">Needs Pull requests on.</span>', row)
        with open(os.path.join(views.STATIC_DIR, "style.css")) as f:
            css = f.read()
        self.assertIn(".set-help .when-off, .set-row[data-off] .set-help .when-on { display: none; }", css)
        self.assertIn(".set-row[data-off] .set-help .when-off { display: inline; }", css)

    def test_every_page_draws_the_black_hole_at_the_same_place(self):
        """Tasks, a task and Settings show the same backdrop as the Dashboard, the black hole
        included, so switching pages from the dock never moves it."""
        hole = '<div class="void-hole" data-void-hole aria-hidden="true">'
        for page in (self.server.dashboard_page, self.server.tasks_page, self.server.settings_page, self.server.manager_page):
            html = page({})
            self.assertEqual(html.count(hole), 1)
            self.assertLess(html.index(hole), html.index('<main id="main"'))  # in the shell, outside every live region

    def test_the_rings_open_out_on_the_dashboard_shell_only(self):
        """A small one-shot ring animation on the main page only, not Tasks or Settings."""
        body = lambda html: re.search(r"<body[^>]*>", html).group(0)
        self.assertIn('class="is-dash"', body(self.server.dashboard_page({})))
        for page in (self.server.tasks_page, self.server.settings_page, self.server.manager_page):
            self.assertNotIn("is-dash", body(page({})))
        with open(os.path.join(os.path.dirname(views.__file__), "static", "style.css")) as f:
            css = f.read()
        self.assertIn("body.is-dash::before { animation: rings-open", css)
        self.assertIn("@media (prefers-reduced-motion: reduce) { body.is-dash::before { animation: none; } }", css)

    def test_a_sent_idea_is_pulled_into_the_black_hole_once_and_posted_once(self):
        """On send the typed text is drawn into a small black hole above the
        prompt while the prompt itself stays still, and a glint flashes at the core; a double Enter posts once; reduced
        motion posts at once. 13:53: with an image attached it animates the same way (one submit path). 14:23: a
        straight line into the hole, never turned, bent as if seen through glass (14:24: refraction, #ow-pull)."""
        html = self.server.dashboard_page({})
        form = re.search(r'<form method="post" action="/inbox/save" class="ask-box glass"([^>]*)>', html).group(1)
        self.assertIn("data-attach", form)
        self.assertIn("data-void", form)
        self.assertIn('<div class="void-hole" data-void-hole aria-hidden="true">', html)
        self.assertIn('<span class="void-star" data-void-star aria-hidden="true">', html)
        static = os.path.join(os.path.dirname(views.__file__), "static")
        with open(os.path.join(static, "app.js")) as f:
            js = f.read()
        part = js.split('if (!form.matches("form[data-void]")) return;')[1].split('}, true);')[0]
        self.assertIn("ev.stopImmediatePropagation();", part)  # the attach handler never sees the prompt's submit
        self.assertIn("if (form.__sending) return;", part)  # a second submit is dropped
        self.assertIn("var pulled = motion ? pullIntoVoid(form) : null;", part)  # the show copies the text first
        self.assertIn("Promise.all([sendImages(form), pulled])", part)  # images and the show
        # optimistic: the prompt is empty the moment they send (no spellcheck underline lingers); a refused post restores it
        self.assertLess(part.index("var pulled"), part.index('ta.value = "";'))
        self.assertIn("form.__text = ta.value;", part)
        # the placeholder stays away while the show runs and comes back after the glint
        self.assertIn('if (pulled) { form.classList.add("is-sending"); pulled.then(function () { form.classList.remove("is-sending"); }); }', part)
        self.assertLess(part.index('form.classList.add("is-sending")'), part.index('ta.value = "";'))
        self.assertIn('form.classList.remove("is-sending");', js.split("var unVoid = function (form) {")[1].split("};")[0])
        with open(os.path.join(static, "style.css")) as f:
            self.assertIn(".ask-box.is-sending textarea::placeholder { opacity: 0; transition: none; }", f.read())
        self.assertIn("if (!ta.value && form.__text) { ta.value = form.__text; grow(ta); }", part)
        self.assertIn("if (form.__posted) return;", part)  # one post
        self.assertIn("!reduceMotion.matches", part)  # reduced motion skips the show
        show = js.split("var pullIntoVoid = function (form) {")[1].split("var unVoid")[0]
        self.assertIn("var ghost = textGhost(ta);", show)  # only a copy of the text travels
        self.assertIn("ghost.animate(pullFrames(ghost)", show)
        self.assertIn("bendAlong(pull);", show)  # the glass filter follows the pull's clock
        frames = js.split("var pullFrames = function (el) {")[1].split("};")[0]
        self.assertNotIn("rotate(", frames)  # a straight line, never turned (14:23)
        self.assertNotIn("Math.cos", frames)
        self.assertIn('"translate(" + (ox * p).toFixed(1) + "px, " + (oy * p).toFixed(1) + "px)', frames)
        self.assertNotIn("vortex", js.lower())
        self.assertIn('<filter id="ow-pull"', html)
        self.assertIn("data-pull-bend", html)
        self.assertIn("data-pull-blur", html)
        self.assertNotIn("form.animate(", js)  # the prompt never moves (14:13)
        self.assertIn('probe.style.cssText = "position:fixed;left:50%;top:var(--hole-y)', js)  # aimed at the hole
        # the void handler is registered before the attach one, both in the capture phase: it runs first and stops it
        self.assertLess(js.index('if (!form.matches("form[data-void]")) return;'), js.index('if (!form.matches("form[data-attach]")) return;'))
        attach = js.split('if (!form.matches("form[data-attach]")) return;')[1].split('}, true);')[0]
        self.assertIn("if (form.__sending) { ev.preventDefault(); ev.stopImmediatePropagation(); return; }", attach)
        self.assertIn("setTimeout(resolve, at + STAR_MS + 300)", js)  # a stalled animation never holds the idea back
        with open(os.path.join(static, "style.css")) as f:
            css = f.read()
        for rule in (".void-hole { width: 64px;", ".void-star { z-index: 40;", ".void-ghost { position: fixed;",
                     ".ask-box textarea.is-sent { color: transparent;",
                     ".void-hole, .void-star { position: fixed; left: 50%; top: var(--hole-y);",
                     "body::before { --ring-y: var(--hole-y);",  # the rings are centred on the hole
                     "--hole-y: max(56px, calc(60px + var(--ask-top) - 50px));",  # just above the prompt
                     "filter: url(#ow-pull);",  # the travelling text is seen through the glass filter
                     "@media (prefers-reduced-motion: reduce) { .void-hole.is-feeding .void-ring { animation: none; } }"):
            self.assertIn(rule, css)
        dark = css.split('html[data-theme="dark"] {')[1].split("}")[0]
        self.assertIn("--hole-core: #000;", dark)  # its own look in each theme
        self.assertIn("--hole-core: #0b0b12;", css.split(":root {")[1].split("}")[0])

    def test_scripts_and_styles_carry_a_version_from_their_bytes(self):
        """The dismiss x did nothing after a rebuild, because app.js kept ?v=24 and the open tab
        ran the cached old script (max-age=300). The version is a hash of the file now: a changed file is a new URL."""
        html = self.server.dashboard_page({})
        for name in ("app.js", "style.css", "theme.js"):
            with open(os.path.join(views.STATIC_DIR, name), "rb") as f:
                want = hashlib.sha1(f.read()).hexdigest()[:10]
            self.assertIn("/static/{}?v={}".format(name, want), html)
        tmp = tempfile.mkdtemp()
        try:
            with open(os.path.join(tmp, "app.js"), "w") as f:
                f.write("one")
            old_dir = views.STATIC_DIR
            views.STATIC_DIR = tmp
            views.asset_v.cache_clear()
            first = views.asset_v("app.js")
            with open(os.path.join(tmp, "app.js"), "w") as f:
                f.write("two")
            views.asset_v.cache_clear()  # a rebuild restarts the process
            self.assertNotEqual(first, views.asset_v("app.js"))
        finally:
            views.STATIC_DIR = old_dir
            views.asset_v.cache_clear()
            shutil.rmtree(tmp)

    def test_nothing_handled_waits_under_the_prompt(self):
        """Under the prompt only the ideas the manager has not taken; answered ones are Need you
        info items, withdrawn ones are gone at once, taken and declined ones never show there."""
        self.inbox(("a question", "taken 11:55, task: handled by the manager (no task): a question"),
                   ("is the bridge up?", "answered 12:28, yes"),
                   ("not this one", "declined 12:00, out of scope"))
        self.t[0] += 30 * 60  # 12:30
        ideas = self.regions()[0]
        self.assertEqual(re.findall(r'<li class="(idea[^"]*)"', ideas), [])
        for gone in ("a question", "bridge up", "not this one", "data-note", "idea-x"):
            self.assertNotIn(gone, ideas)
        with open(os.path.join(os.path.dirname(views.__file__), "static", "app.js")) as f:
            js = f.read()
        self.assertNotIn("data-note-dismiss", js)
        self.assertNotIn("data-answer-open", js)


class QueueKeys(unittest.TestCase):
    def test_key_is_time_and_hash_of_project_and_text(self):
        q = data.decision_queue("- 17:56 | p | A\n- 17:56 | p | B\n- 18:00 | p | A\n")
        self.assertEqual([x["alone"] for x in q], [False, False, True])
        self.assertNotEqual(q[0]["key"], q[1]["key"])
        self.assertEqual(q[0]["key"][6:], q[2]["key"][6:])  # same project and text, other minute: same hash
        self.assertEqual(q[0]["key"], data.queue_key("17:56", "p", "A"))

    def test_decisions_mark_closes_its_own_line_only(self):
        q = data.decision_queue("- 17:56 | p | A\n- 17:56 | p | B\n")
        d = [{"project": "p", "text": data.stamp_decision("yes", "18:00", q[0]["key"])}]
        self.assertEqual([data.answered(x, d) for x in q], [True, False])
        legacy = [{"project": "p", "text": data.stamp_decision("yes", "18:00", "17:56")}]
        self.assertEqual([data.answered(x, legacy) for x in q], [False, False])
        lone = data.decision_queue("- 17:56 | p | A\n")
        self.assertTrue(data.answered(lone[0], legacy))


if __name__ == "__main__":
    unittest.main()
