"""Item 13: the UI must not start a claude process per request (each one takes the machine-wide credentials lock).
The bridge keeps one snapshot of `claude agents --json --all` refreshed by one thread (at most 8 runs a minute),
every route reads it, background workers' state comes from ~/.claude/jobs/<id>/state.json, capacity is computed in
process, PR lookups are single flight; the page polls once per tick, never while hidden.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import importlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bridge"))
sys.path.insert(0, os.path.join(HERE, "..", "app"))

ROWS = [{"name": "overwatch", "id": "e420e1b0", "sessionId": "e420e1b0-aaaa", "kind": "interactive", "status": "busy"},
        {"name": "w1", "id": "11111111", "sessionId": "11111111-bbbb", "kind": "background", "status": "busy",
         "state": "working"},
        {"name": "old", "id": "22222222", "sessionId": "22222222-cccc", "kind": "background", "state": "stopped"}]


class BridgeRateTest(unittest.TestCase):
    def setUp(self):
        import ow_bridge
        self.b = importlib.reload(ow_bridge)
        self.claude_runs = []
        self.other_runs = []
        self.b.log = lambda msg: None  # the bridge logs every claude run to stderr; quiet in tests
        self.jobs = tempfile.mkdtemp()
        self.b.JOBS_DIR = self.jobs
        lock = threading.Lock()

        def fake_run(argv, timeout=60, env=None, stdin=None):
            with lock:
                (self.claude_runs if argv[0] == self.b.CLAUDE else self.other_runs).append(argv)
            if argv[0] == self.b.CLAUDE:
                time.sleep(0.05)
                return 0, json.dumps(ROWS), ""
            if argv[0].endswith("vm_stat"):
                return 0, "Mach Virtual Memory Statistics: (page size of 16384 bytes)\nPages free: 100000.\n", ""
            if argv[0].endswith("sysctl"):
                return 0, str(36 * 1024 ** 3), ""
            return 1, "", ""
        self.b.run = fake_run

    def tearDown(self):
        shutil.rmtree(self.jobs)

    def concurrent(self, fn, n=50):
        errors, out = [], []

        def go():
            try:
                out.append(fn())
            except Exception as e:  # noqa: BLE001
                errors.append(e)
        ts = [threading.Thread(target=go) for _ in range(n)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(errors, [])
        return out

    def test_fifty_concurrent_requests_run_claude_zero_times(self):
        self.b.refresh_snapshot()  # what the refresher thread does, once
        self.assertEqual(len(self.claude_runs), 1)
        got = self.concurrent(lambda: self.b.agents(), 50) + self.concurrent(lambda: self.b.agents(True), 50)
        self.assertEqual(len(self.claude_runs), 1)  # zero extra runs for 100 requests
        self.assertEqual([s["name"] for s in got[0]], ["overwatch", "w1"])  # live = rows with a status
        self.assertEqual(len(got[-1]), 3)
        self.concurrent(self.b.do_capacity, 20)
        self.assertEqual(len(self.claude_runs), 1)
        self.assertEqual(sum(1 for a in self.other_runs if a[0].endswith("vm_stat")), 1)  # capacity computed once

    def test_no_reader_no_claude_runs(self):
        self.b.refresh_snapshot()
        self.b.SNAP["read"] = time.time() - self.b.AGENTS_IDLE_AFTER - 1  # nobody asked for two minutes
        self.b.AGENTS_EVERY = 0.05
        self.b._KICK.clear()
        stop = threading.Event()
        t = threading.Thread(target=self.b.refresher, args=(stop,), daemon=True)
        t.start()
        try:
            time.sleep(0.3)
            self.assertEqual(len(self.claude_runs), 1)  # idle: the refresher does not run the CLI
            self.b.agents()  # a page opens: it is served at once and wakes the refresher
            time.sleep(1.4)
            self.assertGreaterEqual(len(self.claude_runs), 2)
        finally:
            stop.set()
            self.b._KICK.set()
            t.join(3)
        self.assertFalse(t.is_alive())

    def test_requests_before_the_first_snapshot_wait_for_the_refresher(self):
        t = threading.Timer(0.2, self.b.refresh_snapshot)
        t.start()
        got = self.concurrent(lambda: self.b.agents(), 20)
        t.join()
        self.assertEqual(len(self.claude_runs), 1)
        self.assertTrue(all(len(x) == 2 for x in got))

    def test_the_ceiling_is_enforced_and_logged(self):
        for _ in range(12):
            self.b.claude_agents_run()
        self.assertEqual(len(self.claude_runs), self.b.AGENTS_MAX_PER_MIN)
        self.assertLessEqual(self.b.AGENTS_MAX_PER_MIN, 8)
        self.assertGreaterEqual(self.b.AGENTS_EVERY, 10)  # 6 a minute from the cadence, the ceiling covers kicks

    def test_a_failed_refresh_keeps_the_last_rows(self):
        self.b.refresh_snapshot()
        self.b.run = lambda *a, **k: (1, "", "credentials lock")
        self.b._RUNS.clear()
        self.b.refresh_snapshot()
        self.assertEqual(len(self.b.agents()), 2)
        self.assertIn("credentials lock", self.b.SNAP["error"])

    def test_job_state_files_overlay_background_rows(self):
        self.b.refresh_snapshot()
        d = os.path.join(self.jobs, "11111111")
        os.makedirs(d)
        with open(os.path.join(d, "state.json"), "w") as f:
            json.dump({"sessionId": "11111111-bbbb", "state": "stopped", "detail": "done"}, f)
        future = time.time() + 5
        os.utime(os.path.join(d, "state.json"), (future, future))
        self.assertEqual([s["name"] for s in self.b.agents()], ["overwatch"])  # the job ended after the snapshot
        with open(os.path.join(d, "state.json"), "w") as f:
            json.dump({"sessionId": "11111111-bbbb", "state": "waiting", "detail": "question"}, f)
        os.utime(os.path.join(d, "state.json"), (future + 1, future + 1))
        w1 = [s for s in self.b.agents() if s["name"] == "w1"][0]
        self.assertEqual((w1["status"], w1["detail"]), ("waiting", "question"))
        old = time.time() - 3600
        os.utime(os.path.join(d, "state.json"), (old, old))
        self.assertEqual([s for s in self.b.agents() if s["name"] == "w1"][0]["status"], "busy")  # older: snapshot wins
        self.assertEqual(len(self.claude_runs), 1)

    def test_no_route_runs_claude_per_request(self):
        import inspect
        src = inspect.getsource(self.b)
        self.assertEqual(src.count('run([CLAUDE, "agents"'), 1)  # only claude_agents_run
        self.assertNotIn("capacity.sh\")", src.split("def do_capacity")[1].split("def ")[0])
        self.assertNotIn("events.sh", src.split('ROUTES')[0].split("def do_capacity")[0][-200:])
        self.assertNotIn('"/events"', src)

    def test_pr_lookups_are_single_flight(self):
        calls = []

        def fake_run(argv, timeout=60, env=None, stdin=None):
            calls.append(argv)
            time.sleep(0.05)
            return 0, json.dumps({"number": 5, "state": "OPEN", "title": "t", "url": "u"}), ""
        self.b.run = fake_run
        self.b.ENV["GH_TOKEN"] = "example"  # else gh_env asks the credential helper first, one more call
        self.concurrent(lambda: self.b.pr_view("shop-ui", 5), 20)
        self.assertEqual(len(calls), 1)
        self.assertLessEqual(self.b.PR_OPEN_TTL, 60)


class LocklessEnvTest(unittest.TestCase):
    """A short-lived `claude agents` / `claude stop` / `claude rm` can exit holding ~/.config/anthropic/credentials.lock
    and orphan it for 60 s; those runs get ANTHROPIC_CONFIG_DIR=<empty dir>, launches and the relay never do."""

    def setUp(self):
        import ow_bridge
        self.b = importlib.reload(ow_bridge)
        self.b.log = lambda msg: None
        self.tmp = tempfile.mkdtemp()
        self.b.STATE = self.tmp
        self.b.WORKSPACE = self.tmp
        self.b.EMPTY_ANTHROPIC_DIR = os.path.join(self.tmp, "anthropic-empty")
        self.b.JOBS_DIR = os.path.join(self.tmp, "jobs")
        os.makedirs(os.path.join(self.tmp, "prompts"))
        self.calls = []

        def fake_run(argv, timeout=60, env=None, stdin=None):
            self.calls.append((argv, env))
            if argv[0] == self.b.CLAUDE and argv[1] == "agents":
                return 0, json.dumps(ROWS), ""
            return 1, "", "fake failure"
        self.b.run = fake_run

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def env_of(self, pred):
        hits = [env for argv, env in self.calls if pred(argv)]
        self.assertEqual(len(hits), 1, self.calls)
        return hits[0] or {}

    def test_agents_and_stop_rm_run_without_the_real_profile(self):
        self.b.refresh_snapshot()
        env = self.env_of(lambda a: a[1:2] == ["agents"])
        self.assertEqual(env.get("ANTHROPIC_CONFIG_DIR"), self.b.EMPTY_ANTHROPIC_DIR)
        self.assertNotIn("CLAUDE_CONFIG_DIR", set(env) - set(os.environ))  # that one would move ~/.claude
        for verb in ("stop", "rm"):
            with self.assertRaises(self.b.BridgeError):  # the fake claude fails; the env is what counts
                self.b.do_stop_rm(verb, {"id": "11111111"})
            env = self.env_of(lambda a, v=verb: a[1:2] == [v])
            self.assertEqual(env.get("ANTHROPIC_CONFIG_DIR"), self.b.EMPTY_ANTHROPIC_DIR)

    def test_launch_and_relay_keep_the_real_profile(self):
        self.b.refresh_snapshot()
        self.assertNotIn("ANTHROPIC_CONFIG_DIR", self.b.ENV)  # never module wide
        with self.assertRaises(self.b.BridgeError):
            self.b.do_launch({"name": "w9", "repo": self.tmp, "prompt": "do it"})
        env = self.env_of(lambda a: a[0].endswith("launch-worker.sh"))
        self.assertNotIn("ANTHROPIC_CONFIG_DIR", env)
        self.assertEqual(env.get("OW_WORKER_MODEL"), self.b.MODELS[0])
        self.b.socket_of = lambda row: "uds:/tmp/cc-socks/1.sock"  # the relay only runs for a live socket
        with self.assertRaises(self.b.BridgeError):  # no SendMessage result in the fake output
            self.b.do_send({"to": "w1", "text": "hello"})
        env = self.env_of(lambda a: "-p" in a)
        self.assertNotIn("ANTHROPIC_CONFIG_DIR", env)
        self.assertNotIn("ANTHROPIC_CONFIG_DIR", os.environ)  # env=None means the module ENV, checked above

    def test_startup_creates_and_empties_the_dir(self):
        d = self.b.EMPTY_ANTHROPIC_DIR
        self.b.ensure_empty_anthropic_dir()
        self.assertEqual(os.listdir(d), [])
        os.makedirs(os.path.join(d, "configs"))
        with open(os.path.join(d, "active_config"), "w") as f:
            f.write("x")
        logged = []
        self.b.log = logged.append
        self.b.ensure_empty_anthropic_dir()
        self.assertEqual(os.listdir(d), [])
        self.assertIn("was not empty", logged[0])
        self.assertTrue(os.path.isdir(d))

    def test_startup_never_empties_a_dir_it_did_not_name(self):
        other = os.path.join(self.tmp, "somewhere-else")
        os.makedirs(other)
        open(os.path.join(other, "keep"), "w").close()
        self.b.EMPTY_ANTHROPIC_DIR = other
        self.b.ensure_empty_anthropic_dir()
        self.assertEqual(os.listdir(other), ["keep"])

    def test_main_prepares_the_dir_before_serving(self):
        import inspect
        src = inspect.getsource(self.b.main)
        self.assertLess(src.index("ensure_empty_anthropic_dir()"), src.index("ThreadingHTTPServer"))
        self.assertLess(src.index("ensure_empty_anthropic_dir()"), src.index("refresher"))


class PagePollingTest(unittest.TestCase):
    def test_one_request_per_tick_paused_while_hidden_with_back_off(self):
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            js = f.read()
        self.assertIn("var TICK = 10000, HIDDEN_TICK = 30000, MAX_TICK = 120000;", js)
        self.assertNotIn("setInterval(refresh", js)
        self.assertNotIn("notifyPoll", js)  # the notification check rides on the page refresh
        self.assertIn('headers["X-OW-Since"] = snapId', js)
        tick = js.split("var tick = function ()")[1].split("var schedule")[0]
        self.assertIn('if (visible && hasLive) job = pageTick;', tick)
        self.assertIn("else if (snapId && (visible || alerting())) job = notifyTick;", tick)  # hidden: notifications only
        self.assertIn("var alerting = function () { return notifyOn() || soundOn(); };", js)  # or the sound alert
        self.assertIn("Math.min(Math.max(delay, TICK) * 2, MAX_TICK)", tick)
        # the console tail: every 5 s; every 2 s only while a sent line waits for the transcript, at most 2 minutes
        #
        self.assertIn("scheduleStream(echoes.some(hurry) ? 2000 : 5000);", js)
        self.assertIn("Date.now() - x.at < 120000", js)

    def test_the_refresh_response_carries_the_notifications(self):
        import server
        server = importlib.reload(server)
        a = server.remember({"tasks": {"t": "running"}, "needs": {}, "pool": "running"})
        b = server.remember({"tasks": {"t": "running"}, "needs": {"queue 10:00 #ab12": {
            "task": "t", "kind": "question", "text": "which way?"}}, "pool": "needs"})
        c = server.remember({"tasks": {"t": "done"}, "needs": {}, "pool": "idle"})
        h = server.Handler.__new__(server.Handler)
        h.headers = {"X-OW-Since": a}
        server._page_snap.id = b
        ev = json.loads(h.refresh_events()["X-OW-Events"])
        self.assertEqual([e["title"] for e in ev], ["Need you: t"])
        h.headers = {"X-OW-Since": a}
        server._page_snap.id = c
        self.assertEqual(json.loads(h.refresh_events()["X-OW-Events"]), [])  # a task moving to Done is silent
        h.headers = {}
        self.assertIsNone(h.refresh_events())  # a normal page load carries nothing extra


if __name__ == "__main__":
    unittest.main()
