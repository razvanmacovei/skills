"""Tests for the v3 additions: PR registry, the answers / inbox / tracker-requests file protocols, usage and cost,
the terminal stream (bridge side and view side) and escaping. Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, os.path.join(HERE, "..", "bridge"))
import data  # noqa: E402
import statefiles as sf  # noqa: E402
import views  # noqa: E402
import ow_bridge  # noqa: E402

REPOS = ["shop-ui", "shop-api", "shop-jobs", "shop-core"]


class PrRegistryTest(unittest.TestCase):
    def test_repo_comes_from_the_closest_name_in_the_clause(self):
        m = data.pr_mentions("PRs open: shop-ui #2005 (content library table), #2009 (add-ons), "
                             "shop-api #3001 (proxy gates)", REPOS)
        self.assertEqual([(x["repo"], x["n"]) for x in m],
                         [("shop-ui", 2005), ("shop-ui", 2009), ("shop-api", 3001)])

    def test_clause_words_give_the_state_hint(self):
        m = data.pr_mentions("shop-ui PR #1432 (gates) merged to dev as e4bcba01; follow-up PR #1435 open", REPOS)
        self.assertEqual([(x["n"], x["state_hint"]) for x in m], [(1432, "merged"), (1435, "open")])
        # the second clause does not inherit the first clause's repo; the registry fills it from elsewhere
        self.assertEqual(m[1]["repo"], "")

    def test_alias_and_default_repo(self):
        m = data.pr_mentions("api-svc #3001 in the queue; PR #12 elsewhere", REPOS, default_repo="shop-jobs")
        self.assertEqual([(x["repo"], x["explicit"]) for x in m], [("shop-api", True), ("shop-jobs", False)])

    def test_registry_folds_mentions_and_keeps_unknowns(self):
        m = data.pr_mentions("shop-ui PR #1434 merged", REPOS, task="templates", source="notify")
        m += data.pr_mentions("PR #1434 in review", REPOS, default_repo="shop-api", source="journal")
        m += data.pr_mentions("PR #77 somewhere", REPOS, source="ledger")
        reg = {(e["repo"], e["n"]): e for e in data.pr_registry(m)}
        self.assertIn(("shop-ui", 1434), reg)
        self.assertNotIn(("shop-api", 1434), reg)  # the guess yields to the explicit repo
        self.assertEqual(reg[("shop-ui", 1434)]["tasks"], ["templates"])
        self.assertEqual(reg[("shop-ui", 1434)]["hint"], "merged")
        self.assertIn(("", 77), reg)  # nothing is dropped
        self.assertEqual(reg[("shop-ui", 1434)]["url"], "https://github.com/example/shop-ui/pull/1434")

    def test_gh_state_wins_and_wrong_guesses_drop(self):
        reg = data.pr_registry(data.pr_mentions("shop-ui PR #55 merged", REPOS) +
                               data.pr_mentions("PR #55", REPOS, default_repo="shop-jobs") +
                               data.pr_mentions("shop-jobs PR #66", REPOS) + data.pr_mentions("shop-api PR #66", REPOS))
        gh = {"shop-ui:55": {"state": "OPEN", "title": "t", "url": "u", "merged_at": "", "merge_commit": ""},
              "shop-jobs:55": {"error": "no pull requests found"},
              "shop-jobs:66": {"state": "MERGED", "merged_at": "2026-10-22T19:00:00Z", "merge_commit": "abc"},
              "shop-api:66": {"error": "no pull requests found"}}
        out = data.apply_gh(reg, gh)
        self.assertEqual(sorted((e["repo"], e["n"], e["state"]) for e in out),
                         [("shop-jobs", 66, "merged"), ("shop-ui", 55, "open")])

    def test_utc_to_local(self):
        self.assertEqual(len(data.utc_to_local("2026-10-22T19:08:35Z")), 16)
        self.assertEqual(data.utc_to_local(""), "")

    def test_tracker_keys(self):
        p = data.parse_row("- t | goal APP-12 | source OPS-3 | #repo x #tracker APP-99")
        self.assertEqual(data.task_tracker(p), ["APP-99", "OPS-3", "APP-12"])


class FileProtocolTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir)

    def read(self, name):
        with open(os.path.join(self.dir, name)) as f:
            return f.read()

    def test_answers_add_edit_withdraw(self):
        path = os.path.join(self.dir, "answers.md")
        line = sf.answers_add(path, "answer", "ops review", "Yes | do it", "queue 20:48")
        self.assertIn(" | answer | ops review | Yes / do it | re: queue 20:48 | status: pending", line)
        parsed = data.answers(self.read("answers.md"))
        self.assertEqual(len(parsed), 1)
        self.assertTrue(parsed[0]["pending"])
        new = sf.answers_edit(path, line, "answer", "ops review", "No, wait", "queue 20:48")
        self.assertEqual(new[:18], line[:18])  # keeps the original date and time
        before = self.read("answers.md")
        sf.answers_withdraw(path, new)
        self.assertNotIn(new, self.read("answers.md"))
        self.assertTrue(before.startswith("# Answers"))

    def test_taken_lines_are_locked(self):
        path = os.path.join(self.dir, "answers.md")
        line = sf.answers_add(path, "approval", "t", "approve", "shop-ui PR #1")
        text = self.read("answers.md").replace(line, line + " | status: taken 22:45")
        with open(path, "w") as f:  # text was read before open() truncates
            f.write(text)
        a = data.answers(text)[0]
        self.assertFalse(a["pending"])
        self.assertEqual(a["status"], "taken 22:45")
        with self.assertRaises(sf.StateError):
            sf.answers_edit(path, line + " | status: taken 22:45", "approval", "t", "reject", "x")
        with self.assertRaises(sf.StateError):
            sf.answers_withdraw(path, line)

    def test_inbox_round_trip_and_taken(self):
        path = os.path.join(self.dir, "inbox.md")
        line = sf.inbox_add(path, "make the\nbuild faster")
        self.assertTrue(line.endswith("| make the build faster | status: new"))
        edited = sf.inbox_edit(path, line, "make CI faster")
        taken = edited + " | status: taken 23:01, task: ci speed"
        text = self.read("inbox.md").replace(edited, taken)
        with open(path, "w") as f:
            f.write(text)
        it = data.inbox(self.read("inbox.md"))[0]
        self.assertEqual((it["new"], it["taken_time"], it["task"]), (False, "23:01", "ci speed"))
        with self.assertRaises(sf.StateError):
            sf.inbox_withdraw(path, taken)

    def test_add_and_withdraw_leaves_the_file_byte_identical(self):
        path = os.path.join(self.dir, "inbox.md")
        sf.inbox_add(path, "first")
        before = self.read("inbox.md")
        line = sf.inbox_add(path, "second")
        sf.inbox_withdraw(path, line)
        self.assertEqual(self.read("inbox.md"), before)


class FactsTest(unittest.TestCase):
    def test_context_load(self):
        f = {"model": "claude-opus-5-6", "last": {"input_tokens": 2, "cache_read_input_tokens": 499998,
                                                  "cache_creation_input_tokens": 0}}
        used, window, pct = data.context_load(f)
        self.assertEqual((used, window), (500000, 1000000))
        self.assertAlmostEqual(pct, 50.0)

    def test_bridge_counts_by_id_incrementally(self):
        d = tempfile.mkdtemp()
        try:
            path = os.path.join(d, "s.jsonl")
            prompt = '{"type":"user","timestamp":"2026-10-22T18:59:00Z","message":{"role":"user","content":"You are one worker"}}\n'
            rec = '{"type":"assistant","timestamp":"2026-10-22T19:00:00Z","message":{"id":"m1","model":"claude-opus-5-6",' \
                  '"content":[{"type":"tool_use","id":"t1","name":"Agent","input":{}}],' \
                  '"usage":{"input_tokens":10,"output_tokens":7,"cache_creation_input_tokens":1,"cache_read_input_tokens":2}}}\n'
            blob = '{"type":"api-request-blob","message":{"content":[{"type":"tool_use","id":"t9","name":"Agent"}]}}\n'
            result = '{"type":"user","timestamp":"2026-10-22T19:00:01Z","message":{"content":[{"type":"tool_result",' \
                     '"tool_use_id":"t1","content":"ok"}]}}\n'
            with open(path, "w") as f:
                f.write(prompt + rec + rec + blob + result + '{"type":"permission-mode","permissionMode":"auto"}\n')
            state = ow_bridge.new_facts()
            ow_bridge._facts_scan(path, state)
            self.assertEqual((len(state["messages"]), len(state["tools"]), len(state["subagents"]), state["turns"]), (1, 1, 1, 1))
            self.assertEqual((state["permission_mode"], state["model"], state["first_prompt"]), ("auto", "claude-opus-5-6",
                                                                                               "You are one worker"))
            with open(path, "a") as f:
                f.write(rec.replace('"m1"', '"m2"').replace('"t1"', '"t2"').replace('"Agent"', '"Bash"'))
                f.write('{"type":"attachment","timestamp":"2026-10-22T19:05:00Z","attachment":{"type":"queued_command",'
                        '"prompt":"from the manager"}}\n')
            ow_bridge._facts_scan(path, state)  # incremental: only the new lines are read
            self.assertEqual((len(state["messages"]), len(state["tools"]), len(state["subagents"]), state["turns"]), (2, 2, 1, 2))
            self.assertEqual(state["last_ts"][11:16], ow_bridge.local_time("2026-10-22T19:05:00Z")[11:16])
        finally:
            shutil.rmtree(d)


class StreamTest(unittest.TestCase):
    def test_transcript_events_kinds_and_masking(self):
        recs = [
            {"type": "assistant", "timestamp": "2026-10-22T19:00:00Z", "message": {"content": [
                {"type": "text", "text": "working on it"},
                {"type": "tool_use", "name": "Bash", "input": {"command": "curl -H 'Authorization: Bearer abcdefghijklmnopqrstu'",
                                                                "description": "Call the API"}}]}},
            {"type": "user", "timestamp": "2026-10-22T19:00:01Z", "message": {"content": [
                {"type": "tool_result", "is_error": True, "content": "boom\n" * 40}]}},
            {"type": "attachment", "timestamp": "2026-10-22T19:00:02Z", "attachment": {
                "type": "queued_command", "prompt": '<cross-session-message from-name="boss">do X</cross-session-message>'}},
            {"type": "api-request-blob", "message": {"content": [{"type": "tool_use", "name": "Dup"}]}},
        ]
        evs = ow_bridge.transcript_events(recs)
        self.assertEqual([e["kind"] for e in evs], ["said", "tool", "result", "msg"])
        self.assertIn("[masked]", evs[1]["text"])
        self.assertNotIn("abcdefghijklmnopqrstu", evs[1]["text"])
        self.assertTrue(evs[2]["error"] and evs[2]["cut"])
        self.assertEqual((evs[3]["who"], evs[3]["text"]), ("boss", "do X"))

    def test_stream_lines_escape(self):
        bad = "<img src=x onerror=alert(1)>"
        html = views.stream_lines({"events": [{"ts": "2026-10-22 22:00:00", "kind": "tool", "tool": bad, "desc": bad,
                                               "text": bad}, {"ts": "2026-10-22 22:00:01", "kind": "msg", "who": bad,
                                                              "text": bad}]})
        self.assertNotIn("<img", html)


if __name__ == "__main__":
    unittest.main()
