"""Settings: settings.json read and write (defaults when missing, atomic, unknown keys kept, a corrupt file never
overwritten), the Settings page and its routes, the nav order, the ticket switch that hides the Dashboard checkbox,
the capacity verdict and image retention taken from Settings, and the nav logo that follows the pool colour.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import http.client
import importlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock
from urllib.parse import urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, HERE)
import data  # noqa: E402
import settings as cfg  # noqa: E402
import statefiles as sf  # noqa: E402
import views  # noqa: E402

from test_v6_images import LEDGER, PROJECTS  # noqa: E402

# Read and written by the server and the manager, but too technical for the page: settings.json only.
FILE_ONLY = ("load5_max", "mem_min_gb")


class FileTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "settings.json")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def raw(self):
        with open(self.path) as f:
            return json.load(f)

    def test_defaults_when_missing_and_reading_never_writes(self):
        s, err = cfg.load(self.dir)
        self.assertEqual(err, "")
        self.assertEqual(s["version"], 1)
        self.assertNotIn("tracker_cards", s)  # no ticket switch in the UI: the card key lives in the title
        self.assertNotIn("auto_staff", s)
        self.assertIs(s["pull_requests"], True)  # today's behaviour
        self.assertIs(s["merge_dev_default"], False)
        self.assertEqual((s["max_workers"], s["mem_min_gb"], s["load5_max"]), (8, 6, 0))
        self.assertEqual((s["worker_model"], s["monitor_minutes"], s["digest_time"], s["attachment_days"]),
                         ("claude-opus-5-6", 15, "08:03", 30))
        self.assertFalse(os.path.exists(self.path))

    def test_save_writes_version_and_keeps_unknown_keys(self):
        with open(self.path, "w") as f:
            json.dump({"version": 1, "manager_note": "mine", "nested": {"a": 1}, "max_workers": 4}, f)
        out = cfg.save(self.dir, {"pull_requests": "false", "max_workers": "3"})
        raw = self.raw()
        self.assertEqual(raw["manager_note"], "mine")
        self.assertEqual(raw["nested"], {"a": 1})
        self.assertIs(raw["pull_requests"], False)
        self.assertEqual(raw["max_workers"], 3)
        self.assertEqual(raw["version"], 1)
        self.assertEqual(list(raw)[0], "version")
        self.assertEqual(out["max_workers"], 3)

    def test_a_newer_version_passes_through(self):
        with open(self.path, "w") as f:
            json.dump({"version": 7}, f)
        cfg.save(self.dir, {"pull_requests": "false"})
        self.assertEqual(self.raw()["version"], 7)
        self.assertIs(self.raw()["pull_requests"], False)

    def test_save_creates_the_file_with_a_version(self):
        cfg.save(self.dir, {"worker_model": "claude-sonnet-5-6"})
        self.assertEqual(self.raw(), {"version": 1, "worker_model": "claude-sonnet-5-6"})

    def test_bad_or_unknown_values_are_refused_and_change_nothing(self):
        cfg.save(self.dir, {"max_workers": "5"})
        before = open(self.path).read()
        for k, v in (("max_workers", "0"), ("max_workers", "99"), ("max_workers", "x"), ("pull_requests", "maybe"), ("tracker_cards", "true"),
                     ("worker_model", "gpt"), ("digest_time", "25:00"), ("digest_time", "8:3"), ("rm_rf", "1")):
            with self.assertRaises(sf.StateError, msg=(k, v)):
                cfg.save(self.dir, {k: v})
        self.assertEqual(open(self.path).read(), before)

    def test_values_out_of_range_in_the_file_fall_back_to_defaults(self):
        with open(self.path, "w") as f:
            json.dump({"max_workers": 500, "pull_requests": "no", "digest_time": 8, "attachment_days": True}, f)
        s, _ = cfg.load(self.dir)
        self.assertEqual(s["max_workers"], 8)
        self.assertIs(s["pull_requests"], False)  # a word a person would write is understood
        self.assertEqual(s["digest_time"], "08:03")
        self.assertEqual(s["attachment_days"], 30)  # a bool is not a number of days

    def test_a_corrupt_file_is_never_overwritten(self):
        with open(self.path, "w") as f:
            f.write("{not json")
        s, err = cfg.load(self.dir)
        self.assertIn("not valid JSON", err)
        self.assertEqual(s["max_workers"], 8)
        with self.assertRaises(sf.StateError):
            cfg.save(self.dir, {"pull_requests": "true"})
        self.assertEqual(open(self.path).read(), "{not json")
        cfg.ensure(self.dir)
        self.assertEqual(open(self.path).read(), "{not json")

    def test_write_is_atomic(self):
        cfg.save(self.dir, {"max_workers": "5"})
        before = open(self.path).read()
        with mock.patch("settings.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                cfg.save(self.dir, {"max_workers": "6"})
        self.assertEqual(open(self.path).read(), before)  # the old file is whole
        self.assertEqual(os.listdir(self.dir), ["settings.json"])  # and no temp file is left behind
        with mock.patch("settings.os.replace", wraps=os.replace) as rep:
            cfg.save(self.dir, {"max_workers": "6"})
        src, dst = rep.call_args[0]
        self.assertEqual(os.path.dirname(src), self.dir)  # the temp file sits next to it: rename, never a copy
        self.assertEqual(dst, self.path)
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o644)

    def test_ensure_creates_once(self):
        cfg.ensure(self.dir)
        self.assertEqual(self.raw(), cfg.defaults())
        cfg.save(self.dir, {"max_workers": "2"})
        cfg.ensure(self.dir)
        self.assertEqual(self.raw()["max_workers"], 2)


CAP = "host=mac cores=14 mem=36G\nload1=3 load5=4.20 load15=4 free=9G\nsessions=5 workers=3 max_workers=8 golangci_lint_running=no\n" \
      "verdict=SPAWN_OK\n"


class CapacityTest(unittest.TestCase):
    def test_the_verdict_follows_settings(self):
        s = cfg.defaults()
        self.assertTrue(data.capacity(CAP, s)["ok"])
        self.assertEqual(data.capacity(CAP, s)["max"], "8")
        s["max_workers"] = 3
        c = data.capacity(CAP, s)
        self.assertEqual((c["ok"], c["max"], c["reason"]), (False, "3", "every slot is in use"))
        s.update(max_workers=8, load5_max=4)
        self.assertEqual(data.capacity(CAP, s)["reason"], "the laptop is busy")
        s.update(load5_max=0, mem_min_gb=12)
        self.assertEqual(data.capacity(CAP, s)["reason"], "memory is low")
        self.assertTrue(data.capacity(CAP)["ok"])  # without settings, the bridge's verdict as before
        self.assertEqual(data.capacity("", s)["max"], "?")  # nothing to work it out from: unchanged


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        for name, text in {"projects.md": PROJECTS, "ledger.md": LEDGER}.items():
            with open(os.path.join(self.dir, name), "w") as f:
                f.write(text)
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        self.server.Handler.log_message = lambda *a: None

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": []}
            if path == "/repos":
                return {"repos": []}
            if path == "/capacity":
                return {"text": CAP}
            if path.startswith("/facts"):
                return {"facts": {}}
            if path.startswith("/stream"):
                return {"events": []}
            return {}
        self.server.bridge = fake
        self.server.bridge_cached = lambda path, timeout=60: fake(path)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), self.server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def req(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        h = {"Host": "127.0.0.1", "Origin": "http://127.0.0.1:7316"}
        h.update(headers or {})
        conn.request(method, path, body=body, headers=h)
        res = conn.getresponse()
        out = (res.status, res.read().decode(), res.getheader("Location", ""))
        conn.close()
        return out

    def form(self, path, fields):
        return self.req("POST", path, urlencode(fields, doseq=True), {"Content-Type": "application/x-www-form-urlencoded"})

    def stored(self):
        with open(os.path.join(self.dir, "settings.json")) as f:
            return json.load(f)

    def test_dock_order_and_no_bell_in_the_chrome(self):
        page = self.server.dashboard_page({})
        nav = re.search(r'<nav class="dock" aria-label="Views">(.*?)</nav>', page, re.S).group(1)
        self.assertEqual(re.findall(r'<span class="dock-word">([A-Za-z]+)</span>', nav), ["overwatch", "Tasks", "Settings"])
        self.assertEqual(re.findall(r'href="([^"]+)"', nav), ["/", "/tasks", "/settings"])
        chrome = page.split('<main', 1)[0]
        self.assertNotIn("data-bell", chrome)
        self.assertIn("data-theme-summary", chrome.split('<div class="corner">')[1])  # the theme icon sits in the corner
        st, body, _ = self.req("GET", "/settings")
        self.assertEqual(st, 200)
        self.assertIn('<a class="dock-item" href="/settings" aria-current="page"', body)

    def test_settings_page_shows_every_setting_and_only_the_manager_block_is_live(self):
        page = self.server.settings_page({})
        # the refresh must never swap a control under the cursor: the settings form sits outside the one live region
        self.assertEqual(re.findall(r'data-live="([^"]+)"', page.split('<main', 1)[1]), ["manager"])
        self.assertNotIn("data-settings", page.split('data-live="manager">', 1)[1].split('action="/settings/save"', 1)[0])
        for key in cfg.SPEC:
            if key not in FILE_ONLY + ("worker_compact_tokens",):  # off the page since 2026-10-28, kept in the file
                self.assertIn('data-set-row="{}"'.format(key), page, key)
        for gone in ("tracker_cards", "Ticket cards", "auto_staff", "Auto-staff"):  # no ticket in Settings
            self.assertNotIn(gone, page)
        self.assertIn('name="pull_requests" value="true" checked', page)  # on by default
        self.assertIn('data-bell', page)
        self.assertNotIn("data-notify-event=", page)  # Notifications keeps only its switch
        self.assertNotIn("Notify me about", page)
        self.assertEqual(page.count("data-theme-set="), 6)  # three in the bar's menu, three on the page
        for label in ("Pull requests", "Notifications", "Theme"):
            self.assertIn(">{}<".format(label), page)
        self.assertNotIn("<noscript><div", page.split("data-settings>", 1)[0])  # the no-JS Save sits inside the form

    def test_no_tracker_checkbox_and_no_tracker_request_anywhere(self):
        # the prompt has no "Ticket card" box and the task page no Request ticket button; a card is asked for in words
        self.assertNotIn('name="tracker"', self.server.dashboard_page({}))
        self.assertNotIn("Request ticket", self.server.task_page({}, "quiet-task"))
        st, _, loc = self.form("/tracker/request", {"task": "quiet task", "back": "/task/quiet-task"})
        self.assertEqual(st, 404)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "tracker-requests.md")))

    def test_json_save_refuses_bad_input(self):
        st, body, _ = self.form("/settings.json", {"max_workers": "100"})
        self.assertEqual(st, 400)
        self.assertIn("max_workers", json.loads(body)["error"])
        st, body, _ = self.form("/settings.json", {"evil": "1"})
        self.assertEqual(st, 400)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "settings.json")))
        st, _, _ = self.req("POST", "/settings.json", urlencode({"pull_requests": "false"}),
                            {"Content-Type": "application/x-www-form-urlencoded", "Origin": "http://evil.example"})
        self.assertEqual(st, 403)

    def test_overwatch_localhost_through_the_proxy_passes_the_host_and_origin_guards(self):
        local = {"Host": "overwatch.localhost", "Origin": "http://overwatch.localhost"}
        st, _, _ = self.req("GET", "/settings", headers=local)
        self.assertEqual(st, 200)
        st, _, _ = self.req("GET", "/settings", headers={"Host": "evil.example"})
        self.assertEqual(st, 403)
        form = {"Content-Type": "application/x-www-form-urlencoded"}
        st, _, _ = self.req("POST", "/settings.json", urlencode({"pull_requests": "false"}), dict(form, **local))
        self.assertEqual(st, 200)
        st, _, _ = self.req("POST", "/settings.json", urlencode({"pull_requests": "true"}),
                            dict(form, Host="overwatch.localhost", Origin="http://evil.example"))
        self.assertEqual(st, 403)
        self.assertIs(self.stored()["pull_requests"], False)
        self.assertEqual(self.server.referer_back("http://overwatch.localhost/tasks?f=done"), "/tasks?f=done")
        for direct in ("127.0.0.1:7316", "localhost:7316"):  # the direct address keeps working next to the name
            st, _, _ = self.req("POST", "/settings.json", urlencode({"pull_requests": "true"}),
                                dict(form, Host=direct, Origin="http://" + direct))
            self.assertEqual(st, 200, direct)
        # The old .local name is gone: the proxy no longer routes it, and the guards refuse it.
        st, _, _ = self.req("GET", "/settings", headers={"Host": "overwatch.local"})
        self.assertEqual(st, 403)

    def test_the_form_without_javascript_saves_everything(self):
        st, _, loc = self.form("/settings/save", [("pull_requests", "true"), ("pull_requests", "false"),
                                                  ("max_workers", "4"), ("digest_time", "07:30"), ("back", "/")])
        self.assertEqual(st, 303)
        self.assertTrue(loc.startswith("/settings?ok="))
        s = self.stored()
        self.assertEqual((s["pull_requests"], s["max_workers"], s["digest_time"]), (False, 4, "07:30"))
        self.assertNotIn("back", s)

    def test_capacity_pill_and_launch_model_follow_settings(self):
        self.form("/settings.json", {"max_workers": "3"})
        self.form("/settings.json", {"worker_model": "claude-fable-5-2"})
        self.assertIn("/3</b>slots", self.server.dashboard_page({}))
        page = self.server.task_page({"launch": ["1"]}, "quiet-task")
        self.assertIn('value="claude-fable-5-2" checked', page)

    def test_load_and_memory_rows_are_off_the_page(self):
        page = self.server.settings_page({})
        for key in FILE_ONLY:
            self.assertNotIn('data-set-row="{}"'.format(key), page)
            self.assertNotIn('name="{}"'.format(key), page)
        for label in ("Pause above load", "Five-minute load average", "Keep memory free", "No new worker below this"):
            self.assertNotIn(label, page)
        workers = page.split('id="set-workers"', 1)[1].split("</section>", 1)[0]
        self.assertEqual(re.findall(r'data-set-row="(\w+)"', workers),
                         ["worker_model", "max_workers", "review_depth"])

    def test_file_only_keys_keep_their_defaults_and_survive_every_save(self):
        self.assertEqual(tuple(cfg.load(self.dir)[0][k] for k in FILE_ONLY), (0, 6))  # missing file: the defaults
        with open(os.path.join(self.dir, "settings.json"), "w") as f:
            json.dump({"version": 1, "load5_max": 12, "mem_min_gb": 10}, f)
        self.form("/settings.json", {"max_workers": "5"})  # one field from the page
        self.form("/settings/save", [("pull_requests", "false"), ("pull_requests", "true"),
                                     ("merge_dev_default", "false"), ("worker_model", "claude-opus-5-6"),
                                     ("max_workers", "6"), ("monitor_minutes", "4"), ("digest_time", "08:03"),
                                     ("attachment_days", "30")])  # the whole form without JavaScript
        s = self.stored()
        self.assertEqual((s["load5_max"], s["mem_min_gb"], s["max_workers"]), (12, 10, 6))
        self.assertEqual(tuple(cfg.load(self.dir)[0][k] for k in FILE_ONLY), (12, 10))
        st, body, _ = self.form("/settings.json", {"load5_max": "4", "mem_min_gb": "8"})  # still accepted by the server
        self.assertEqual(st, 200)
        self.assertEqual((json.loads(body)["settings"]["load5_max"], self.stored()["mem_min_gb"]), (4, 8))

    def test_slots_verdict_still_reads_the_file_only_keys(self):
        pill = lambda: re.search(r'<span class="pill[^"]*"[^>]*><b class="num">\d+/8</b>slots', self.server.dashboard_page({})).group(0)
        self.assertNotIn("is-full", pill())  # defaults: load5 4.20 on 14 cores, 9G free
        cfg.save(self.dir, {"load5_max": "2"})
        self.assertIn("is-full", pill())
        cfg.save(self.dir, {"load5_max": "0", "mem_min_gb": "12"})
        self.assertIn("is-full", pill())
        cfg.save(self.dir, {"mem_min_gb": "6"})
        self.assertNotIn("is-full", pill())

    def test_every_select_draws_the_app_chevron(self):
        page = self.server.settings_page({})
        body = page.split('<main', 1)[1]
        selects = re.findall(r'(.)<select id="s-(\w+)".*?</select>(<svg class="i-down"[^>]*>)?', body)
        self.assertEqual([k for _, k, _ in selects], ["manager_model", "manager_compact_tokens",
                                                       "worker_model", "max_workers", "review_depth",
                                                       "attachment_days", "shot_days", "transcript_days"])
        for before, key, svg in selects:
            self.assertEqual((before, bool(svg)), (">", True), key)
        self.assertEqual(body.count('<span class="sel"><select'), len(selects))
        self.assertIn('aria-hidden="true"', views.ICON["down"])

    def test_settings_share_the_tasks_container(self):
        page = self.server.settings_page({})
        self.assertIn('<main id="main" class="main"><div class="page settings">', page)
        tasks = self.server.tasks_page({})
        self.assertIn('<main id="main" class="main"><div class="page">', tasks)

    def test_retention_follows_settings(self):
        old = os.path.join(self.dir, "attachments", "2026-10-01")
        os.makedirs(old)
        with open(os.path.join(old, "1.png"), "wb") as f:
            f.write(b"x")
        now = datetime.datetime(2026, 10, 23, 12, 0)
        self.assertEqual(self.server.prune_attachments(now=now), 0)  # 30 days by default: kept
        cfg.save(self.dir, {"attachment_days": "14"})
        self.assertEqual(self.server.prune_attachments(now=now), 1)

    def test_main_creates_the_file_for_the_manager(self):
        with mock.patch.object(self.server, "ThreadingHTTPServer") as srv, \
                mock.patch.object(self.server.threading, "Thread"):
            srv.return_value.serve_forever.return_value = None
            self.server.main()
        self.assertEqual(self.stored(), cfg.defaults())


class StaticTest(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(HERE, "..", "app", "static", name)) as f:
            return f.read()

    def test_nav_logo_follows_the_pool_colour(self):
        js, css = self.read("app.js"), self.read("style.css")
        body = js.split("var setPool = function (pool) {", 1)[1].split("\n  };", 1)[0]
        self.assertIn('mark.setAttribute("data-pool", pool)', body)  # the same call that draws the tab icon
        colours = dict(re.findall(r'(\w+): "(#[0-9a-f]{6})"', js.split("var POOL = {", 1)[1].split("}", 1)[0]))
        for pool, colour in colours.items():
            self.assertIn('.brand-mark[data-pool="{}"] {{ --brand: {}; }}'.format(pool, colour), css)
        self.assertEqual(set(colours), {"needs", "running", "idle"})
        self.assertIn("--brand: #e5484d;", css.split(".brand-mark[data-pool", 1)[0])  # red without JavaScript

    def test_every_notification_kind_shows_and_the_old_filter_is_cleared(self):
        js = self.read("app.js")
        show = js.split("var show = function (ev) {", 1)[1].split("\n  };", 1)[0]
        self.assertNotIn("eventsOff", js)  # no kind is filtered any more
        self.assertIn("seen(ev.key", show.split("\n")[1])  # the first check is the ten-minute dedupe
        self.assertIn('localStorage.removeItem("ow-notify-off")', js)  # an older page's filter cannot linger
        self.assertFalse(hasattr(views, "NOTIFY_EVENTS"))

    def test_settings_width_comes_from_page_only(self):
        css = self.read("style.css")
        self.assertIn(".page { max-width: 880px; margin: 0 auto; }", css)
        self.assertEqual(re.findall(r"^\.settings\b[^{]*\{[^}]*\}", css, re.M), [])  # no own width to override .page

    def test_dashboard_tasks_and_settings_are_equally_wide(self):
        css = self.read("style.css")
        width = lambda sel: re.search(r"^" + re.escape(sel) + r" \{ max-width: (\d+)px;", css, re.M).group(1)
        self.assertEqual(width(".dash"), width(".page"))

    def test_select_chevron_css_keeps_the_focus_ring(self):
        css = self.read("style.css")
        rule = re.search(r"^\.sel select \{([^}]*)\}", css, re.M).group(1)
        self.assertIn("appearance: none", rule)
        self.assertIn("-webkit-appearance: none", rule)
        self.assertNotIn("outline", rule)
        self.assertNotIn("box-shadow", rule)
        self.assertIn("select:focus { outline: none; border-color: var(--muted); box-shadow: 0 0 0 3px var(--ring); }", css)
        svg = re.search(r"^\.sel svg \{([^}]*)\}", css, re.M).group(1)
        self.assertIn("pointer-events: none", svg)  # a click on the arrow opens the select
        self.assertIn("stroke: currentColor", svg)  # follows the theme
        self.assertNotIn("overflow", re.search(r"^\.sel \{([^}]*)\}", css, re.M).group(1))  # would clip the ring

    def test_settings_save_one_field_per_change(self):
        js = self.read("app.js")
        self.assertIn('fetch("/settings.json"', js)
        save = js.split("var settingsForm", 1)[1].split('document.addEventListener("change", function (ev) {', 1)[1].split("\n    });", 1)[0]
        self.assertIn("el.form !== settingsForm", save)  # by form owner: the Manager model sits outside the form
        self.assertIn('fetch("/settings.json"', save)
        self.assertNotIn('addEventListener("input"', js.split("var settingsForm", 1)[1].split("// ---", 1)[0])  # never mid-typing


if __name__ == "__main__":
    unittest.main()
