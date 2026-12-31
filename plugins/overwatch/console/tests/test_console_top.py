"""Tests for the console's start prompt and its Back to the start button: the start prompt is the first row of the
console whatever the tail cut off, shown once, clipped like the bridge clips it; the task page has no Prompt section.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import data  # noqa: E402
import views  # noqa: E402

PROMPT = "You are one worker session named side-run"


def ev(kind, text, ts="2026-10-23 09:00:00", **kw):
    return dict({"ts": ts, "kind": kind, "text": text, "cut": False}, **kw)


class PinStartTest(unittest.TestCase):
    def test_tail_holds_the_prompt_it_moves_to_the_top_once(self):
        evs = [ev("user", PROMPT), ev("tool", "ls", tool="Bash"), ev("said", "done")]
        out = data.pin_start(evs, PROMPT, "2026-10-23 09:00:00")
        self.assertEqual([e["kind"] for e in out], ["user", "tool", "said"])
        self.assertTrue(out[0]["start"])
        self.assertEqual(sum(1 for e in out if e.get("text") == PROMPT), 1)
        self.assertNotIn("gap", [e["kind"] for e in out])

    def test_tail_cut_the_prompt_off_it_is_pinned_above_a_gap(self):
        evs = [ev("tool", "ls", ts="2026-10-23 10:00:00", tool="Bash"), ev("user", "a later message", ts="2026-10-23 10:01:00")]
        out = data.pin_start(evs, PROMPT, "2026-10-23 09:00:00")
        self.assertEqual([e["kind"] for e in out], ["user", "gap", "tool", "user"])
        self.assertEqual((out[0]["text"], out[0]["ts"], out[0]["start"]), (PROMPT, "2026-10-23 09:00:00", True))
        self.assertEqual(out[3]["text"], "a later message")  # a later prompt is not mistaken for the start

    def test_matched_by_time_when_masking_made_the_texts_differ(self):
        bridge_copy = ev("user", "token=[masked] and the rest", ts="2026-10-23 09:00:00")
        out = data.pin_start([bridge_copy, ev("said", "ok")], "token=[masked] and the rest, longer", "2026-10-23 09:00:00")
        self.assertEqual([e["kind"] for e in out], ["user", "said"])
        self.assertEqual(out[0]["text"], "token=[masked] and the rest")  # the bridge's own copy is kept

    def test_clipped_like_the_bridge(self):
        long = "\n".join("line {}".format(i) for i in range(40))
        out = data.pin_start([], long, "")
        self.assertEqual(out[0]["text"].count("\n"), 29)
        self.assertTrue(out[0]["cut"])
        wide = "x" * 2500
        out = data.pin_start([ev("user", "x" * 2000)], wide, "")
        self.assertEqual(len(out), 1)  # the bridge's clipped copy is recognised, not shown twice
        self.assertEqual(len(out[0]["text"]), 2000)

    def test_no_prompt_leaves_the_stream_alone(self):
        evs = [ev("said", "hi")]
        self.assertEqual(data.pin_start(evs, "", "2026-10-23 09:00:00"), evs)


class ConsoleMarkupTest(unittest.TestCase):
    def ctx(self, events):
        return {"selected": {"name": "side-run", "status": "working", "live": True}, "n": 200, "q": "",
                "stream": {"events": events, "last": "2026-10-23 10:00:00"}}

    def test_back_to_the_start_button(self):
        html = views.console(self.ctx([ev("said", "hi")]), prompt_to="/task/x")
        m = re.search(r"<button[^>]*data-term-top[^>]*>", html)
        self.assertIsNotNone(m)
        btn = m.group(0)
        for want in ('type="button"', "hidden", 'title="Back to the start"', 'aria-label="Back to the start"'):
            self.assertIn(want, btn)
        # inside the scroll area's wrapper, outside #term (whose content the poll replaces)
        body = html.split('<div class="term-body">')[1]
        self.assertLess(body.index('id="term"'), body.index("data-term-top"))
        self.assertIn(views.ICON["up"], html)

    def test_pinned_row_and_gap_render(self):
        evs = data.pin_start([ev("tool", "ls", tool="Bash")], PROMPT, "2026-10-23 09:00:00")
        lines = views.stream_lines({"events": evs})
        self.assertTrue(lines.startswith('<div class="ln ln-user ln-start">'))
        self.assertIn(PROMPT, lines.split("</div>")[0])
        self.assertIn('class="ln ln-day ln-gap"', lines)

    def test_css_hides_the_button_until_needed_and_the_script_wires_it(self):
        with open(os.path.join(HERE, "..", "app", "static", "style.css")) as f:
            css = f.read()
        self.assertIn(".term-top[hidden] { display: none; }", css)
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            js = f.read()
        self.assertIn("[data-term-top]", js)
        self.assertRegex(js, r"follow\.checked = false;\s+term\.scrollTop = 0;")


if __name__ == "__main__":
    unittest.main()
