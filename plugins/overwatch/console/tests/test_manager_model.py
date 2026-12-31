"""Settings > Manager > Model: a running manager keeps the model it started with. The State line names that model
(the manager's transcript through the bridge, else the ledger's Manager line); when the saved manager_model differs,
the Manager block says the change applies only after a restart and offers one (POST /manager/restart through the
bridge, overwatch-manager restart in the background); otherwise nothing changes.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import importlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bridge"))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import data  # noqa: E402
import views  # noqa: E402

from test_manager_cmd import MANAGER, status  # noqa: E402
from test_v6_images import PROJECTS  # noqa: E402

LEDGER = """# Overwatch ledger

## Manager

- session: overwatch, id e420e1b0 (ListAgents ref fef1f6), interactive, permission mode auto, model Fable 5.2, took over
- previous manager: overwatch e4c31a8c (Opus 5.6 from 09:17)

## Live sessions
"""


class Helpers(unittest.TestCase):
    def test_same_model_by_id_or_label(self):
        self.assertTrue(data.same_model("claude-fable-5-2", "Fable 5.2"))
        self.assertTrue(data.same_model("claude-opus-5-6", "claude-opus-5-6"))
        self.assertTrue(data.same_model("claude-haiku-5-5-20261001", "claude-haiku-5-5"))
        self.assertFalse(data.same_model("claude-opus-5-6", "Fable 5.2"))
        self.assertFalse(data.same_model("claude-opus-5-6", "claude-opus-5-1"))

    def test_ledger_model_of_the_session_bullet_only(self):
        sec = data.sections(LEDGER)
        self.assertEqual(data.ledger_manager_model(sec), "Fable 5.2")
        self.assertEqual(data.ledger_manager_model(sec, "e420e1b0"), "Fable 5.2")
        self.assertEqual(data.ledger_manager_model(sec, "e420e1b0-0000-0000"), "Fable 5.2")
        # a booting manager whose id the ledger does not carry yet: the line is the previous manager's
        self.assertEqual(data.ledger_manager_model(sec, "e47caef1"), "")
        # the previous manager's model on the next bullet never counts
        self.assertEqual(data.ledger_manager_model(data.sections(LEDGER.replace(", model Fable 5.2", "")), "e420e1b0"), "")
        self.assertEqual(data.ledger_manager_model({}), "")
        self.assertEqual(data.ledger_manager_model(data.sections(LEDGER.replace("model Fable 5.2", "model claude-opus-5-6"))),
                         "claude-opus-5-6")


class View(unittest.TestCase):
    def view(self, st, running, saved="claude-opus-5-6"):
        import settings as cfg
        empty = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, empty)
        s = cfg.load(empty)[0]
        s["manager_model"] = saved
        return views.settings_view({"settings": s, "settings_error": "", "manager_status": st,
                                    "manager_status_error": "", "manager_running_model": running})

    def block(self, html):
        i = html.index('id="set-manager-session"')
        return html[i:html.index("</section>", i)]

    def live(self, st, running, saved="claude-opus-5-6"):
        """The inner html of the live region "manager" as views.live() recorded it."""
        views.collect_regions()
        self.addCleanup(setattr, views._regions, "got", None)  # stop recording for the next test
        self.view(st, running, saved)
        return dict((k, h) for k, _, h in views.collected_regions())["manager"]

    def test_state_line_names_the_running_model(self):
        b = self.block(self.view(status("running in tmux"), "claude-fable-5-2", saved="claude-fable-5-2"))
        self.assertIn("overwatch e420e1b0 runs on Fable 5.2 in the tmux session overwatch-manager.", b)
        b = self.block(self.view(status("live session"), "Fable 5.2", saved="claude-fable-5-2"))
        self.assertIn("overwatch e420e1b0 runs on Fable 5.2 outside tmux;", b)
        b = self.block(self.view(status("booting", id="e47caef1"), "claude-opus-5-6"))
        self.assertIn("A new manager is starting on Opus 5.6 in the tmux session overwatch-manager;", b)
        # unknown model: the line as before
        b = self.block(self.view(status("running in tmux"), ""))
        self.assertIn("overwatch e420e1b0 runs in the tmux session overwatch-manager.", b)

    def test_same_model_keeps_the_block_as_it_was(self):
        for running in ("claude-fable-5-2", "Fable 5.2"):
            b = self.block(self.view(status("running in tmux"), running, saved="claude-fable-5-2"))
            self.assertNotIn("Restart needed", b)
            self.assertNotIn("/manager/restart", b)
            self.assertEqual(re.findall(r'action="(/manager/[a-z-]+)"', b), ["/manager/stop", "/manager/stop"])
        self.assertIn("Used from the next start.", b)

    def test_a_different_saved_model_says_restart_and_offers_it(self):
        live = self.live(status("running in tmux"), "claude-fable-5-2", saved="claude-opus-5-6")
        self.assertIn("Restart needed", live)  # inside the live region: it follows a model change and the restart
        self.assertIn("Saved but not running yet: model Opus 5.6 (runs Fable 5.2).", live)
        self.assertEqual(re.findall(r'action="(/manager/[a-z-]+)"', live), ["/manager/stop", "/manager/stop", "/manager/restart"])  # Stop and Force stop on the State row
        form = live.split('action="/manager/restart"')[1].split("</form>")[0]
        self.assertIn('<input type="hidden" name="back" value="/settings">', form)
        self.assertIn("Wrap up and restart", form)
        self.assertIn("then a new manager starts with the saved settings", form)
        restart = live[live.index('data-set-row="manager_restart"'):]
        self.assertIn('<details class="reveal confirm"><summary class="btn btn-primary btn-sm">Restart manager to apply</summary>', restart)
        self.assertNotIn("btn-danger", restart.split("</details>")[0])  # nothing is lost: wrap-up first
        # the row sits right after the State line, before any stray fork row
        self.assertLess(live.index('data-set-row="manager_state"'), live.index('data-set-row="manager_restart"'))

    def test_states_that_cannot_restart_from_here_say_what_to_do(self):
        b = self.live(status("live session"), "claude-fable-5-2")
        self.assertIn("Saved but not running yet: model Opus 5.6 (runs Fable 5.2).", b)
        self.assertIn("wrap it up in its own terminal, then Start here", b)
        self.assertNotIn("/manager/restart", b)
        b = self.live(status("booting", id="e47caef1"), "claude-fable-5-2")
        self.assertIn("restart it once it has taken over", b)
        self.assertNotIn("/manager/restart", b)

    def test_no_notice_without_a_running_model(self):
        for st, running in ((status("not running"), ""), (status("degraded"), ""), (status("running in tmux"), ""),
                            (None, "claude-fable-5-2")):
            b = self.block(self.view(st, running))
            self.assertNotIn("Restart needed", b, st)
            self.assertNotIn("/manager/restart", b, st)


class Server(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        for name, text in (("projects.md", PROJECTS), ("ledger.md", LEDGER),
                           ("settings.json", '{"manager_model": "claude-opus-5-6"}')):
            with open(os.path.join(self.dir, name), "w") as f:
                f.write(text)
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        self.st = status("running in tmux")
        self.facts = {"e420e1b0": {"model": "claude-fable-5-2"}}
        self.posted = []

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": [MANAGER]}
            if path == "/manager/status":
                return self.st
            if path == "/manager/restart":
                self.posted.append((path, body))
                return {"ok": True, "output": "restarting: the manager wraps up, then a new one starts on the saved model"}
            if path.startswith("/facts"):
                key = path.split("keys=")[1].split("%2C")[0]
                return {"facts": {key: self.facts.get(key)} if key in self.facts else {}}
            if path == "/capacity":
                return {"text": ""}
            if path == "/repos":
                return {"repos": []}
            if path.startswith("/prs"):
                return {"prs": {}}
            return {}
        self.server.bridge = fake
        self.server.bridge_cached = lambda path, timeout=60: fake(path)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def ledger(self):
        return data.sections(LEDGER)

    def test_running_model_from_the_transcript_then_the_ledger(self):
        run = self.server.running_manager_model
        self.assertEqual(run(self.st, self.ledger()), "claude-fable-5-2")
        self.facts = {"e420e1b0": {"model": "claude-sonnet-5-6"}}  # the transcript wins over the ledger
        self.assertEqual(run(self.st, self.ledger()), "claude-sonnet-5-6")
        for f in ({}, {"e420e1b0": {"model": "<synthetic>"}}, {"e420e1b0": {"model": ""}}):
            self.facts = f
            self.assertEqual(run(self.st, self.ledger()), "Fable 5.2", f)
        self.assertEqual(run(status("running in tmux", id="e47caef1"), self.ledger()), "")  # ledger of another id
        for st in (None, status("not running"), status("degraded"), status("stopping", id="e420e1b0")):
            self.assertEqual(run(st, self.ledger()), "", st)

    def test_settings_page_shows_the_restart_when_the_models_differ(self):
        page = self.server.settings_page({})
        self.assertIn("runs on Fable 5.2 in the tmux session", page)
        self.assertIn("Saved but not running yet: model Opus 5.6 (runs Fable 5.2).", page)
        self.assertIn('action="/manager/restart"', page)
        self.facts = {"e420e1b0": {"model": "claude-opus-5-6"}}
        page = self.server.settings_page({})
        self.assertIn("runs on Opus 5.6 in the tmux session", page)
        self.assertNotIn("Restart needed", page)
        self.assertNotIn('action="/manager/restart"', page)

    def test_restart_route_posts_to_the_bridge(self):
        self.assertIs(self.server.POST_ROUTES["/manager/restart"], self.server.act_manager_restart)
        loc = self.server.act_manager_restart({"back": ["/settings"]})
        self.assertEqual(self.posted, [("/manager/restart", {})])
        self.assertTrue(loc.startswith("/settings?"))
        self.assertIn("restarting", loc)


class Bridge(unittest.TestCase):
    def setUp(self):
        import ow_bridge
        self.b = importlib.reload(ow_bridge)
        self.b.log = lambda msg: None
        self.dir = tempfile.mkdtemp()
        self.b.STOP_LOG = os.path.join(self.dir, "stop.log")
        self.launched = []
        launched = self.launched

        class FakePopen:
            def __init__(self, argv, **kw):
                launched.append((argv, kw))
        self.b.subprocess = type("S", (), {"Popen": FakePopen, "DEVNULL": subprocess.DEVNULL})

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_restart_runs_detached_only_for_a_manager_in_tmux(self):
        for state in ("live session", "not running", "booting", "stopping", "degraded"):
            self.b.manager_status = lambda s=state: {"state": s}
            with self.assertRaises(self.b.BridgeError) as cm:
                self.b.do_manager_restart({})
            self.assertEqual((cm.exception.status, cm.exception.code), (409, "refused"), state)
        self.assertEqual(self.launched, [])
        self.b.manager_status = lambda: {"state": "running in tmux"}
        self.b.ENV["ANTHROPIC_CONFIG_DIR"] = "/tmp/should-not-leak"
        try:
            got = self.b.do_manager_restart({})
        finally:
            self.b.ENV.pop("ANTHROPIC_CONFIG_DIR", None)
        ((argv, kw),) = self.launched
        self.assertEqual(argv, [self.b.MANAGER_CMD, "restart"])
        self.assertTrue(kw["start_new_session"])  # outlives a bridge restart
        self.assertNotIn("ANTHROPIC_CONFIG_DIR", kw["env"])  # the new manager needs the real profile
        self.assertTrue(got["ok"])
        with open(self.b.STOP_LOG) as f:
            self.assertIn("overwatch-manager restart", f.read())

    def test_wrapup_stop_still_runs_detached(self):
        self.b.manager_status = lambda: {"state": "running in tmux"}
        self.b.do_manager_stop({})
        ((argv, kw),) = self.launched
        self.assertEqual(argv, [self.b.MANAGER_CMD, "stop"])
        self.assertTrue(kw["start_new_session"])

    def test_route_is_wired(self):
        with open(os.path.join(HERE, "..", "bridge", "ow_bridge.py")) as f:
            src = f.read()
        self.assertIn('"/manager/restart": lambda: do_manager_restart(body)', src)


class LaunchRecord(unittest.TestCase):
    """"Restart manager to apply" whenever a saved value differs from what the running manager was
    started with: the model (its transcript) and compaction (bin/start.sh's manager-launch.json)."""

    def live(self, settings_, launch, running="claude-opus-5-6", st=None):
        import settings as cfg
        views.collect_regions()
        self.addCleanup(setattr, views._regions, "got", None)
        s = dict(cfg.defaults(), **settings_)
        views.settings_view({"settings": s, "settings_error": "", "manager_status": st or status("running in tmux"),
                             "manager_status_error": "", "manager_running_model": running, "manager_launch": launch})
        return dict((k, h) for k, _, h in views.collected_regions())["manager"]

    def test_a_compaction_that_differs_offers_the_restart(self):
        launch = {"model": "claude-opus-5-6", "compact_tokens": 0, "at": "2026-10-28 09:00"}
        self.assertNotIn("manager_restart", self.live({}, launch))
        b = self.live({"manager_compact_tokens": 200000}, launch)
        self.assertIn("Saved but not running yet: compaction 200k tokens.", b)
        self.assertIn('action="/manager/restart"', b)
        self.assertNotIn("manager_restart", self.live({"manager_compact_tokens": 200000}, dict(launch, compact_tokens=200000)))

    def test_no_launch_record_compares_the_model_only(self):
        self.assertNotIn("manager_restart", self.live({"manager_compact_tokens": 200000}, None))

    def test_not_running_never_asks_for_a_restart(self):
        launch = {"model": "claude-opus-5-6", "compact_tokens": 0}
        self.assertNotIn("manager_restart", self.live({"manager_compact_tokens": 200000}, launch, st=status("not running")))

    def test_the_manager_section_holds_compaction_and_a_console_button_and_no_advisor(self):
        import settings as cfg
        html = views.settings_view({"settings": cfg.defaults(), "manager_status": status("running in tmux")})
        block = html[html.index('id="set-manager-session"'):html.index("</section>", html.index('id="set-manager-session"'))]
        self.assertIn('<select id="s-manager_compact_tokens" name="manager_compact_tokens" form="settings-form"', block)
        self.assertNotIn("advisor", html.lower())  # the manager inherits advisorModel from ~/.claude/settings.json
        state = block.split('data-set-row="manager_state"')[1].split('data-set-row=')[0]
        self.assertIn('<a class="btn btn-glass btn-sm" href="/manager">Console</a>', state)  # one row: status left, buttons right
        self.assertLess(state.index("Force stop"), state.index('href="/manager">Console'))
        self.assertEqual(block.count('href="/manager">Console'), 1)
        self.assertNotIn("set-link", html)  # the old text link above the section is gone

    def test_the_server_reads_the_launch_record_only_for_a_running_manager(self):
        import importlib
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        os.environ["OW_STATE"] = d
        self.addCleanup(os.environ.pop, "OW_STATE", None)
        import server
        server = importlib.reload(server)
        with open(os.path.join(d, "manager-launch.json"), "w") as f:
            f.write('{"model": "claude-opus-5-6", "compact_tokens": 150000}')
        self.assertEqual(server.manager_launch(status("running in tmux"))["compact_tokens"], 150000)
        self.assertIsNone(server.manager_launch(status("not running")))
        with open(os.path.join(d, "manager-launch.json"), "w") as f:
            f.write("not json")
        self.assertIsNone(server.manager_launch(status("running in tmux")))


class Script(unittest.TestCase):
    def test_saving_the_manager_model_refreshes_the_manager_block_at_once(self):
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            js = f.read()
        self.assertIn('if (/^manager_(model|compact_tokens)$/.test(el.name) && window.__owRefreshSoon) window.__owRefreshSoon();', js)
        self.assertIn("window.__owRefreshSoon = function () { if (hasLive && !inflight) schedule(150); };", js)


if __name__ == "__main__":
    unittest.main()
