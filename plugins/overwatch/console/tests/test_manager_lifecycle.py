"""One manager at most, a dead manager never shown, and the relay never resuming a dead session: the bridge's
liveness (pid gone = not live), roles (owsessions: manager, stray fork), the /send guard (ONE live session, sent to
its unix socket, never to a name), the watchdog stray and boot checks, POST /manager/stop and /manager/remove-fork.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import importlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bridge"))

LEDGER = """# Overwatch ledger

## Manager

- session: overwatch, id e4947120 (ListAgents ref feb2e7), interactive in tmux overwatch-manager
- previous manager: overwatch e4db96a0 (died)

## Live sessions
"""
LIVE_PID = os.getpid()


def dead_pid():
    p = subprocess.Popen(["true"])
    p.wait()
    return p.pid


def row(name, sid, kind="background", status="idle", **kw):
    d = {"name": name, "sessionId": sid + "-0000-0000", "id": sid, "kind": kind, "startedAt": "1792789428316"}
    if status:
        d["status"] = status
    d.update(kw)
    return d


MANAGER = row("overwatch", "e4947120", "interactive", pid=str(LIVE_PID))
WORKER = row("ow-worker", "e4d1d52d", status="busy", state="working", pid=str(LIVE_PID))
FORK = row("overwatch (2)", "e49d5988", status="waiting", state="blocked", pid=str(LIVE_PID))


class Base(unittest.TestCase):
    def setUp(self):
        import ow_bridge
        self.b = importlib.reload(ow_bridge)
        self.b.log = lambda msg: None
        self.dir = tempfile.mkdtemp(prefix="owlc")
        self.b.STATE = self.dir
        self.b.WORKSPACE = self.dir
        self.b.JOBS_DIR = os.path.join(self.dir, "jobs")
        self.b.EMPTY_ANTHROPIC_DIR = os.path.join(self.dir, "anthropic-empty")
        self.b.SOCK_DIR = os.path.join(self.dir, "socks")
        os.makedirs(self.b.SOCK_DIR)
        with open(os.path.join(self.dir, "ledger.md"), "w") as f:
            f.write(LEDGER)
        self.socks = []
        self.calls = []
        self.relay_out = ""

        def fake_run(argv, timeout=60, env=None, stdin=None):
            self.calls.append({"argv": argv, "env": env, "stdin": stdin})
            return 0, self.relay_out, ""
        self.b.run = fake_run

    def tearDown(self):
        for s in self.socks:
            s.close()
        shutil.rmtree(self.dir)

    def snapshot(self, rows):
        with self.b.SNAP_COND:
            self.b.SNAP.update(rows=rows, at=time.time(), error="", read=time.time())

    def listen(self, pid):
        """A real unix socket at <SOCK_DIR>/<pid>.sock, like a live claude session's."""
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.bind(os.path.join(self.b.SOCK_DIR, "{}.sock".format(pid)))
        self.socks.append(s)
        return "uds:" + os.path.join(self.b.SOCK_DIR, "{}.sock".format(pid))

    def job(self, sid, flags):
        d = os.path.join(self.b.JOBS_DIR, sid[:8])
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "state.json"), "w") as f:
            json.dump({"sessionId": sid, "respawnFlags": flags}, f)

    def relays(self):
        return [c for c in self.calls if "-p" in c["argv"]]

    def sent_ok(self, to):
        """stream-json of a relay whose one SendMessage named `to` and succeeded."""
        return "\n".join(json.dumps(x) for x in (
            {"message": {"content": [{"type": "tool_use", "id": "t1", "name": "SendMessage",
                                      "input": {"to": to, "message": "m"}}]}},
            {"message": {"content": [{"type": "tool_result", "tool_use_id": "t1",
                                      "content": [{"type": "text", "text": json.dumps({"success": True, "msg_id": "x"})}]}]}}))


class Liveness(Base):
    def test_a_row_whose_pid_is_gone_is_not_live(self):
        self.snapshot([dict(MANAGER, pid=str(dead_pid())), WORKER])
        self.assertEqual([s["name"] for s in self.b.agents()], ["ow-worker"])
        gone = [s for s in self.b.agents(True) if s["name"] == "overwatch"][0]
        self.assertEqual((gone.get("status"), gone["state"]), (None, "dead"))

    def test_roles_manager_and_stray_forks(self):
        self.job(FORK["sessionId"], ["--fork-session", "--resume", "/p/e4db96a0-4c20.jsonl", "--name", "overwatch (2)"])
        stopped = row("overwatch", "e47809b0", status=None, state="stopped")
        self.snapshot([MANAGER, WORKER, FORK, stopped])
        roles = {s["id"]: s["role"] for s in self.b.agents(True)}
        self.assertEqual(roles, {"e4947120": "manager", "e4d1d52d": "", "e49d5988": "stray", "e47809b0": "stray"})
        self.assertEqual([s["id"] for s in self.b.agents()], ["e4947120", "e4d1d52d", "e49d5988"])  # live, role says stray


class RelayGuard(Base):
    """A dead name never reaches SendMessage: the relay runs only for ONE live session and names its socket."""

    def test_dead_manager_with_its_tmux_left_is_refused_and_no_relay_runs(self):
        self.snapshot([row("overwatch", "e4db96a0", "interactive", pid=str(dead_pid())), WORKER])
        with self.assertRaises(self.b.BridgeError) as cm:
            self.b.do_send({"to": "overwatch", "text": "INBOX 23:59: hello"})
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "not_live"))
        self.assertIn("the manager is not running; the line is saved and taken at its next pass", cm.exception.message)
        self.assertEqual(self.relays(), [])

    def test_a_row_with_a_status_but_an_ended_state_is_not_the_manager(self):
        self.snapshot([dict(MANAGER, state="stopped")])
        self.listen(LIVE_PID)
        with self.assertRaises(self.b.BridgeError) as cm:
            self.b.do_send({"to": "overwatch", "text": "x"})
        self.assertEqual(cm.exception.code, "not_live")
        self.assertEqual(self.relays(), [])

    def test_a_stray_fork_or_a_stopped_name_is_never_a_target(self):
        stopped = row("overwatch", "e47809b0", status=None, state="stopped")
        self.snapshot([FORK, stopped])
        self.listen(LIVE_PID)
        for to in ("overwatch", "overwatch (2)", "e49d5988", "e47809b0"):
            with self.assertRaises(self.b.BridgeError, msg=to) as cm:
                self.b.do_send({"to": to, "text": "x"})
            self.assertIn(cm.exception.status, (400, 409), to)  # "overwatch (2)" is not even a valid name here
        self.assertEqual(self.relays(), [])

    def test_live_manager_is_sent_to_its_socket_never_by_name(self):
        self.snapshot([MANAGER, WORKER])
        addr = self.listen(LIVE_PID)
        self.relay_out = self.sent_ok(addr)
        got = self.b.do_send({"to": "overwatch", "text": "about overwatch"})
        self.assertEqual((got["to"], got["id"], got["address"]), ("overwatch", "e4947120", addr))
        (relay,) = self.relays()
        self.assertIn("to = {} and message".format(json.dumps(addr)), relay["stdin"])
        self.assertNotIn('to = "overwatch"', relay["stdin"])
        self.assertNotIn("ANTHROPIC_CONFIG_DIR", relay["env"] or {})  # the relay keeps the real profile
        self.assertEqual(self.b.do_send({"to": "e4947120", "text": "x"})["address"], addr)  # by id: the same session

    def test_boot_gap_sends_to_the_new_interactive_manager(self):
        new = row("overwatch", "11112222", "interactive", pid=str(LIVE_PID))  # ledger still names e4947120
        self.snapshot([new])
        addr = self.listen(LIVE_PID)
        self.relay_out = self.sent_ok(addr)
        self.assertEqual(self.b.do_send({"to": "overwatch", "text": "x"})["id"], "11112222")

    def test_live_session_without_a_socket_is_refused(self):
        self.snapshot([MANAGER])
        with self.assertRaises(self.b.BridgeError) as cm:
            self.b.do_send({"to": "overwatch", "text": "x"})
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "not_live"))
        self.assertIn("no message socket", cm.exception.message)
        self.assertEqual(self.relays(), [])

    def test_a_relay_that_addresses_anything_else_fails(self):
        self.snapshot([MANAGER])
        self.listen(LIVE_PID)
        self.relay_out = self.sent_ok("overwatch")
        with self.assertRaises(self.b.BridgeError) as cm:
            self.b.do_send({"to": "overwatch", "text": "x"})
        self.assertEqual(cm.exception.status, 502)
        self.assertIn("instead of uds:", cm.exception.message)

    def test_a_worker_by_name_needs_exactly_one_live_match(self):
        self.snapshot([WORKER, dict(WORKER, sessionId="b0000000-1", id="b0000000")])
        self.listen(LIVE_PID)
        with self.assertRaises(self.b.BridgeError) as cm:
            self.b.do_send({"to": "ow-worker", "text": "x"})
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "ambiguous"))
        self.snapshot([WORKER])
        addr = "uds:" + os.path.join(self.b.SOCK_DIR, "{}.sock".format(LIVE_PID))
        self.relay_out = self.sent_ok(addr)
        self.assertEqual(self.b.do_send({"to": "ow-worker", "text": "x"})["address"], addr)

    def test_the_http_reply_carries_the_code(self):
        import http.client
        import threading
        from http.server import ThreadingHTTPServer
        self.snapshot([])
        self.b.TOKEN = "word"
        srv = ThreadingHTTPServer(("127.0.0.1", 0), self.b.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=10)
        c.request("POST", "/send", json.dumps({"to": "overwatch", "text": "x"}),
                  {"Content-Type": "application/json", "X-OW-Bridge": "word"})
        r = c.getresponse()
        body = json.loads(r.read())
        c.close()
        self.assertEqual((r.status, body["code"]), (409, "not_live"))


class WatchdogStrays(Base):
    def setUp(self):
        super().setUp()
        self.b.manager_status = lambda: self.status
        self.status = None
        self.b.session_facts = lambda key, rows=None: {"crons": {"armed": [], "last_event": 0}}

    def test_a_stray_fork_is_an_alert_naming_its_id(self):
        self.snapshot([MANAGER, FORK])
        c = self.b.check_strays(self.b.agents(True), time.time())
        self.assertEqual((c["ok"], c["level"]), (False, "alert"))
        self.assertIn("stray fork of the manager: overwatch (2) e49d5988", c["finding"])
        self.snapshot([MANAGER, WORKER])
        self.assertTrue(self.b.check_strays(self.b.agents(True), time.time())["ok"])

    def test_a_second_live_interactive_manager_name_is_a_warning(self):
        self.snapshot([MANAGER, row("overwatch", "99998888", "interactive", pid=str(LIVE_PID))])
        c = self.b.check_strays(self.b.agents(True), time.time())
        self.assertEqual((c["ok"], c["level"]), (False, "warn"))

    def test_boot_is_not_an_alert(self):
        self.snapshot([])  # the ledger still names e4947120; a new manager boots in the tmux session
        rows = self.b.agents(True)
        self.assertEqual(self.b.check_crons(rows, time.time())["level"], "alert")
        self.status = {"state": "booting"}
        self.assertTrue(self.b.check_crons(rows, time.time(), self.status)["ok"])

    def test_a_fresh_manager_without_crons_gets_a_grace_period(self):
        now = time.time()
        self.snapshot([dict(MANAGER, startedAt=str(int((now - 120) * 1000)))])
        self.assertTrue(self.b.check_crons(self.b.agents(True), now)["ok"])
        self.snapshot([dict(MANAGER, startedAt=str(int((now - 3600) * 1000)))])
        self.assertEqual(self.b.check_crons(self.b.agents(True), now)["level"], "alert")


class StopAndRemove(Base):
    def test_remove_fork_stops_and_removes_only_a_stray_lockless(self):
        self.snapshot([MANAGER, WORKER, FORK])
        got = self.b.do_remove_fork({"id": "e49d5988"})
        self.assertEqual(got["id"], "e49d5988")
        verbs = [(c["argv"][1:], c["env"].get("ANTHROPIC_CONFIG_DIR")) for c in self.calls]
        self.assertEqual(verbs, [(["stop", "e49d5988"], self.b.EMPTY_ANTHROPIC_DIR),
                                 (["rm", "e49d5988"], self.b.EMPTY_ANTHROPIC_DIR)])
        for key in ("e4947120", "e4d1d52d"):  # the manager and a worker are never forks
            with self.assertRaises(self.b.BridgeError) as cm:
                self.b.do_remove_fork({"id": key})
            self.assertEqual(cm.exception.status, 404)

    def test_remove_fork_skips_stop_for_a_stopped_one_and_refuses_interactive(self):
        self.snapshot([MANAGER, row("overwatch", "e47809b0", status=None, state="stopped"),
                       row("overwatch (3)", "44445555", "interactive", pid=str(LIVE_PID))])
        self.b.do_remove_fork({"id": "e47809b0"})
        self.assertEqual([c["argv"][1:] for c in self.calls], [["rm", "e47809b0"]])
        with self.assertRaises(self.b.BridgeError) as cm:
            self.b.do_remove_fork({"id": "44445555"})
        self.assertEqual(cm.exception.status, 409)

    def test_start_and_force_stop_refusals_are_409(self):
        self.b.run = lambda argv, timeout=60, env=None, stdin=None: (3, "manager already live: overwatch e4947120", "")
        for fn in (lambda: self.b.do_manager_start({}), lambda: self.b.do_manager_stop({"force": True})):
            with self.assertRaises(self.b.BridgeError) as cm:
                fn()
            self.assertEqual((cm.exception.status, cm.exception.code), (409, "refused"))

    def test_wrapup_stop_runs_detached_only_for_a_manager_in_tmux(self):
        launched = []

        class FakePopen:
            def __init__(self, argv, **kw):
                launched.append((argv, kw))
        self.b.subprocess = type("S", (), {"Popen": FakePopen, "DEVNULL": subprocess.DEVNULL})
        self.b.STOP_LOG = os.path.join(self.dir, "stop.log")
        for state in ("live session", "not running", "booting"):
            self.b.manager_status = lambda s=state: {"state": s}
            with self.assertRaises(self.b.BridgeError) as cm:
                self.b.do_manager_stop({})
            self.assertEqual(cm.exception.status, 409, state)
        self.assertEqual(launched, [])
        self.b.manager_status = lambda: {"state": "running in tmux"}
        self.b.do_manager_stop({})
        ((argv, kw),) = launched
        self.assertEqual(argv[1:], ["stop"])
        self.assertTrue(kw["start_new_session"])
        self.assertNotIn("ANTHROPIC_CONFIG_DIR", kw["env"])


if __name__ == "__main__":
    unittest.main()
