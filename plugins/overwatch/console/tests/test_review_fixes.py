"""The 2026-10-26 review fixes: the cross-origin guard checks the port, a relay that ran is never retried, a page says
when it is incomplete (facts, watchdog, projects.md), Launch again reports a row that did not move, the bridge
accepts every claude-* model, the facts cache is bounded, a ticket request cannot be doubled, a negative Content-Length
is refused, and the bridge reads a real transcript (canary) and notices a format it cannot read.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import importlib
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from urllib.parse import urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, os.path.join(HERE, "..", "bridge"))

import settings as cfg  # noqa: E402
import statefiles as sf  # noqa: E402
from test_v6_images import ServerTest as _ServerTest  # noqa: E402  the HTTP harness (fake bridge, state folder)

CANARY = os.path.join(HERE, "fixtures", "transcript-canary.jsonl")


class OriginPort(_ServerTest):
    def test_a_page_on_another_local_port_cannot_post(self):
        form = urlencode({"pull_requests": "false"})
        for origin in ("http://localhost:5173", "http://127.0.0.1:6006", "http://127.0.0.1", "http://overwatch.localhost:7316"):
            st = self.req("POST", "/settings.json", form, {"Host": "127.0.0.1:7316", "Origin": origin,
                                                         "Content-Type": "application/x-www-form-urlencoded"})[0]
            self.assertEqual(st, 403, origin)
        for host, origin in (("127.0.0.1:7316", "http://127.0.0.1:7316"), ("localhost:7316", "http://localhost:7316"),
                             ("overwatch.localhost", "http://overwatch.localhost"), ("overwatch.localhost", "http://overwatch.localhost:80")):
            st = self.req("POST", "/settings.json", form, {"Host": host, "Origin": origin,
                                                         "Content-Type": "application/x-www-form-urlencoded"})[0]
            self.assertNotEqual(st, 403, (host, origin))

    def test_a_negative_content_length_is_refused(self):
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        conn.putrequest("POST", "/settings.json", skip_host=True)
        for k, v in (("Host", "127.0.0.1"), ("Origin", "http://127.0.0.1:7316"), ("Content-Length", "-1")):
            conn.putheader(k, v)
        conn.endheaders()
        self.assertEqual(conn.getresponse().status, 400)


class RelayNoRetry(_ServerTest):
    def test_an_unknown_outcome_is_not_retried(self):
        calls = []

        def fake_bridge(path, body=None, timeout=10):
            calls.append(path)
            if path == "/send":
                raise self.server.UserError("relay did not deliver (rc=0): odd result", code="unknown")
            if path == "/agents":
                return {"sessions": [{"name": "overwatch", "id": "e4947120", "sessionId": "e4947120-0", "status": "idle",
                                      "kind": "interactive", "role": "manager"}]}
            return {}
        self.server.bridge = fake_bridge
        self.server.bridge_cached = lambda path, ttl=3: fake_bridge(path)
        self.server.manager_target = lambda: "e4947120"
        t = self.server.relay_to_manager("- line", "INBOX 10:00: x")
        t.join(5)
        self.assertEqual(calls.count("/send"), 1)
        self.assertEqual(self.server.relay_state("- line")["state"], "later")

    def test_a_bridge_blip_is_retried_once(self):
        calls = []

        def fake_bridge(path, body=None, timeout=10):
            calls.append(path)
            raise self.server.BridgeDown("boom")
        self.server.bridge = fake_bridge
        self.server.manager_target = lambda: "e4947120"
        self.server.relay_to_manager("- line2", "INBOX 10:00: y").join(5)
        self.assertEqual(calls.count("/send"), 2)


class Degraded(_ServerTest):
    def test_a_facts_timeout_shows_on_the_page_instead_of_nothing_needs_you(self):
        real = self.server.bridge

        def failing(path, body=None, timeout=10):
            if path.startswith("/facts"):
                raise self.server.BridgeDown("timed out")
            return real(path, body, timeout)
        self.server.bridge = failing
        page = self.server.dashboard_page({})
        self.assertIn("This page is incomplete", page)
        self.assertIn("Session facts unavailable: timed out", page)

    def test_a_broken_projects_md_shows_on_every_page(self):
        with open(os.path.join(self.dir, "projects.md"), "w") as f:
            f.write("# Projects\n\n## Active\n- x | y | z | #repo r\n")  # no Parked, no Done
        for page in (self.server.dashboard_page({}), self.server.tasks_page({})):
            self.assertIn("This page is incomplete", page)
            self.assertIn("Projects.md could not be read", page)

    def test_a_watchdog_error_while_the_bridge_is_up_is_shown(self):
        real = self.server.bridge_cached

        def failing(path, ttl=3):
            if path == "/watchdog":
                raise self.server.UserError("watchdog exploded")
            return real(path, ttl)
        self.server.bridge_cached = failing
        self.assertIn("Watchdog unavailable: watchdog exploded", self.server.dashboard_page({}))


class LedgerSplit(_ServerTest):
    def test_notify_log_and_archived_roster_rows_read_as_if_in_the_ledger(self):
        with open(os.path.join(self.dir, "notify.log"), "w") as f:
            f.write("- 2026-10-20 10:00 ancient note about overwatch ui task from notify.log\n")
        os.makedirs(os.path.join(self.dir, "ledger-archive"), exist_ok=True)
        with open(os.path.join(self.dir, "ledger-archive", "roster-done.md"), "w") as f:
            f.write("# Roster archive\n\n| project | goal | status | journal |\n| --- | --- | --- | --- |\n"
                    "| archived task | a goal | done 10:00 | journals/archived.md |\n")
        ctx = self.server.gather({})
        self.assertIn("ancient note about overwatch ui task from notify.log", ctx["ledger"]["Notify log"])
        roster = {r["project"]: r for r in self.server.data.table(ctx["ledger"]["Roster"])}
        self.assertIn("archived task", roster)
        self.assertEqual(roster["archived task"]["journal"], "journals/archived.md")


class SettingsKeys(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_transcript_days_and_no_auto_staff(self):
        s, _ = cfg.load(self.dir)
        self.assertEqual(s["transcript_days"], 0)
        self.assertNotIn("auto_staff", s)  # the switch is gone
        out = cfg.save(self.dir, {"transcript_days": "0"})
        self.assertEqual(out["transcript_days"], 0)
        with self.assertRaises(sf.StateError):
            cfg.save(self.dir, {"auto_staff": "true"})
        with self.assertRaises(sf.StateError):
            cfg.save(self.dir, {"monitor_minutes": "5"})



class Bridge(unittest.TestCase):
    def setUp(self):
        import ow_bridge
        self.b = importlib.reload(ow_bridge)
        self.b.log = lambda msg: None
        self.dir = tempfile.mkdtemp()
        self.b.STATE = self.dir
        self.b.PROJECTS_DIR = os.path.join(self.dir, "projects")
        os.makedirs(os.path.join(self.b.PROJECTS_DIR, "-x"))
        self.path = os.path.join(self.b.PROJECTS_DIR, "-x", "c0ffee00-0000-0000-0000-000000000000.jsonl")
        shutil.copy(CANARY, self.path)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def facts(self):
        self.b._PATH_CACHE["c0ffee00"] = (time.time(), self.path)
        return self.b.session_facts("c0ffee00", rows=[])

    def test_canary_transcript_reads_as_expected(self):
        f = self.facts()
        self.assertEqual(f["model"], "claude-opus-5-6")
        self.assertEqual(f["permission_mode"], "auto")
        self.assertEqual(f["first"], self.b.local_time("2026-10-25T07:45:50.000Z"))  # the first record, in local time
        self.assertTrue(f["first_prompt"].startswith("Base directory for this skill"))
        self.assertEqual((f["messages"], f["tool_calls"], f["subagents"]), (5, 4, 0))
        self.assertEqual(f["turns"], 4)  # two typed prompts and two queued commands
        self.assertEqual([m["who"] for m in f["msgs_in"]], ["ow-worker"])
        self.assertIn("DONE demo task", f["msgs_in"][0]["text"])
        self.assertEqual([m["text"] for m in f["msgs_out"]], ["DECISION demo task: go ahead"])  # the pure subscription is no message
        self.assertEqual([j["file"] for j in f["journal_writes"]], ["ow-worker.md"])
        self.assertEqual(f["last"]["cache_read_input_tokens"], 1)
        c = self.b.PARSE_COUNTS[self.path]
        self.assertEqual((c["seen"], c["parsed"], c["known"]), (11, 11, 11))
        self.assertTrue(self.b.check_transcripts(time.time())["ok"])

    def test_a_spaced_type_key_still_parses(self):
        with open(self.path, "w") as f:
            for line in open(CANARY):
                f.write(line.replace('"type":"', '"type": "'))
        f = self.facts()
        self.assertEqual((f["messages"], f["tool_calls"], f["turns"]), (5, 4, 4))

    def test_unreadable_lines_become_a_watchdog_finding(self):
        with open(self.path, "w") as f:
            for i in range(30):
                f.write("not json at all %d\n" % i)
        self.facts()
        wd = self.b.check_transcripts(time.time())
        self.assertFalse(wd["ok"])
        self.assertIn("transcript format not understood", wd["finding"])
        self.assertIn("0 of 30 lines parsed", wd["finding"])

    METADATA_KINDS = ("last-prompt", "custom-title", "agent-name", "mode", "permission-mode", "atis-latch", "api-request",
                      "api-request-blob", "api-request-shape", "relocated", "worktree-state", "attachment",
                      "queue-operation", "file-history-snapshot", "file-history-delta", "a-kind-from-next-month")

    def write_mix(self, conversation, metadata_per_kind):
        """The canary's conversation lines, then metadata_per_kind records of every Claude Code 2.1.3xx metadata kind."""
        with open(self.path, "w") as f:
            for line in open(CANARY):
                if conversation or '"type":"user"' not in line and '"type":"assistant"' not in line:
                    f.write(line)
            for kind in self.METADATA_KINDS:
                for i in range(metadata_per_kind):
                    f.write(json.dumps({"type": kind, "sessionId": "c0ffee00", "n": i}) + "\n")

    def test_many_metadata_kinds_are_no_finding(self):
        # a healthy 2.1.3xx worker: most lines are metadata (e4fc03b8 had 606 lines, 289 of an old known kind)
        self.write_mix(True, 20)
        f = self.facts()
        self.assertEqual((f["messages"], f["tool_calls"], f["turns"]), (5, 4, 4))
        c = self.b.PARSE_COUNTS[self.path]
        self.assertLess(c["conv"], c["parsed"] * 0.5)
        self.assertTrue(self.b.check_transcripts(time.time())["ok"])

    def test_no_conversation_record_is_a_finding(self):
        self.write_mix(False, 2)
        self.facts()
        wd = self.b.check_transcripts(time.time())
        self.assertFalse(wd["ok"])
        self.assertIn("0 conversation records", wd["finding"])

    def test_conversation_records_without_a_message_are_a_finding(self):
        with open(self.path, "w") as f:
            for line in open(CANARY):
                d = json.loads(line)
                d.pop("message", None)
                f.write(json.dumps(d) + "\n")
            for i in range(20):
                f.write(json.dumps({"type": "custom-title", "n": i}) + "\n")
        self.facts()
        wd = self.b.check_transcripts(time.time())
        self.assertFalse(wd["ok"])
        self.assertIn("8 conversation records, 8 of them unreadable", wd["finding"])

    def test_the_facts_cache_is_bounded(self):
        self.b.FACTS_CACHE_MAX = 3
        for i in range(6):
            p = os.path.join(self.b.PROJECTS_DIR, "-x", "aaaa%04d-0000-0000-0000-000000000000.jsonl" % i)
            shutil.copy(CANARY, p)
            self.b._PATH_CACHE["aaaa%04d" % i] = (time.time(), p)
            self.b.session_facts("aaaa%04d" % i, rows=[])
        self.assertEqual(len(self.b.FACTS_CACHE), 3)
        self.assertEqual(len(self.b.PARSE_COUNTS), 3)

    def test_launch_accepts_every_claude_model_and_the_aliases(self):
        self.b.repos = lambda: [{"path": self.dir, "name": "x"}]
        for model in ("claude-haiku-5-5", "sonnet", "claude-opus-6-0"):
            with self.assertRaises(self.b.BridgeError) as cm:
                self.b.do_launch({"name": "ow-x", "repo": self.dir, "prompt": "", "model": model})
            self.assertEqual(cm.exception.message, "prompt is empty", model)  # the model passed; the prompt check came next
        with self.assertRaises(self.b.BridgeError) as cm:
            self.b.do_launch({"name": "ow-x", "repo": self.dir, "prompt": "p", "model": "gpt-5"})
        self.assertIn("model must be", cm.exception.message)

    def test_a_relay_that_ran_without_a_clear_result_says_unknown(self):
        self.b.run = lambda argv, timeout=60, env=None, stdin=None: (0, "plain text, no json", "")
        self.b.resolve_target = lambda to: ({"name": "overwatch", "sessionId": "e4947120-0"}, "uds:/tmp/x.sock")
        with self.assertRaises(self.b.BridgeError) as cm:
            self.b.do_send({"to": "overwatch", "text": "INBOX 10:00: x"})
        self.assertEqual((cm.exception.status, cm.exception.code), (502, "unknown"))


if __name__ == "__main__":
    unittest.main()
