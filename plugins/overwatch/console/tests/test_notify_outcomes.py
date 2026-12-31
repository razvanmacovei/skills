"""A worker's reports (PR-READY, DONE, PARKED, read from its transcript) never notify or chime: only a new need that
reaches the owner does. The sound alert (the page's own Web Audio tone, Settings >
Notifications, on by default) and the corner chip that says notifications cannot reach the owner. A worker's QUESTION
still does not notify.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import data  # noqa: E402
import views  # noqa: E402
from test_v6_notify import JOURNAL, PROJECTS, TODAY, Fixture  # noqa: E402

URL = "https://github.com/example/shop-ui/pull/1500"


def ago(minutes):
    return (datetime.datetime.now() - datetime.timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S")


class OutcomeTest(Fixture):
    def setUp(self):
        super().setUp()
        self.msgs = []
        plain = self.server.bridge

        def fake(path, body=None, timeout=60):
            if path.startswith("/facts"):
                return {"facts": {"alpha": {"msgs_in": [], "journal_writes": [], "msgs_out": list(self.msgs)}}}
            return plain(path, body, timeout)
        self.server.bridge = fake
        self.worker("busy")

    def say(self, text, minutes=1):
        self.msgs.append({"ts": ago(minutes), "to": "overwatch", "text": text})

    def test_worker_reports_are_silent(self):
        a = self.snap()
        self.say("PR-READY alpha " + URL)
        self.write("journals/alpha.md", JOURNAL.format(ready="- 10:30 PR-READY alpha shop-ui PR #1500"))
        self.say("PARKED alpha: needs the owner's call on the API shape")
        self.say("DONE alpha: decisions block live, 631 tests green")
        b = self.snap()
        self.assertEqual(data.transitions(a, b), [])
        self.write("projects.md", PROJECTS.replace("- alpha | first | s | #repo shop-ui\n", "").replace(
            "## Done (move rows here, newest first)\n",
            "## Done (move rows here, newest first)\n\n- {} 10:00 alpha | first | s | #repo shop-ui".format(TODAY)))
        self.assertEqual(data.transitions(b, self.snap()), [])  # nor the row's move to Done

    def test_a_pr_ready_report_with_a_new_pr_notifies_only_its_approval(self):
        self.write("journals/alpha.md", "# alpha journal\n")
        a = self.snap()
        self.say("PR-READY alpha " + URL)
        self.write("journals/alpha.md", JOURNAL.format(ready=""))
        # the new open PR is an approval for the owner (a need of its own); the report itself says nothing
        self.assertEqual([x["key"] for x in data.transitions(a, self.snap())], ["need:shop-ui PR #1500"])

    def test_a_queue_line_notifies_and_a_done_line_does_not(self):
        a = self.snap()
        self.say("DONE alpha: shipped")
        self.ledger(queue="- 10:00 | alpha | 880 or 960? | options: 880; 960")
        ev = data.transitions(a, self.snap())
        self.assertEqual([(x["title"], x["body"]) for x in ev], [("Need you: alpha", "Question: 880 or 960?")])
        self.assertTrue(ev[0]["key"].startswith("need:queue 10:00"))

    def test_a_worker_question_still_does_not_notify(self):
        a = self.snap()
        self.say("QUESTION alpha: 880 or 960? (recommendation: 880)")
        b = self.snap()
        self.assertEqual(b["needs"], a["needs"])  # only the PR approval, before and after
        self.assertEqual(data.transitions(a, b), [])

    def test_the_hidden_check_names_the_app_js_version(self):
        self.assertEqual(self.server.notify_state({"since": ["unknown"]})["app"], views.asset_v("app.js"))


class SoundAndChipTest(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(HERE, "..", "app", "static", name)) as f:
            return f.read()

    def test_the_tone_is_made_by_the_page_and_on_by_default(self):
        js = self.read("app.js")
        self.assertIn('var soundOn = function () { return localStorage.getItem("ow-sound") !== "off"; };', js)
        self.assertIn("window.AudioContext || window.webkitAudioContext", js)
        self.assertIn("createOscillator()", js)
        for asset in ("new Audio(", ".mp3", ".wav", ".ogg"):
            self.assertNotIn(asset, js)  # no file fetched for the tone
        # a click or key unlocks audio (browsers refuse to start it before one)
        self.assertIn('document.addEventListener("pointerdown", unlock, true);', js)

    def test_one_tone_per_poll_and_only_for_events_this_tab_claimed(self):
        js = self.read("app.js")
        body = js.split("var announce = function (events) {", 1)[1].split("\n  };", 1)[0]
        self.assertIn("filter(show)", body)
        self.assertIn("if (fresh.length && soundOn()) chime();", body)
        show = js.split("var show = function (ev) {", 1)[1].split("\n  };", 1)[0]
        self.assertIn("if (!notifyOn()) return true;", show)  # sound alone: no Notification without permission
        self.assertEqual(len(re.findall(r"\bannounce\((?:j\.)?events\)", js)), 2)  # the page refresh and the hidden check

    def test_settings_rows_are_short_and_there_is_no_test_button(self):
        """Much less text, no test buttons; the switches stay on the Settings page."""
        html = views.settings_view({"settings": {}, "manager": None})
        notify = html.split('id="set-notifications"', 1)[1].split("</section>", 1)[0]
        self.assertIn("data-bell", notify)
        self.assertRegex(notify, r'<input type="checkbox" class="switch" role="switch" id="s-sound" value="true" checked[^>]*data-sound>')
        self.assertIn('<p class="set-help" id="s-sound-h">A short tone when something needs you.</p>', notify)
        for gone in ("data-sound-test", "data-notify-test", "notify_test", "site settings", "data-site-host"):
            self.assertNotIn(gone, notify)
        js = self.read("app.js")
        for gone in ("data-sound-test", "data-notify-test", "data-site-host"):
            self.assertNotIn(gone, js)

    def test_no_sound_or_notification_icon_in_the_header_corner(self):
        page = views.page("x", "", "/", {"manager": {"status": "busy"}})
        corner = page.split('<div class="corner">')[1].split("</div>\n")[0]
        for gone in ("data-sound-chip", "data-notify-chip", "sound-chip", "notify-chip"):
            self.assertNotIn(gone, corner)
        js, css = self.read("app.js"), self.read("style.css")
        self.assertNotIn("drawSoundChip", js)
        self.assertNotIn("[data-notify-chip]", js)
        self.assertNotIn(".sound-chip", css)
        self.assertNotIn(".notify-chip", css)

    def test_sound_tried_at_load(self):
        js = self.read("app.js")
        self.assertIn("if (soundOn()) audioCtx();", js)  # tried at load: Sound: Allow or a same-site click allows it
        self.assertIn('if (audio.state === "suspended") audio.resume()', js)
        # the first click or key anywhere resumes it
        self.assertIn('document.addEventListener("pointerdown", unlock, true);', js)
        self.assertIn('document.addEventListener("keydown", unlock, true);', js)

    def test_a_hidden_tab_on_an_older_app_js_reloads_itself(self):
        js = self.read("app.js")
        stale = js.split("var staleApp = function (v) {", 1)[1].split("\n  };", 1)[0]
        self.assertIn('document.visibilityState !== "hidden"', stale)  # never under the reader's eyes
        self.assertIn('document.querySelector("dialog[open]")', stale)  # nor over an open dialog or typed text
        self.assertIn("if (!typed) location.reload();", stale)
        self.assertIn("staleApp(j.app);", js)  # the hidden check
        self.assertIn('staleApp(body.getAttribute("data-app"));', js)  # the visible refresh
        doc = views.refresh_doc("/", {"snap_id": "s"}, [("k", "h", "x")], {})
        self.assertIn('data-app="{}"'.format(views.asset_v("app.js")), doc)


if __name__ == "__main__":
    unittest.main()
