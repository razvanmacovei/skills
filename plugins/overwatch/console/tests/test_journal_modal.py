"""The task's journal opens over the task page (a dialog outside every live region, filled from the /journal page),
and the /journal page itself always leads back to its task. Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import importlib
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, HERE)

from test_v6_images import LEDGER, PROJECTS  # noqa: E402

JOURNAL = "# shot task journal\nupdated: 2026-10-24 10:00 by shot-task\n## Plan\n- [x] 09:00 first step\n## Done\n- a thing\n"


class JournalModalTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        for name, text in {"projects.md": PROJECTS, "ledger.md": LEDGER, "journals/shot-task.md": JOURNAL}.items():
            with open(os.path.join(self.dir, name), "w") as f:
                f.write(text)
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": []}
            return {"/repos": {"repos": []}, "/capacity": {"text": ""}}.get(path, {"facts": {}, "events": []})
        self.server.bridge = fake
        self.server.bridge_cached = lambda path, timeout=60: fake(path)

    def tearDown(self):
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def test_the_journal_link_opens_a_dialog_on_the_task_page(self):
        page = self.server.task_page({}, "shot-task")
        # no Journal entry in a menu: the journal opens from its link in the facts or the timeline
        self.assertNotIn('data-journal-open>Journal</a>', page)
        self.assertNotIn("menu-link", page)
        self.assertIn('href="/journal?f=shot-task.md" data-journal-open>', page)
        # Delete is one of the action buttons, confirmed in place, and the "..." menu is gone without other sessions
        head = page.split('<div class="actions">', 1)[1].split("</header>", 1)[0]
        self.assertIn('<details class="reveal confirm"><summary class="btn btn-glass btn-sm quiet-danger">Delete</summary>', head)
        self.assertIn('action="/projects/delete"', head)
        self.assertNotIn('aria-label="More"', head)
        self.assertLess(head.index('>Delete</summary>'), head.index('<span hidden data-live-worker') if 'data-live-worker' in head else len(head))
        dialog = re.search(r'<dialog class="compose journal-pop glass-float" id="journal-pop" data-journal[^>]*>(.*?)</dialog>',
                           page, re.S)
        self.assertIsNotNone(dialog)
        for part in ("data-journal-close", "data-journal-body", 'aria-label="Close"', "data-journal-page"):
            self.assertIn(part, dialog.group(1))
        # outside every live region (a refresh never empties an open journal): after the head region, before the next
        head_end = page.index('data-live="head">') + len(page.split('data-live="head">', 1)[1].split("<dialog", 1)[0])
        self.assertGreater(page.index('id="journal-pop"'), head_end)
        self.assertLess(page.index("</dialog>", page.index('id="journal-pop"')), page.index('data-live="callout"'))
        self.assertNotIn('data-live', dialog.group(1))

    def test_no_dialog_without_a_journal(self):
        page = self.server.task_page({}, "quiet-task")
        self.assertNotIn("data-journal-open", page)
        self.assertNotIn('id="journal-pop"', page)

    def test_the_journal_page_links_back_to_its_task(self):
        page = self.server.journal_page({"f": ["shot-task.md"]})
        self.assertIn('<a href="/task/shot-task" data-back-task>← Back to shot task</a>', page)
        self.assertIn("<article class=\"glass card\">", page)  # what the dialog takes
        gone = self.server.journal_page({"f": ["nobody.md"]})
        self.assertNotIn("data-back-task", gone)  # no task to go back to: Tasks only
        self.assertIn('href="/tasks"', gone)

    def test_the_dialog_script_closes_and_returns_focus(self):
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            js = f.read()
        block = js.split('var journal = document.querySelector("dialog[data-journal]");', 1)[1].split("// ----", 1)[0]
        self.assertIn("journal.showModal()", block)
        self.assertIn('journal.addEventListener("close", function () { if (jOpener) jOpener.focus(); });', block)
        self.assertIn("ev.target === journal", block)  # a click on the backdrop closes it
        self.assertIn("location.href = link.href", block)  # a failed fetch still opens the page


if __name__ == "__main__":
    unittest.main()
