"""Settings and queue additions approved 2026-10-28 (10:11, 10:14): manager_compact_tokens / worker_compact_tokens
(0 = no --autocompact flag, so a file without them behaves as before), quiet_hours, size_models, review_depth, each
validated in settings.coerce and shown on the Settings page; save takes the mkdir lock beside settings.json that the
skill's settings-set.sh takes too; the skill's bin/settings_spec.py mirrors SPEC exactly. A queue line whose text
starts with "Proposal:" (the skill's propose.sh) renders with the settings icon and its evidence shown in full.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import importlib
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, HERE)
import data  # noqa: E402
import settings as cfg  # noqa: E402
import statefiles as sf  # noqa: E402

SKILL_BIN = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "skills", "manage", "bin"))
NEW = ("manager_compact_tokens", "worker_compact_tokens", "quiet_hours", "review_depth")
# on the Settings page since 2026-10-28 (worker_compact_tokens stays in the file only; size_models is gone: the manager
# picks a model per row with #model)
ON_PAGE = ("manager_compact_tokens", "quiet_hours", "review_depth")


class Coerce(unittest.TestCase):
    def test_tokens(self):
        for v, want in (("0", 0), ("", 0), (0, 0), ("50000", 50000), (200000, 200000), ("900000", 900000)):
            self.assertEqual(cfg.coerce("worker_compact_tokens", v), want, v)
        for v in ("49999", "900001", "lots", True, "-1"):
            with self.assertRaises((ValueError, TypeError), msg=v):
                cfg.coerce("manager_compact_tokens", v)

    def test_window(self):
        self.assertEqual(cfg.coerce("quiet_hours", " 22:00-07:00 "), "22:00-07:00")
        self.assertEqual(cfg.coerce("quiet_hours", ""), "")
        for v in ("22:00", "24:00-07:00", "07:00-07:00", "22-7"):
            with self.assertRaises(ValueError, msg=v):
                cfg.coerce("quiet_hours", v)

    def test_size_models_is_gone(self):
        self.assertNotIn("size_models", cfg.SPEC)
        with self.assertRaises(ValueError):
            cfg.coerce("size_models", "S=sonnet")

    def test_review_depth(self):
        self.assertEqual(cfg.coerce("review_depth", "full"), "full")
        with self.assertRaises(ValueError):
            cfg.coerce("review_depth", "medium")


class File(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_a_file_without_the_keys_reads_as_unset(self):
        with open(os.path.join(self.dir, "settings.json"), "w") as f:
            json.dump({"version": 1, "worker_model": "claude-opus-5-6"}, f)
        s = cfg.load(self.dir)[0]
        self.assertEqual([s[k] for k in NEW], [0, 0, "", "light"])
        with open(os.path.join(self.dir, "settings.json"), "w") as f:  # an old file with size_models still reads
            json.dump({"version": 1, "size_models": "S=sonnet"}, f)
        self.assertNotIn("size_models", cfg.load(self.dir)[0])
        cfg.save(self.dir, {"quiet_hours": "22:00-07:00"})  # and a save keeps the key it no longer knows
        with open(os.path.join(self.dir, "settings.json")) as f:
            self.assertEqual(json.load(f)["size_models"], "S=sonnet")

    def test_save_takes_the_lock_beside_the_file(self):
        cfg.save(self.dir, {"quiet_hours": "22:00-07:00", "worker_compact_tokens": "150000"})
        with open(os.path.join(self.dir, "settings.json")) as f:
            raw = json.load(f)
        self.assertEqual((raw["quiet_hours"], raw["worker_compact_tokens"]), ("22:00-07:00", 150000))
        os.mkdir(os.path.join(self.dir, ".settings.json.lock"))  # settings-set.sh is writing
        old = sf.LOCK_WAIT
        sf.LOCK_WAIT = 0.2
        try:
            with self.assertRaises(sf.StateBusy):
                cfg.save(self.dir, {"quiet_hours": ""})
        finally:
            sf.LOCK_WAIT = old
        with open(os.path.join(self.dir, "settings.json")) as f:
            self.assertEqual(json.load(f)["quiet_hours"], "22:00-07:00")


@unittest.skipUnless(os.path.exists(os.path.join(SKILL_BIN, "settings_spec.py")), "skill bin not on this machine")
class SkillMirror(unittest.TestCase):
    def test_the_skill_validates_with_the_same_rules(self):
        sys.path.insert(0, SKILL_BIN)
        try:
            import settings_spec
            importlib.reload(settings_spec)
        finally:
            sys.path.remove(SKILL_BIN)
        self.assertEqual(settings_spec.SPEC, cfg.SPEC)
        self.assertTrue(set(settings_spec.PROPOSAL_KEYS) <= set(cfg.SPEC))
        for k in ("pull_requests", "merge_dev_default"):
            self.assertNotIn(k, settings_spec.PROPOSAL_KEYS)
        for k in ("tracker_cards", "auto_staff"):  # gone from both tables
            self.assertNotIn(k, settings_spec.SPEC)
        self.assertNotIn("size_models", settings_spec.PROPOSAL_KEYS)
        for key, value in (("quiet_hours", "22:00-07:00"), ("worker_compact_tokens", ""), ("monitor_minutes", "100")):
            self.assertEqual(settings_spec.coerce(key, value), cfg.coerce(key, value))


class Pages(unittest.TestCase):
    LEDGER = """# Ledger
## Manager
- session: overwatch, id e420e1b0

## Decision queue

- 08:03 | overwatch | Proposal: set quiet_hours to 22:00-07:00 | options: Apply; Skip | details: 90% of 30 passes between 22:00 and 07:00 in the last 3 days were quiet

## Notify log
"""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        with open(os.path.join(self.dir, "projects.md"), "w") as f:
            f.write("# Projects\n\n## Active\n\n## Parked by the owner\n\n## Done (move rows here, newest first)\n")
        with open(os.path.join(self.dir, "ledger.md"), "w") as f:
            f.write(self.LEDGER)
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
            if path == "/models":
                return {"models": []}
            return {}
        self.server.bridge = fake

    def tearDown(self):
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def test_settings_rows(self):
        page = self.server.settings_page({})
        for key in ON_PAGE:
            self.assertIn('data-set-row="{}"'.format(key), page, key)
        for key in ("worker_compact_tokens", "size_models"):  # off the page
            self.assertNotIn('data-set-row="{}"'.format(key), page, key)
        self.assertIn('<input type="text" class="set-text-in" id="s-quiet_hours" name="quiet_hours" value=""', page)
        self.assertIn('<option value="0" selected>Claude&#x27;s default</option>', page)
        self.assertIn('<option value="150000">150k tokens</option>', page)
        self.assertIn('<option value="light" selected>Light</option>', page)
        self.assertIn("Light: small tasks get one reviewer instead of the full review.", page)

    def test_settings_json_validates(self):
        got = self.server.act_settings_json({"quiet_hours": ["23:00-06:00"]})
        self.assertEqual(got["settings"]["quiet_hours"], "23:00-06:00")
        with self.assertRaises(sf.StateError):
            self.server.act_settings_json({"quiet_hours": ["22"]})

    def test_proposal_renders_with_icon_and_evidence(self):
        item = data.decision_queue(data.sections(self.LEDGER)["Decision queue"])[0]
        self.assertTrue(item["proposal"])
        html = self.server.dashboard_page({})
        page = html.split('data-dec="{}"'.format(item["key"].rpartition("#")[2]))[1].split("</li>")[0]
        self.assertIn('<span class="need-kind k-proposal"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3.5 6.5h7', page)
        self.assertIn('<p class="dec-details dec-evidence"><span class="dec-ev">evidence</span> 90% of 30 passes', page)
        self.assertIn('name="option" value="Apply"', page)
        self.assertIn('name="option" value="Skip"', page)
        self.assertNotIn("k-question", page)


if __name__ == "__main__":
    unittest.main()
