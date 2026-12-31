"""Suggestion chips (2026-10-28 review): the manager keeps 2 to 3 lines "- <prompt text>" in suggestions.md; the
Dashboard shows the first three as buttons in their own live region right under the prompt form (a refresh never
touches the textarea); a click puts the text in the prompt (app.js [data-suggest]) and Enter sends as usual. A missing
or empty file shows no strip.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import importlib
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, HERE)
import data  # noqa: E402

PROJECTS = """# Projects

## Active

## Parked by the owner

## Done (move rows here, newest first)
"""
LEDGER = "# Ledger\n## Manager\n- session: overwatch, id e420e1b0\n\n## Decision queue\n\n## Notify log\n"


class Parse(unittest.TestCase):
    def test_first_three_lines_dupes_dropped(self):
        text = "# Suggestions\n\n- plan the day\n- status\n-   status  \nnot a line\n- what needs me\n- close the proven cards\n"
        self.assertEqual(data.suggestions(text), ["plan the day", "status", "what needs me"])

    def test_empty_or_missing(self):
        self.assertEqual(data.suggestions(""), [])
        self.assertEqual(data.suggestions(None), [])
        self.assertEqual(data.suggestions("- \n-\n"), [])

    def test_long_line_is_clipped(self):
        self.assertEqual(len(data.suggestions("- " + "x" * 500)[0]), 200)


class Chips(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        self.write("projects.md", PROJECTS)
        self.write("ledger.md", LEDGER)
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": []}
            if path == "/capacity":
                return {"text": ""}
            if path == "/repos":
                return {"repos": []}
            if path.startswith("/prs"):
                return {"prs": {}}
            return {}
        self.server.bridge = fake

    def tearDown(self):
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def write(self, name, text):
        with open(os.path.join(self.dir, name), "w") as f:
            f.write(text)

    def region(self, html):
        return html.split('data-live="suggest">')[1].split('</div><div class="live"')[0]

    def test_chips_render_after_the_form_in_their_own_region(self):
        self.write("suggestions.md", '- plan the day\n- what "needs" me <now>\n- status\n- fourth\n')
        html = self.server.dashboard_page({})
        r = self.region(html)
        self.assertEqual(r.count("data-suggest="), 3)
        # one under the other, plain text: a list of borderless buttons
        self.assertTrue(r.startswith('<ul class="suggest" aria-label="Suggestions from the manager"><li>'))
        self.assertIn('<li><button type="button" class="suggest-item" data-suggest="plan the day">plan the day</button></li>', r)
        self.assertNotIn("btn-glass", r)
        self.assertIn('data-suggest="what &quot;needs&quot; me &lt;now&gt;"', r)  # escaped, never markup
        self.assertNotIn("fourth", r)
        ask = html.split('<section class="ask"')[1].split("</section>")[0]
        self.assertLess(ask.index("</form>"), ask.index('data-live="suggest"'))  # outside the form: never posted
        self.assertLess(ask.index('data-live="suggest"'), ask.index('data-live="ideas"'))

    def test_no_file_no_strip(self):
        html = self.server.dashboard_page({})
        self.assertIn('<div class="live" data-live="suggest"></div>', html)  # the region stays so a refresh fills it
        self.assertNotIn("data-suggest=", html)
        self.write("suggestions.md", "")
        self.assertNotIn("data-suggest=", self.server.dashboard_page({}))

    def test_app_js_puts_the_chip_in_the_prompt(self):
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            js = f.read()
        handler = js.split('closest("[data-suggest]")')[1].split("});")[0]
        for needle in ('document.getElementById("idea")', 'ta.value = chip.getAttribute("data-suggest")', "ta.focus()"):
            self.assertIn(needle, handler)


class SuggestionStyle(unittest.TestCase):
    def test_plain_text_no_border_clearly_clickable(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "static", "style.css")) as f:
            css = f.read()
        rule = css.split(".suggest-item {", 1)[1].split("}", 1)[0]
        for decl in ("border: 0", "background: none", "cursor: pointer", "text-align: left"):
            self.assertIn(decl, rule)
        self.assertIn("flex-direction: column", css.split(".suggest {", 1)[1].split("}", 1)[0])
        # One line each, the prompt's full width, never wrapped; arrow and text on one baseline
        self.assertIn("width: 100%", css.split(".suggest {", 1)[1].split("}", 1)[0])
        for decl in ("white-space: nowrap", "overflow: hidden", "text-overflow: ellipsis", "width: 100%", "align-items: baseline"):
            self.assertIn(decl, rule)
        self.assertNotIn("white-space: normal", rule)
        self.assertIn(".suggest-item:hover {", css)


if __name__ == "__main__":
    unittest.main()
