"""The console feels live: a sent line shows at once with its state (sending, delivered,
read, failed), the stream polls every 2 s while a line waits, the session's current activity sits under the log, and a
one-time hint says a session reads messages only between tool calls.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import json
import os
import re
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import data  # noqa: E402
import views  # noqa: E402

STATIC = os.path.join(HERE, "..", "app", "static")


def read(name):
    with open(os.path.join(STATIC, name)) as f:
        return f.read()


EVENTS = [
    {"ts": "2026-10-24 14:20:01", "kind": "said", "text": "on it"},
    {"ts": "2026-10-24 14:20:03", "kind": "tool", "tool": "Bash", "desc": "", "text": "python3 -m unittest discover -s tests"},
    {"ts": "2026-10-24 14:20:09", "kind": "result", "text": "OK"},
]


class ActivityLineTest(unittest.TestCase):
    def test_busy_shows_the_newest_tool_and_a_short_argument(self):
        self.assertEqual(data.activity_line("working", EVENTS, "2026-10-24 14:20:09"),
                         "busy: Bash · python3 -m unittest discover -s tests")
        long = [{"kind": "tool", "tool": "Edit", "text": "x" * 200}]
        line = data.activity_line("working", long, "")
        self.assertTrue(line.endswith("…"))
        self.assertLessEqual(len(line), len("busy: Edit · ") + 70)
        self.assertEqual(data.activity_line("working", [], ""), "busy")

    def test_idle_and_waiting_say_since_when_and_a_stopped_session_says_nothing(self):
        self.assertEqual(data.activity_line("idle", EVENTS, "2026-10-24 14:20:09"), "idle since 14:20")
        self.assertEqual(data.activity_line("waiting", EVENTS, "2026-10-24 14:31:40"), "waiting since 14:31")
        self.assertEqual(data.activity_line("idle", [], ""), "idle")
        self.assertEqual(data.activity_line("done", EVENTS, "2026-10-24 14:20:09"), "")


class ConsoleMarkupTest(unittest.TestCase):
    def console(self, live=True):
        ctx = {"selected": {"name": "ow-demo", "status": "working", "live": live},
               "stream": {"events": EVENTS, "last": "2026-10-24 14:20:09"}}
        return views.console(ctx, prompt_to="/manager")

    def test_the_console_carries_the_echo_area_the_activity_line_and_the_hint(self):
        html = self.console()
        self.assertIn('<div class="term-echoes" data-echoes data-sends="[]" aria-live="polite"></div>', html)
        self.assertIn('<p class="term-activity" data-activity>busy: Bash · python3 -m unittest discover -s tests</p>', html)
        form = re.search(r'<form method="post" action="/session/send"[^>]*>', html).group(0)
        self.assertIn("data-term-send", form)  # app.js takes it over; without script it still posts and redirects
        self.assertRegex(html, r'<p class="term-hint" data-term-hint hidden>A session reads a message between tool calls')
        self.assertIn('data-term-hint-x aria-label="Dismiss the hint"', html)
        # the echoes sit outside the log the poll replaces, so a refresh never wipes a pending line
        self.assertLess(html.index('id="term"'), html.index("data-echoes"))
        self.assertNotIn("data-echoes", html.split('id="term"')[1].split("</div>")[0])

    def test_a_stopped_session_has_no_message_line_and_no_activity(self):
        ctx = {"selected": {"name": "ow-demo", "status": "done", "live": False},
               "stream": {"events": EVENTS, "last": "2026-10-24 14:20:09"}}
        html = views.console(ctx)
        self.assertNotIn("data-term-send", html)
        self.assertNotIn("data-term-hint", html)
        self.assertIn('<p class="term-activity" data-activity></p>', html)  # empty: hidden by CSS


class ConsoleScriptTest(unittest.TestCase):
    def setUp(self):
        self.js = read("app.js")

    def test_the_echo_state_machine(self):
        """sending -> delivered -> read; sending -> failed; seen before the bridge answers is read; final states stay."""
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        fn = self.js.split("// echo-state-begin")[1].split("// echo-state-end")[0]
        cases = [("sending", "ok", "delivered"), ("sending", "fail", "failed"), ("sending", "seen", "read"),
                 ("delivered", "seen", "read"), ("delivered", "ok", "delivered"), ("delivered", "fail", "delivered"),
                 ("read", "fail", "read"), ("read", "seen", "read"), ("failed", "ok", "failed"), ("failed", "seen", "failed")]
        script = fn + "\nprocess.stdout.write(JSON.stringify({}.map(function (c) {{ return echoState(c[0], c[1]); }})));".format(
            json.dumps([c[:2] for c in cases]))
        out = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout), [c[2] for c in cases])

    def test_the_send_is_shown_at_once_and_posted_as_json(self):
        send = self.js.split('sendForm.addEventListener("submit", function (ev) {')[1].split("}, true);")[0]
        self.assertIn("ev.stopImmediatePropagation();", send)  # the generic "Sending…" pending state stays out
        self.assertLess(send.index("var x = makeEcho(text, \"sending\""), send.index('fetch("/session/send.json"'))  # shown first
        self.assertIn("echoBox.appendChild(x.el);", self.js.split("var makeEcho = function")[1].split("    };")[0])
        self.assertIn('moveEcho(x, "ok")', send)
        self.assertIn('moveEcho(x, "fail", err.message', send)
        self.assertIn("if (x.state === \"failed\" && !input.value) input.value = text;", send)  # the text comes back

    def test_the_stream_polls_every_2_s_while_a_line_waits_then_every_5_s(self):
        self.assertIn("scheduleStream(echoes.some(hurry) ? 2000 : 5000);", self.js)
        # one function scope: a second "var schedule" (the page refresh's) replaced the console's after its first tick
        self.assertEqual(self.js.count("var schedule = function"), 1)
        self.assertEqual(self.js.count("var scheduleStream = function"), 1)
        self.assertIn("Date.now() - x.at < 120000", self.js)  # a long busy session does not keep it at 2 s forever
        self.assertNotIn("setInterval(poll, 5000)", self.js)
        self.assertIn('decodeURIComponent(act)', self.js)  # the activity line from the X-Activity header

    def test_the_hint_shows_once(self):
        self.assertIn('var HINT_KEY = "ow-term-hint";', self.js)
        self.assertIn("hint.hidden = seenHint;", self.js)

    def test_the_server_answers_the_console_send_with_json(self):
        with open(os.path.join(HERE, "..", "app", "server.py")) as f:
            src = f.read()
        self.assertIn('"/session/send.json": act_send_json', src)
        self.assertIn('"X-Activity": quote(activity, safe=" :")', src)
        css = read("style.css")
        for rule in (".term-echoes {", ".ln-echo.is-delivered .echo-chip", ".echo-chip.is-read", ".ln-echo.is-failed .echo-chip",
                     ".term-activity {", ".term-hint[hidden] { display: none; }"):
            self.assertIn(rule, css)


if __name__ == "__main__":
    unittest.main()
