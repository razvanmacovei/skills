"""The bridge watchdog: cheap read-only checks (credentials lock orphan, stale worker journal, manager crons not
armed) behind GET /watchdog, plus the crons the facts scan reads out of the manager's transcript.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import importlib
import json
import re
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bridge"))
sys.path.insert(0, os.path.join(HERE, "..", "app"))

NOW = 1_800_000_000.0
MGR = {"name": "overwatch", "sessionId": "e4c31a8c-b65b-4e97-befd-e4372d7fc7e9", "kind": "interactive",
       "status": "idle", "startedAt": (NOW - 3600) * 1000}
LEDGER = """# Overwatch ledger

## Manager

- session: overwatch, id e4c31a8c (ListAgents ref 228ffe), interactive

## Roster

| project | goal | status | journal |
| --- | --- | --- | --- |
| task one | x | active (worker-a 11111111) | journals/task-one.md, journals/task-extra.md |

## Live sessions
"""


def worker(name, age_min):
    return {"name": name, "sessionId": name + "-0000", "kind": "background", "status": "busy",
            "startedAt": (NOW - age_min * 60) * 1000}


class WatchdogBase(unittest.TestCase):
    def setUp(self):
        import ow_bridge
        self.b = importlib.reload(ow_bridge)
        self.dir = tempfile.mkdtemp()
        self.journals = os.path.join(self.dir, "journals")
        os.makedirs(self.journals)
        self.b.STATE = self.dir
        self.b.JOURNALS_DIR = self.journals
        self.b.LOCK_PATH = os.path.join(self.dir, "credentials.lock")
        self.write("ledger.md", LEDGER)
        self.crons = [{"id": "e4f7a205", "cron": "7-59/18 * * * *", "at": NOW - 600}]
        self.b.session_facts = lambda key, rows=None: {"crons": {"armed": list(self.crons), "last_event": NOW - 600}}
        self.rows = [MGR]
        self.b.agents = lambda include_all=False: self.rows
        self.status = None  # overwatch-manager status --json; None = unavailable, the checks use the ledger alone
        self.b.manager_status = lambda: self.status

    def tearDown(self):
        shutil.rmtree(self.dir)

    def write(self, rel, text="x", age=0):
        path = os.path.join(self.dir, rel)
        with open(path, "w") as f:
            f.write(text)
        os.utime(path, (NOW - age, NOW - age))
        return path


class LockCheck(WatchdogBase):
    def test_missing_lock_is_clear(self):
        self.assertTrue(self.b.check_lock(NOW)["ok"])

    def test_fresh_lock_is_clear_a_held_lock_is_not_an_orphan(self):
        self.write("credentials.lock", "", age=30)
        self.assertTrue(self.b.check_lock(NOW)["ok"])

    def test_old_lock_fires_amber_then_red_and_clears_when_gone(self):
        path = self.write("credentials.lock", "", age=66)
        c = self.b.check_lock(NOW)
        self.assertEqual((c["ok"], c["level"]), (False, "warn"))
        self.assertIn("66 s", c["finding"])
        os.utime(path, (NOW - 400, NOW - 400))
        self.assertEqual(self.b.check_lock(NOW)["level"], "alert")
        os.remove(path)
        self.assertTrue(self.b.check_lock(NOW)["ok"])

    def test_the_lock_contents_are_never_read(self):
        path = self.write("credentials.lock", "SECRET-TOKEN", age=100)
        self.assertNotIn("SECRET", json.dumps(self.b.check_lock(NOW)))
        self.assertEqual(open(path).read(), "SECRET-TOKEN")  # and it is still there


class JournalCheck(WatchdogBase):
    def test_fresh_journal_is_clear(self):
        self.write("journals/worker-a.md", age=60)
        self.assertTrue(self.b.check_journals([worker("worker-a", 300)], NOW)["ok"])

    def test_journal_older_than_90_min_fires_and_a_write_clears_it(self):
        path = self.write("journals/worker-a.md", age=91 * 60)
        c = self.b.check_journals([worker("worker-a", 300)], NOW)
        self.assertFalse(c["ok"])
        self.assertIn("worker-a (91 min)", c["finding"])
        os.utime(path, (NOW - 5, NOW - 5))
        self.assertTrue(self.b.check_journals([worker("worker-a", 300)], NOW)["ok"])

    def test_roster_journals_of_the_task_count(self):
        self.write("journals/task-extra.md", age=10)
        self.assertTrue(self.b.check_journals([worker("worker-a", 300)], NOW)["ok"])

    def test_the_journal_named_in_the_launch_prompt_counts(self):
        # the manager names the project's journal in the worker's prompt (journals/<project-slug>.md) and the Roster
        # may be empty: ow-api-guestorders-db-ba was reported "no journal" while its project journal was 35 min old
        os.makedirs(os.path.join(self.dir, "prompts"))
        self.write("prompts/ow-db-backup.md", "Project: db backup\nJournal: {}/journals/db-backup-policy-app-348.md  "
                   "(none yet, this is the first session on this project)\n".format(self.dir))
        self.write("journals/db-backup-policy-app-348.md", age=35 * 60)
        self.assertTrue(self.b.check_journals([worker("ow-db-backup", 120)], NOW)["ok"])
        self.write("journals/db-backup-policy-app-348.md", age=95 * 60)
        c = self.b.check_journals([worker("ow-db-backup", 120)], NOW)
        self.assertIn("ow-db-backup (95 min)", c["finding"])  # stale, but never "no journal"
        self.assertNotIn(", no journal)", c["finding"])

    def test_no_journal_yet_waits_for_90_min_from_the_start(self):
        self.assertTrue(self.b.check_journals([worker("worker-a", 30)], NOW)["ok"])
        c = self.b.check_journals([worker("worker-a", 120)], NOW)
        self.assertFalse(c["ok"])
        self.assertIn("no journal", c["finding"])

    def test_only_live_background_workers_count(self):
        gone = dict(worker("old", 500), status=None)
        self.assertTrue(self.b.check_journals([gone, MGR], NOW)["ok"])


class CronCheck(WatchdogBase):
    def test_armed_cron_is_clear(self):
        self.assertTrue(self.b.check_crons(self.rows, NOW)["ok"])

    def test_no_cron_fires_red_and_arming_one_clears_it(self):
        self.crons = []
        c = self.b.check_crons(self.rows, NOW)
        self.assertEqual((c["ok"], c["level"]), (False, "alert"))
        self.crons = [{"id": "aaaaaaaa", "cron": "x", "at": NOW - 5}]
        self.assertTrue(self.b.check_crons(self.rows, NOW)["ok"])

    def test_crons_from_before_the_manager_started_died_with_it(self):
        self.crons = [{"id": "aaaaaaaa", "cron": "x", "at": NOW - 7200}]
        self.assertFalse(self.b.check_crons(self.rows, NOW)["ok"])

    def test_expired_cron_is_not_armed(self):
        self.rows = [dict(MGR, startedAt=(NOW - 9 * 86400) * 1000)]
        self.crons = [{"id": "aaaaaaaa", "cron": "x", "at": NOW - 8 * 86400}]
        self.assertFalse(self.b.check_crons(self.rows, NOW)["ok"])

    def test_manager_not_live_fires_red(self):
        self.rows = [dict(MGR, status=None)]
        c = self.b.check_crons(self.rows, NOW)
        self.assertEqual((c["ok"], c["level"]), (False, "alert"))
        self.assertIn("not live", c["finding"])

    def test_unreadable_transcript_is_a_finding_not_a_crash(self):
        def boom(key, rows=None):
            raise self.b.BridgeError(404, "no transcript")
        self.b.session_facts = boom
        c = self.b.check_crons(self.rows, NOW)
        self.assertFalse(c["ok"])
        self.assertIn("unreadable", c["finding"])

    def test_ledger_without_manager_is_a_finding(self):
        self.write("ledger.md", "# Overwatch ledger\n")
        self.assertFalse(self.b.check_crons(self.rows, NOW)["ok"])


class Combined(WatchdogBase):
    def test_all_clear_and_each_check_carries_its_run_time(self):
        self.write("journals/worker-a.md", age=5)
        self.rows = [MGR, worker("worker-a", 30)]
        w = self.b.watchdog(NOW)
        self.assertEqual((w["ok"], w["level"], w["findings"]), (True, "ok", []))
        self.assertEqual(sorted(w["checks"]), ["crons", "journals", "lock", "strays", "transcripts"])
        for c in w["checks"].values():
            self.assertEqual(c["ran_at"], NOW)
            self.assertRegex(c["ran"], r"^\d\d:\d\d:\d\d$")

    def test_findings_are_listed_and_the_worst_level_wins(self):
        self.write("credentials.lock", "", age=100)
        self.crons = []
        w = self.b.watchdog(NOW)
        self.assertFalse(w["ok"])
        self.assertEqual(w["level"], "alert")
        self.assertEqual(len(w["findings"]), 2)

    def test_a_snapshot_failure_is_reported_not_raised(self):
        def down(include_all=False):
            raise self.b.BridgeError(503, "session list not read yet")
        self.b.agents = down
        w = self.b.watchdog(NOW)
        self.assertFalse(w["checks"]["crons"]["ok"])
        self.assertTrue(w["checks"]["lock"]["ok"])

    def test_the_route_exists_and_the_result_is_cached_for_a_moment(self):
        self.assertIs(self.b.watchdog.__name__, "watchdog")
        a = self.b.watchdog()
        self.assertIs(self.b.watchdog(), a)


def cron_lines(*events):
    """Transcript lines: ("create", tool_id, cron, ts[, recurring]), ("result", tool_id, text, ts), ("delete", id, ts)."""
    out = []
    for ev in events:
        if ev[0] == "create":
            inp = {"cron": ev[2], "prompt": "p"}
            if len(ev) > 4:
                inp["recurring"] = ev[4]
            rec = {"type": "assistant", "timestamp": ev[3], "message": {"id": "m" + ev[1], "content": [
                {"type": "tool_use", "id": ev[1], "name": "CronCreate", "input": inp}]}}
        elif ev[0] == "result":
            rec = {"type": "user", "timestamp": ev[3], "message": {"content": [
                {"type": "tool_result", "tool_use_id": ev[1], "content": ev[2]}]}}
        else:
            rec = {"type": "assistant", "timestamp": ev[2], "message": {"id": "d" + ev[1], "content": [
                {"type": "tool_use", "id": "t" + ev[1], "name": "CronDelete", "input": {"id": ev[1]}}]}}
        out.append(json.dumps(rec, separators=(",", ":")))  # compact, as the harness writes it
    return "\n".join(out) + "\n"


class FactsCrons(WatchdogBase):
    def scan(self, text):
        path = self.write("t.jsonl", text)
        st = self.b.new_facts()
        self.b._facts_scan(path, st)
        return st

    def armed(self, st):
        return sorted(st["crons"])

    def test_create_with_a_result_is_armed_and_delete_removes_it(self):
        t = "2026-10-23T12:00:00Z"
        res = "Scheduled recurring job e4b816af (3-58/5 * * * *). Next run: x"
        st = self.scan(cron_lines(("create", "t1", "3-58/5 * * * *", t), ("result", "t1", res, t)))
        self.assertEqual(self.armed(st), ["e4b816af"])
        self.assertEqual(st["crons"]["e4b816af"]["cron"], "3-58/5 * * * *")
        st = self.scan(cron_lines(("create", "t1", "c", t), ("result", "t1", res, t), ("delete", "e4b816af", t)))
        self.assertEqual(self.armed(st), [])

    def test_create_without_a_result_or_a_failed_one_is_not_armed(self):
        t = "2026-10-23T12:00:00Z"
        self.assertEqual(self.armed(self.scan(cron_lines(("create", "t1", "c", t)))), [])
        self.assertEqual(self.armed(self.scan(cron_lines(("create", "t1", "c", t), ("result", "t1", "Error: bad cron", t)))), [])

    def test_a_one_shot_is_not_armed(self):
        t = "2026-10-23T12:00:00Z"
        res = "Scheduled one-shot job 99999999 (x)"
        st = self.scan(cron_lines(("create", "t1", "c", t, False), ("result", "t1", res, t)))
        self.assertEqual(self.armed(st), [])

    def test_result_as_a_list_of_text_blocks(self):
        t = "2026-10-23T12:00:00Z"
        text = cron_lines(("create", "t1", "c", t))
        rec = {"type": "user", "timestamp": t, "message": {"content": [{"type": "tool_result", "tool_use_id": "t1",
               "content": [{"type": "text", "text": "Scheduled recurring job abcdef12 (x)"}]}]}}
        st = self.scan(text + json.dumps(rec, separators=(",", ":")) + "\n")
        self.assertEqual(self.armed(st), ["abcdef12"])

    def test_session_facts_exposes_crons_with_epoch_time(self):
        self.b = importlib.reload(self.b)
        t = "2026-10-23T12:00:00Z"
        path = self.write("t.jsonl", cron_lines(("create", "t1", "7-59/18 * * * *", t),
                                                ("result", "t1", "Scheduled recurring job e4f7a205 (x)", t)))
        self.b.transcript_for = lambda key, rows=None: path
        f = self.b.session_facts("e4c31a8c")
        self.assertEqual([c["id"] for c in f["crons"]["armed"]], ["e4f7a205"])
        self.assertAlmostEqual(f["crons"]["armed"][0]["at"], self.b.epoch(t))
        self.assertGreater(f["crons"]["last_event"], 0)


class HeaderPill(unittest.TestCase):
    def setUp(self):
        import views
        self.v = views

    def test_hidden_when_clear_unknown_or_without_findings(self):
        self.assertEqual(self.v.watchdog_pill(None), "")
        self.assertEqual(self.v.watchdog_pill({"ok": True, "level": "ok", "findings": []}), "")
        self.assertEqual(self.v.watchdog_pill({"ok": False, "level": "warn", "findings": []}), "")

    def test_amber_and_red_with_every_finding_in_the_popover(self):
        # an older bridge without per-check details: the popover lists the findings alone
        w = {"ok": False, "level": "warn", "findings": ["lock is 70 s old", "w1 (95 min)"]}
        pill = self.v.watchdog_pill(w)
        self.assertIn('<summary class="wd-pill wd-warn" aria-label="Watchdog: 2 findings"', pill)
        self.assertIn("2 findings</summary>", pill)
        self.assertIn('<li class="wd-item wd-warn"><p class="wd-finding">lock is 70 s old</p></li>', pill)
        self.assertIn('<p class="wd-finding">w1 (95 min)</p>', pill)
        red = self.v.watchdog_pill(dict(w, level="alert", findings=["no cron"]))
        self.assertIn("wd-pill wd-alert", red)
        self.assertIn("1 finding</summary>", red)

    def test_a_click_shows_each_finding_with_its_check_its_time_and_what_to_do(self):
        # the pill said 1 finding and a click showed nothing
        ok = lambda: {"ok": True, "level": "ok", "finding": "", "ran": "17:14:02"}
        w = {"ok": False, "level": "alert", "findings": ["manager overwatch has no cron armed", "no journal write"],
             "checks": {"lock": ok(), "transcripts": ok(), "strays": ok(),
                        "journals": {"ok": False, "level": "warn", "finding": "no journal write for 90 min: w1 (95 min)",
                                     "ran": "17:14:02"},
                        "crons": {"ok": False, "level": "alert", "finding": "manager overwatch has no cron armed",
                                  "ran": "17:14:03"}}}
        pill = self.v.watchdog_pill(w)
        self.assertIn('<details class="menu wd-menu" data-wd-menu>', pill)
        self.assertIn('role="dialog" aria-label="Watchdog findings"', pill)
        items = re.findall(r'<li class="wd-item wd-(\w+)">.*?<b>([^<]+)</b><span class="wd-ran">ran <time class="num">'
                           r'([\d:]+)</time></span></p><p class="wd-finding">([^<]+)</p><p class="wd-todo">([^<]+)</p></li>', pill)
        self.assertEqual([(i[0], i[1], i[2]) for i in items],
                         [("warn", "Worker journals", "17:14:02"), ("alert", "Manager crons", "17:14:03")])
        self.assertEqual(items[0][3], "no journal write for 90 min: w1 (95 min)")
        self.assertIn("journal write at least hourly", items[0][4])
        self.assertIn("Settings &gt; Manager", items[1][4])
        self.assertIn('<p class="wd-clear">Clear: credentials lock, manager forks, transcript format.</p>', pill)

    def test_a_refresh_never_closes_the_open_popover(self):
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            js = f.read()
        self.assertIn('slot.innerHTML !== freshSlot.innerHTML && !slot.querySelector("details[open]")', js)

    def test_findings_are_escaped(self):
        self.assertNotIn("<b>", self.v.watchdog_pill({"ok": False, "level": "warn", "findings": ["<b>x</b>"]}))

    def test_page_header_carries_the_pill_inside_a_swappable_slot(self):
        html = self.v.page("T", "", "/", {"watchdog": {"ok": False, "level": "alert", "findings": ["x"]}})
        self.assertIn('<span class="wd-slot" data-wd-slot><details class="menu wd-menu" data-wd-menu><summary '
                      'class="wd-pill wd-alert"', html)
        self.assertIn('<span class="wd-slot" data-wd-slot></span>', self.v.page("T", "", "/", {}))


class MonitorChoices(unittest.TestCase):
    def test_default_is_15_any_minute_to_100_and_5_is_refused(self):
        import settings
        self.assertEqual(settings.defaults()["monitor_minutes"], 15)
        for n in (1, 2, 4, 6, 18, 45, 100):
            self.assertEqual(settings.coerce("monitor_minutes", n), n)
        for bad in (5, 0, 101):  # 5 is exactly the prompt-cache TTL: every pass would re-read uncached
            with self.assertRaises(ValueError):
                settings.coerce("monitor_minutes", bad)

    def test_the_settings_row_is_a_free_number_field(self):
        import views
        html = views.settings_view({"settings": {"monitor_minutes": 37}, "models": []})
        self.assertIn('<input type="number" class="set-num" id="s-monitor_minutes" name="monitor_minutes" min="1" max="100" '
                      'step="1" value="37" required', html)
        self.assertNotIn('<select id="s-monitor_minutes"', html)


if __name__ == "__main__":
    unittest.main()
