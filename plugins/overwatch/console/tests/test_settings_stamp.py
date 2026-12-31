"""A Settings page saves only against the settings.json it was built from: the form carries stamp() (the file's
mtime) as the hidden field "loaded"; a save whose stamp is older than the file (the manager's settings-set.sh or
another tab changed it meanwhile) is refused with nothing written, and a successful /settings.json reply returns the
new stamp so the live tab keeps working. Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import settings as cfg  # noqa: E402
import statefiles as sf  # noqa: E402


class Stamp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "settings.json")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_missing_file_is_zero(self):
        self.assertEqual(cfg.stamp(self.dir), "0")

    def test_stale_stamp_refused_nothing_written(self):
        cfg.save(self.dir, {"worker_compact_tokens": "200000"})
        old = cfg.stamp(self.dir)
        time.sleep(0.01)
        # the manager's settings-set.sh (or another tab) moves the file
        with open(self.path) as f:
            obj = json.load(f)
        obj["worker_compact_tokens"] = 150000
        with open(self.path, "w") as f:
            json.dump(obj, f)
        os.utime(self.path, None)
        with self.assertRaises(sf.StateError) as cm:
            cfg.save(self.dir, {"worker_compact_tokens": "0"}, expect=old)
        self.assertIn("reload the page", str(cm.exception))
        self.assertEqual(cfg.load(self.dir)[0]["worker_compact_tokens"], 150000)

    def test_fresh_stamp_saves_and_moves(self):
        cfg.save(self.dir, {"worker_compact_tokens": "200000"})
        cur = cfg.stamp(self.dir)
        time.sleep(0.01)
        out = cfg.save(self.dir, {"worker_compact_tokens": "0"}, expect=cur)
        self.assertEqual(out["worker_compact_tokens"], 0)
        self.assertNotEqual(cfg.stamp(self.dir), cur)

    def test_no_stamp_means_no_check(self):
        cfg.save(self.dir, {"pull_requests": "false"})
        out = cfg.save(self.dir, {"pull_requests": "true"})
        self.assertTrue(out["pull_requests"])

    def test_first_save_against_missing_file(self):
        out = cfg.save(self.dir, {"pull_requests": "false"}, expect="0")
        self.assertFalse(out["pull_requests"])


class Wiring(unittest.TestCase):
    """The page carries the stamp, both save handlers pass it, app.js sends and refreshes it."""

    def read(self, rel):
        with open(os.path.join(HERE, "..", "app", rel)) as f:
            return f.read()

    def test_form_hidden_field(self):
        self.assertIn('<input type="hidden" name="loaded" value="{stamp}">', self.read("views.py"))
        self.assertIn('stamp=ctx.get("settings_stamp", "")', self.read("views.py"))

    def test_server_passes_expect(self):
        src = self.read("server.py")
        self.assertIn('ctx["settings_stamp"] = cfg.stamp(STATE)', src)
        self.assertEqual(src.count('expect=one(f, "loaded") or None'), 2)
        self.assertIn('"stamp": cfg.stamp(STATE)', src)

    def test_js_sends_and_refreshes(self):
        js = self.read("static/app.js")
        self.assertIn('body.set("loaded", stamp.value)', js)
        self.assertIn("stamp.value = res.j.stamp", js)


if __name__ == "__main__":
    unittest.main()
