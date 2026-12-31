"""The Dashboard's Decisions block: every open Decision queue line is one page of a card
under the prompt and before Running, with prev / next, "n of m" and the arrow keys; each page shows the project, the
question, its details and its options as buttons plus a free answer, like a Claude question. A queue line may end with
" | options: A; B; C" and " | details: ..."; the key still hashes "<project>|<text>" only, so the manager can add options
to an open line and an answer keeps matching. Picking an option writes the answers.md line through /answers/save with
re: queue HH:MM #hash. The literal hashes are also asserted by the skill's tests/bin/test_pass.sh (same peel there).
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import importlib
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, HERE)
import data  # noqa: E402

LEDGER = """# Ledger
## Manager
- session: overwatch, id e420e1b0

## Decision queue

One line per open item, the format the UI reads: `- HH:MM | project | text`.
- 16:50 | side task | Merge now? | options: yes; no | details: CI green on **dev**, review clean
- 16:51 | side task | Old style question, answer in words
- 16:52 | other task | Which backup schema? | details: three shapes on the table | options: 2 tables; 3 tables; one JSON column

## Notify log
"""
PROJECTS = """# Projects

## Active

- side task | the side goal | inbox 09:00 | #repo shop-ui
- other task | the other goal | inbox 09:00 | #repo shop-ui

## Parked by the owner

## Done (move rows here, newest first)
"""
MERGE = "3c4c65"  # sha1("p|Merge now?")[:6]


class QueueFormat(unittest.TestCase):
    def test_trailing_fields_are_peeled_and_the_hash_covers_project_and_text_only(self):
        q = data.decision_queue("- 16:50 | p | Merge now? | options: yes; no | details: CI green")
        self.assertEqual((q[0]["text"], q[0]["options"], q[0]["details"]), ("Merge now?", ["yes", "no"], "CI green"))
        self.assertEqual(q[0]["key"], "16:50 #" + MERGE)  # the same literal as tests/bin/test_pass.sh
        self.assertEqual(data.decision_queue("- 16:50 | p | Merge now?")[0]["key"], "16:50 #" + MERGE)
        self.assertEqual(data.decision_queue("- 16:50 | p | Merge now? | details: d | options: yes")[0]["key"],
                         "16:50 #" + MERGE)

    def test_either_order_dedup_and_empty_options(self):
        text, opts, det = data.queue_fields("Pick | details: why | options: A; B ; A;; C")
        self.assertEqual((text, opts, det), ("Pick", ["A", "B", "C"], "why"))
        self.assertEqual(data.queue_fields("Pick | options: "), ("Pick", [], ""))

    def test_old_lines_keep_their_text(self):
        # a "|" inside the text stays text; a field named twice keeps the earlier one in the text; a lone
        # "options: x" is the question itself, never an empty question
        self.assertEqual(data.queue_fields("a | b"), ("a | b", [], ""))
        self.assertEqual(data.queue_fields("a | b | details: x"), ("a | b", [], "x"))
        self.assertEqual(data.queue_fields("q | options: a | options: b"), ("q | options: a", ["b"], ""))
        self.assertEqual(data.queue_fields("options: a"), ("options: a", [], ""))
        self.assertEqual(data.queue_fields("Use the optionsless path?"), ("Use the optionsless path?", [], ""))


class DecisionsBlock(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        self.write("projects.md", PROJECTS)
        self.write("ledger.md", LEDGER)
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        self.sent = []

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": []}
            if path == "/capacity":
                return {"text": ""}
            if path == "/repos":
                return {"repos": []}
            if path.startswith("/prs"):
                return {"prs": {}}
            if path == "/send":
                self.sent.append(body)
            return {}
        self.server.bridge = fake
        q = data.decision_queue(data.sections(LEDGER)["Decision queue"])
        self.ids = [x["key"].rpartition("#")[2] for x in q]

    def tearDown(self):
        for t in threading.enumerate():
            if t.name == "relay-to-manager":
                t.join(5)
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def write(self, name, text):
        with open(os.path.join(self.dir, name), "w") as f:
            f.write(text)

    def read(self, name):
        with open(os.path.join(self.dir, name)) as f:
            return f.read()

    def home(self, q=None):
        html = self.server.dashboard_page(q or {})
        self.html = html
        return html.split('data-live="needyou"')[1].split('data-live="info"')[0]

    def pages(self, block):
        return re.findall(r'<li class="dec dec-queue(?: is-sent)?" data-dec="([0-9a-f]{6})" aria-label="Item (\d) of (\d)"( hidden)?>', block)

    def page(self, block, ident):
        return block.split('data-dec="{}"'.format(ident))[1].split("</li>")[0]

    def answer(self, ref, **f):
        form = {"kind": ["answer"], "task": ["side task"], "ref": [ref], "back": ["/"]}
        form.update({k: [v] for k, v in f.items()})
        return self.server.act_answer_save(form)

    def answers(self):
        return [l for l in self.read("answers.md").split("\n") if re.match(r"^- \d{4}-", l)] \
            if os.path.exists(os.path.join(self.dir, "answers.md")) else []

    # ---- where it sits and what it shows

    def test_the_block_sits_under_the_prompt_and_before_running(self):
        self.home()
        h = self.html
        self.assertLess(h.index('class="ask-box'), h.index('data-live="needyou"'))
        self.assertLess(h.index('data-live="needyou"'), h.index('data-live="running"'))
        self.assertIn('<h2 id="need-you-h">Need you<span class="count num">3</span></h2>', h)
        self.assertNotIn("Decisions", h)
        self.assertNotIn('data-live="needs"', h)  # PR approvals are pages of Need you too, not a second block

    def test_one_page_per_open_line_the_first_shown(self):
        block = self.home()
        self.assertEqual(self.pages(block), [(self.ids[0], "1", "3", ""), (self.ids[1], "2", "3", " hidden"),
                                             (self.ids[2], "3", "3", " hidden")])
        self.assertIn('data-dec-pos aria-live="polite">1 of 3</span>', block)
        prev = re.search(r'<a class="([^"]*)" href="([^"]*)" data-dec-nav="prev"[^>]*>', block)
        nxt = re.search(r'<a class="([^"]*)" href="([^"]*)" data-dec-nav="next"[^>]*>', block)
        self.assertIn("is-off", prev.group(1))
        self.assertIn('aria-disabled="true"', prev.group(0))
        self.assertNotIn("is-off", nxt.group(1))
        self.assertEqual(nxt.group(2), "/?dec=" + self.ids[1])  # without JavaScript the arrow is a link

    def test_a_page_shows_project_question_details_and_option_buttons(self):
        block = self.home()
        p = self.page(block, self.ids[0])
        self.assertIn('<a class="need-task" href="/task/side-task">side task</a>', p)
        self.assertIn('asked by the manager <span class="num">16:50</span>', p)
        self.assertIn('<div class="dec-frame"><p class="dec-q">Merge now?</p>', p)
        # details fold behind one word; the question and the options are what shows
        self.assertIn('<details class="dec-fold"><summary>details</summary><p class="dec-details">CI green on <strong>dev</strong>, '
                      'review clean</p></details></div>', p)
        self.assertNotIn("options:", p)
        self.assertNotIn("details:", p)
        opts = re.findall(r'<button type="submit" class="btn btn-glass dec-opt" name="option" value="([^"]*)" '
                          r'formnovalidate aria-pressed="false">', p)
        self.assertEqual(opts, ["yes", "no"])
        self.assertIn('<input type="hidden" name="ref" value="queue 16:50 #{}">'.format(self.ids[0]), p)
        self.assertIn('<input type="hidden" name="task" value="side task">', p)
        # the last option is always Other answer: the free text and Send sit inside it and show only when it is chosen
        # (a closed disclosure); the option buttons skip the text's required check (formnovalidate)
        self.assertRegex(p, r'<details class="dec-other"><summary class="btn btn-glass dec-opt"><span class="dec-n num" '
                         r'aria-hidden="true">3</span><span>Other answer</span></summary><div class="dec-custom">')
        self.assertRegex(p, r'<textarea id="d{}" name="text" rows="2" autocomplete="off" spellcheck="false" autocorrect="off" '
                         r'autocapitalize="off" placeholder="Your answer" required data-submit-enter></textarea>\s*<button type="submit" class="btn btn-primary btn-sm">Send</button></div></details>'.format(self.ids[0]))
        self.assertLess(p.index('value="no"'), p.index("Other answer"))
        schema = self.page(block, self.ids[2])
        self.assertEqual(re.findall(r'name="option" value="([^"]*)"', schema), ["2 tables", "3 tables", "one JSON column"])
        self.assertIn('<p class="dec-details">three shapes on the table</p>', schema)

    def test_an_old_three_field_line_is_a_free_text_question(self):
        p = self.page(self.home(), self.ids[1])
        self.assertIn('<p class="dec-q">Old style question, answer in words</p>', p)
        self.assertNotIn("dec-options", p)
        self.assertNotIn("dec-details", p)
        self.assertNotIn("dec-other", p)  # no options: the free text is the only answer, shown at once
        self.assertIn('placeholder="Your answer" required data-submit-enter>', p)

    def test_dec_in_the_address_picks_the_page(self):
        block = self.home({"dec": [self.ids[2]]})
        self.assertEqual([x[3] for x in self.pages(block)], [" hidden", " hidden", ""])
        self.assertIn("3 of 3", block)
        self.assertRegex(block, r'class="[^"]*is-off" href="/\?dec={}" data-dec-nav="next"'.format(self.ids[2]))
        # a line that closed meanwhile (or any unknown hash) falls back to the first page
        self.assertEqual([x[3] for x in self.pages(self.home({"dec": ["ffffff"]}))], ["", " hidden", " hidden"])

    def test_a_refused_answer_shows_the_page_holding_its_typed_text(self):
        keepk = "answer other task|queue 16:52 #" + self.ids[2]
        block = self.home({"keep": ["three, but later"], "keepk": [keepk]})
        self.assertEqual([x[3] for x in self.pages(block)], [" hidden", " hidden", ""])
        p = self.page(block, self.ids[2])
        self.assertIn(">three, but later</textarea>", p)
        self.assertIn('<details class="dec-other" open>', p)  # Other answer open again, holding the typed text

    def test_one_line_has_no_pager_and_an_empty_queue_no_block(self):
        self.write("ledger.md", LEDGER.replace("- 16:51 | side task | Old style question, answer in words\n", "")
                   .replace("- 16:52 | other task | Which backup schema? | details: three shapes on the table | "
                            "options: 2 tables; 3 tables; one JSON column\n", ""))
        block = self.home()
        self.assertEqual(len(self.pages(block)), 1)
        self.assertNotIn("dec-pager", block)
        self.write("ledger.md", re.sub(r"\n- 16:5\d [^\n]*", "", LEDGER))
        self.assertEqual(self.home(), '></div><div class="live" ')

    def test_each_queue_line_shows_once(self):
        self.home()
        self.assertEqual(self.html.count('<p class="dec-q">Merge now?</p>'), 1)

    # ---- answering

    def test_an_option_writes_the_answer_line_with_the_queue_hash(self):
        back = self.answer("queue 16:50 #" + self.ids[0], option="yes", text="")
        self.assertEqual(back, "/?ok=Sent")
        lines = self.answers()
        self.assertEqual(len(lines), 1)
        self.assertRegex(lines[0], r"^- \d{4}-\d{2}-\d{2} \d{2}:\d{2} \| answer \| side task \| yes \| "
                                   r"re: queue 16:50 #" + self.ids[0] + r" \| status: pending$")
        # the option wins over a half-typed free answer; the free answer alone is the text
        self.answer("queue 16:51 #" + self.ids[1], text="in words, then")
        self.assertIn("| answer | side task | in words, then | re: queue 16:51 #{} | status: pending".format(self.ids[1]),
                      self.answers()[1])

    def test_a_sent_answer_stays_disabled_until_the_manager_takes_it_and_withdraw_reopens_it_at_once(self):
        self.answer("queue 16:50 #" + self.ids[0], option="yes")
        block = self.home()
        # unanswered lines come first; the answered one moves to the end and stays until the manager takes it
        self.assertEqual([x[0] for x in self.pages(block)], [self.ids[1], self.ids[2], self.ids[0]])
        p = self.page(block, self.ids[0])
        self.assertIn('<form method="post" action="/answers/save" class="dec-form is-sent">', p)
        self.assertIn('<li class="dec dec-queue is-sent" data-dec="{}"'.format(self.ids[0]), block)  # the same card, faded
        self.assertIn('class="btn btn-glass dec-opt is-chosen" name="option" value="yes" formnovalidate aria-pressed="true" disabled>', p)
        self.assertIn('value="no" formnovalidate aria-pressed="false" disabled>', p)
        self.assertNotIn("<textarea", p)  # nothing to type while it waits
        self.assertIn('<input type="hidden" name="old" value="{}">'.format(self.answers()[0].replace('"', "&quot;")), p)
        self.assertIn("sent <span class=\"num\">", p)
        self.assertIn("waiting for the manager", p)
        self.assertIn('formaction="/answers/withdraw" formnovalidate>Withdraw</button>', p)
        # Withdraw: the answer line is gone and the page shows the question open again at once, no manager pass needed
        self.assertEqual(self.server.act_answer_withdraw({"old": [self.answers()[0]], "back": ["/"]}), "/?ok=Withdrawn%2C+telling+the+manager")
        self.assertEqual(self.answers(), [])
        p = self.page(self.home(), self.ids[0])
        self.assertNotIn("waiting for the manager", p)
        self.assertNotIn("disabled", p)
        self.assertIn('value="yes" formnovalidate aria-pressed="false">', p)

    def test_a_taken_answer_leaves_the_block(self):
        self.answer("queue 16:50 #" + self.ids[0], option="yes")
        line = self.answers()[0]
        self.write("answers.md", self.read("answers.md").replace(line, line + " | status: taken 16:58"))
        self.assertEqual([x[0] for x in self.pages(self.home())], [self.ids[1], self.ids[2]])

    def test_the_page_script_pages_with_the_arrows_and_keeps_the_page_in_the_address(self):
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            js = f.read()
        part = js.split("the Need you block: one item per page")[1].split("// ------")[0]
        for needle in ('"ArrowLeft"', '"ArrowRight"', 'a[data-dec-nav]', 'searchParams.set("dec"', "history.replaceState",
                       'dialog[open]'):
            self.assertIn(needle, part)
        # a focused arrow does not hold the live refresh, and gets the focus back after the swap
        self.assertIn('!a.matches("[data-dec-nav]")', js)
        self.assertIn('a[data-dec-nav="', js)


def css_rule(css, selector):
    """The declarations of the one rule whose selector list is exactly `selector`, as a dict."""
    m = re.findall(r"(?m)^" + re.escape(selector) + r" \{([^}]*)\}", css)
    if len(m) != 1:
        raise AssertionError("expected one rule for {!r}, found {}".format(selector, len(m)))
    return dict((k.strip(), v.strip()) for k, v in (d.split(":", 1) for d in m[0].split(";") if d.strip()))


class LongOptionsWrap(unittest.TestCase):
    """A long option ran past the card's right edge and pulled the Other
    answer row with it, because .btn is nowrap and the form's grid track grew to the widest option."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(HERE, "..", "app", "static", "style.css")) as f:
            cls.css = f.read()

    def test_the_form_column_is_never_wider_than_the_card(self):
        form = css_rule(self.css, ".dec-form")
        self.assertEqual(form["display"], "grid")
        self.assertEqual(form["grid-template-columns"], "minmax(0, 1fr)")

    def test_an_option_wraps_left_aligned_and_grows_in_height(self):
        opt = css_rule(self.css, ".dec-opt")
        self.assertEqual(opt["white-space"], "normal")  # .btn sets nowrap
        self.assertEqual(opt["max-width"], "100%")
        self.assertEqual(opt["height"], "auto")
        self.assertEqual(opt["text-align"], "left")
        self.assertEqual(opt["justify-content"], "flex-start")
        self.assertEqual(opt["align-items"], "flex-start")  # the number stays on the first line
        text = css_rule(self.css, ".dec-opt > span:last-child")
        self.assertEqual(text["min-width"], "0")
        self.assertEqual(text["overflow-wrap"], "anywhere")  # a long path or hash breaks too
        self.assertEqual(css_rule(self.css, ".dec-n")["flex"], "none")

    def test_question_details_and_other_answer_stay_inside(self):
        for sel in (".dec-q", ".dec-details"):
            self.assertEqual(css_rule(self.css, sel)["overflow-wrap"], "anywhere", sel)
        self.assertEqual(css_rule(self.css, ".dec-custom")["flex-wrap"], "wrap")  # narrow window: Send drops below
        # the open free text is a whole row: Chromium's ::details-content box is dissolved and .dec-custom spans the
        # options row, its textarea growing to the width with Send at the end of the same line
        self.assertEqual(css_rule(self.css, ".dec-other[open]::details-content")["display"], "contents")
        # closed, the box itself hides the text: display: contents on the closed box would show it (the hiding sits on
        # the box) and the form would appear under every question
        self.assertEqual(css_rule(self.css, ".dec-other:not([open])::details-content")["display"], "none")
        self.assertEqual(css_rule(self.css, ".dec-other[open] > .dec-custom")["flex"], "1 1 100%")
        self.assertEqual(css_rule(self.css, ".dec-custom textarea")["flex"], "1 1 0")
        # .btn's nowrap still applies to every other button, and no later rule turns an option back to nowrap
        self.assertEqual(css_rule(self.css, ".btn")["white-space"], "nowrap")
        self.assertNotRegex(self.css, r"\.dec-opt[^{]*\{[^}]*white-space: nowrap")


if __name__ == "__main__":
    unittest.main()
