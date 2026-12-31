"""The prompt in the launch form: for an Active row the bridge returns what bin/spawn.sh would write, with every field
filled; for anything else the plain template. Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import importlib
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bridge"))

LEDGER = """# Overwatch ledger

## Manager

- session: overwatch, id aaaaaaaa (ListAgents ref 1234ab)
"""


class LaunchPrompt(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        state = os.path.join(self.dir, "state")
        os.makedirs(os.path.join(state, "prompts")); os.makedirs(os.path.join(self.dir, "shop-api"))
        for name, text in (("ledger.md", LEDGER), ("decisions.md", ""), ("settings.json", "{}"),
                           ("projects.md", "# Projects\n\n## Active\n\n- slow refunds | one refund a second | APP-12 | #repo shop-api #size S\n\n## Done\n")):
            with open(os.path.join(state, name), "w") as f:
                f.write(text)
        os.makedirs(os.path.join(self.dir, "home"))
        with open(os.path.join(self.dir, "home", ".claude.json"), "w") as f:
            json.dump({"projects": {os.path.join(self.dir, "shop-api"): {"hasTrustDialogAccepted": True}}}, f)
        import ow_bridge
        self.b = importlib.reload(ow_bridge)
        self.b.STATE = state
        self.b.ENV = dict(self.b.ENV, OW_STATE=state, OW_WORKSPACE=self.dir, HOME=os.path.join(self.dir, "home"))
        self.b.agents = lambda *a: []

    def test_an_active_row_gets_the_filled_prompt(self):
        text = self.b.worker_template("slow refunds", "ow-refunds-2")["text"]
        self.assertTrue(text.startswith("You are one worker session named ow-refunds-2 in"), text[:200])
        self.assertIn("session id aaaaaaaa", text)
        self.assertIn("Size: S", text)
        self.assertNotRegex(text, r"<[A-Z][A-Z-]+>")
        self.assertEqual(os.listdir(os.path.join(self.b.STATE, "prompts")), [])  # nothing is left, nothing was started

    def test_anything_else_gets_the_template(self):
        for row in ("", "no such row", "--redeploy"):
            self.assertIn("<OVERWATCH-ID>", self.b.worker_template(row)["text"], row)


if __name__ == "__main__":
    unittest.main()
