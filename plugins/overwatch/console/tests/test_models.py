"""The model dropdowns: the bridge reads the installed claude's model catalog (~/.claude/cache/model-catalog,
surfaces.cc) without running claude, re-reads it when the file changes and falls back to the four current models;
settings.json keeps full ids (worker_model, manager_model) and accepts a new release without a code change; Settings
draws both dropdowns with the name and version, the older models in their own group.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import importlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, os.path.join(HERE, "..", "bridge"))
sys.path.insert(0, HERE)
import settings as cfg  # noqa: E402
import views  # noqa: E402

from test_v6_images import LEDGER, PROJECTS  # noqa: E402


def catalog(models):
    return {"version": 1, "fetchedAt": 1, "staleAt": 2, "document": {"surfaces": {
        "cc": {"model_selector_config": [{"id": "cc", "models": models}]},
        "chat": {"model_selector_config": [{"id": "chat", "models": [{"id": "claude-chat-only", "name": "Chat"}]}]}}}}


CURRENT = [{"id": "claude-opus-5-6", "name": "Opus 5.6", "section": "main", "runtime": {}},
           {"id": "claude-sonnet-5-6", "name": "Sonnet 5.6", "section": "main"},
           {"id": "claude-opus-4-8", "name": "Opus 4.8", "section": "overflow"},
           {"id": "claude-haiku-5-5", "name": "Haiku 5.5", "section": "main"},
           {"id": "not a model", "name": "x", "section": "main"}]


class BridgeModelsTest(unittest.TestCase):
    def setUp(self):
        import ow_bridge
        self.b = importlib.reload(ow_bridge)
        self.dir = tempfile.mkdtemp()
        self.b.MODEL_CATALOG_DIR = self.dir
        self.b.run = lambda *a, **k: self.fail("GET /models must never run a command")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def write(self, name, obj, mtime=None):
        path = os.path.join(self.dir, name)
        with open(path, "w") as f:
            f.write(obj if isinstance(obj, str) else json.dumps(obj))
        if mtime:
            os.utime(path, (mtime, mtime))
        return path

    def test_reads_the_claude_code_surface_current_models_first(self):
        self.write("published-abc.json", catalog(CURRENT))
        self.write("published-floor.json", {"version": 1, "sources": {}})
        r = self.b.do_models()
        self.assertEqual(r["source"], "catalog")
        self.assertEqual([(m["id"], m["name"], m["section"]) for m in r["models"]],
                         [("claude-opus-5-6", "Opus 5.6", "main"), ("claude-sonnet-5-6", "Sonnet 5.6", "main"),
                          ("claude-haiku-5-5", "Haiku 5.5", "main"), ("claude-opus-4-8", "Opus 4.8", "overflow")])
        self.assertEqual(set(r["models"][0]), {"id", "name", "section"})  # nothing else of the catalog leaves the Mac

    def test_falls_back_to_the_four_current_models(self):
        r = self.b.do_models()  # no catalog at all
        self.assertEqual((r["source"], [m["name"] for m in r["models"]]),
                         ("fallback", ["Opus 5.6", "Sonnet 5.6", "Haiku 5.5", "Fable 5.2"]))
        self.assertIn("no published", r["reason"])
        self.write("published-bad.json", "{not json")
        self.assertEqual(self.b.do_models()["source"], "fallback")
        self.write("published-bad.json", catalog([{"id": "claude-opus-4-8", "name": "Opus 4.8", "section": "overflow"}]), time.time() + 5)
        self.assertEqual(self.b.do_models()["source"], "fallback")  # no current model: the list would mislead

    def test_rereads_only_when_the_catalog_changes(self):
        path = self.write("published-abc.json", catalog(CURRENT), time.time() - 100)
        first = self.b.do_models()
        reads = []
        real = self.b._catalog_models
        self.b._catalog_models = lambda p: reads.append(p) or real(p)
        self.assertIs(self.b.do_models(), first)
        self.assertEqual(reads, [])
        self.write("published-abc.json", catalog(CURRENT[1:]), time.time())
        self.assertEqual(self.b.do_models()["models"][0]["id"], "claude-sonnet-5-6")
        self.assertEqual(reads, [path])

    def test_the_route_is_registered(self):
        src = open(os.path.join(HERE, "..", "bridge", "ow_bridge.py")).read()
        self.assertIn('"/models": do_models,', src)


class SettingsModelTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_full_ids_any_release_and_the_manager_default(self):
        self.assertEqual(cfg.load(self.dir)[0]["manager_model"], "claude-opus-5-6")
        s = cfg.save(self.dir, {"worker_model": "claude-opus-5-6", "manager_model": "claude-fable-5-2"})
        self.assertEqual((s["worker_model"], s["manager_model"]), ("claude-opus-5-6", "claude-fable-5-2"))
        for bad in ("gpt-5", "claude-", "opus", "claude-Opus", "claude-opus 5", "claude-opus;rm"):
            with self.assertRaises(Exception, msg=bad):
                cfg.save(self.dir, {"manager_model": bad})
        with open(os.path.join(self.dir, "settings.json")) as f:
            self.assertEqual(json.load(f)["manager_model"], "claude-fable-5-2")  # a refused value never lands


class SettingsPageModelsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        for name, text in {"projects.md": PROJECTS, "ledger.md": LEDGER}.items():
            with open(os.path.join(self.dir, name), "w") as f:
                f.write(text)
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        self.answers = {"/models": {"models": [m for m in CURRENT if m["id"] != "not a model"], "source": "catalog"}}

        def fake(path, body=None, timeout=60):
            if path in self.answers:
                if isinstance(self.answers[path], Exception):
                    raise self.answers[path]
                return self.answers[path]
            if path.startswith("/agents"):
                return {"sessions": []}
            return {"/repos": {"repos": []}, "/capacity": {"text": ""}}.get(path, {"facts": {}, "events": []})
        self.server.bridge = fake
        self.server.bridge_cached = lambda path, timeout=60: fake(path)

    def tearDown(self):
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def select(self, page, key):
        return re.search(r'<select id="s-{}"[^>]*>(.*?)</select>'.format(key), page, re.S).group(1)

    def test_both_dropdowns_list_the_catalog_by_name_and_version(self):
        cfg.save(self.dir, {"worker_model": "claude-opus-5-6"})
        page = self.server.settings_page({})
        names = lambda key: re.findall(r">([^<]+)</option>", self.select(page, key))
        # current models only: the older ones claude still offers never appear
        self.assertEqual(names("worker_model"), ["Opus 5.6", "Sonnet 5.6", "Haiku 5.5"])
        self.assertEqual(names("manager_model"), ["Opus 5.6", "Sonnet 5.6", "Haiku 5.5"])
        for key in ("worker_model", "manager_model"):
            sel = self.select(page, key)
            self.assertNotIn("optgroup", sel)
            self.assertNotIn("Opus 4.8", sel)
        self.assertIn('<option value="claude-opus-5-6" selected>Opus 5.6</option>', self.select(page, "worker_model"))
        # the manager default (claude-opus-5-6) is not in this catalog: still shown and selected, never lost
        self.assertIn('<option value="claude-opus-5-6" selected>Opus 5.6</option>', self.select(page, "manager_model"))
        self.assertNotIn('name="worker_model" value=', page)  # the segmented Opus / Sonnet / Fable control is gone

    def test_bridge_down_or_older_bridge_shows_the_four_current_models(self):
        self.answers["/models"] = self.server.BridgeDown("refused")
        page = self.server.settings_page({})
        names = re.findall(r">([^<]+)</option>", self.select(page, "worker_model"))
        self.assertEqual(names, ["Opus 5.6", "Sonnet 5.6", "Haiku 5.5", "Fable 5.2"])
        self.answers["/models"] = self.server.UserError("no such route")
        self.assertIn(">Fable 5.2</option>", self.select(self.server.settings_page({}), "manager_model"))

    def test_launch_form_offers_a_settings_default_outside_its_three(self):
        cfg.save(self.dir, {"worker_model": "claude-haiku-5-5"})
        page = self.server.task_page({"launch": ["1"]}, "quiet-task")
        self.assertIn('value="claude-haiku-5-5" checked><span>haiku-5-5</span>', page)


if __name__ == "__main__":
    unittest.main()
