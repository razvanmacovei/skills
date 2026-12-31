"""UX top 5: (a) a Done or Parked task leads with a Result card and a compact Timeline with
a per-browser Show all; (b) Tasks rows carry a one-line outcome, task slugs are unique (old links redirect) and an
optional grouping by project prefix; (c) the console shows a cross-session message as one chip with the peer
paragraph behind a click, and the manager's markdown tables as tables; (d) the live refresh answers 304 or only the
changed regions, and a finished session's console stops polling; (e) screenshots under journals/shots-*/ are kept
shot_days days. Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import importlib
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "app")
sys.path.insert(0, APP)
import data  # noqa: E402
import views  # noqa: E402

NOW = datetime.datetime(2026, 10, 24, 15, 30)
TASK = "overwatch ui black hole position"
W = "ow-ui-black-hole-pos"

JOURNAL = """# overwatch ui black hole position journal
updated: 2026-10-24 15:06 by ow-ui-black-hole-pos
## Plan
- [x] 14:10 read sources
- [x] 14:40 black hole at the same point on every page
- [ ] polish the pull animation
## State
- container rebuilt 15:03, healthy
## Done
- 15:05 items a to n live, 446/446 tests
- 14:40 hole placed from the viewport
## Known limits
- the lens needs Chromium
## Open questions for the owner
- none
"""

ROW_GOAL = "14 items a to n live: black hole 50 px above the form on every page"


def story(section, done_date="", journal=JOURNAL):
    plan = data.plan_zones(data.journal_progress(journal), section)
    facts = {W: {"first": "2026-10-24 14:05:00",
                 "journal_writes": [{"ts": "2026-10-24 14:12:00", "file": W + ".md"},
                                    {"ts": "2026-10-24 14:41:00", "file": W + ".md"}],
                 "msgs_in": [{"ts": "2026-10-24 14:20:00", "who": "overwatch", "text": "item b: the dock"},
                             {"ts": "2026-10-24 14:50:00", "who": "overwatch", "text": "item c: the glass"}],
                 "msgs_out": [{"ts": "2026-10-24 14:06:00", "text": "STARTED overwatch ui black hole position"},
                              {"ts": "2026-10-24 15:05:30", "text": "DONE overwatch ui black hole position: live"}]}}
    evs = data.task_timeline(TASK, [TASK, W], [], facts, "- 2026-10-24 14:30 overwatch ui black hole position: manager "
                             "checked the hole", done_date=done_date, journals={W + ".md"}, now=NOW, plan=plan["past"],
                             plan_at=data.parse_local("2026-10-24 15:06:00"), plan_by=W)
    return plan, evs


def panel(section, done_date="", workers=(), journal=JOURNAL):
    plan, evs = story(section, done_date, journal)
    ctx = {"timeline": evs, "plan": plan, "section": section, "journal": {"name": W + ".md"}, "stream": {},
           "selected": {"name": W}, "info": {"workers": list(workers), "state": "done" if section == "done" else "running"}}
    return views.timeline_panel(ctx, now=NOW)


def read(name):
    with open(os.path.join(APP, "static", name), encoding="utf-8") as f:
        return f.read()


def rows(html):
    return re.findall(r'<li class="ev (k-[a-z-]+)[^"]*"( data-minor)?', html)


class CompactTimelineTest(unittest.TestCase):
    def test_a_done_task_keeps_only_the_milestones_until_show_all(self):
        html = panel("done", "2026-10-24 15:06")
        self.assertIn('class="glass card timeline-card is-compact"', html)
        shown = [k for k, minor in rows(html) if not minor]
        hidden = [k for k, minor in rows(html) if minor]
        self.assertEqual(shown, ["k-start", "k-report", "k-step", "k-step", "k-done"])  # report = its STARTED
        # messages from the manager, journal writes, the manager's note and the step nobody ticked wait behind Show all
        self.assertIn("k-msg-in", hidden)
        self.assertIn("k-journal", hidden)
        self.assertIn("k-step", hidden)  # the unticked one
        self.assertRegex(html, r'<button type="button" class="btn-link tl-all" data-tl-all aria-pressed="false"[^>]*>'
                               r'<span class="tl-few">Show all <span class="num">\d+</span></span>')

    def test_a_parked_task_is_compact_too_and_its_steps_to_come_wait(self):
        html = panel("parked")
        self.assertIn("is-compact", html)
        self.assertRegex(html, r'<li class="ev k-step-now"[^>]*>')  # where it stopped stays in sight, not data-minor
        self.assertNotRegex(html, r'k-step-now"[^>]*data-minor')
        self.assertIn("parked here", html)

    def test_a_parked_tasks_steps_to_come_show_without_show_all(self):
        # What is left is the point of looking, the compact view shows it too
        html = panel("parked", journal=JOURNAL.replace("- [ ] polish", "- [ ] tidy\n- [ ] polish"))
        self.assertIn('<ol class="timeline is-ahead" aria-label="Steps to come">', html)
        self.assertIn("polish the pull animation", html.split('aria-label="Steps to come"')[1])

    def test_a_running_task_keeps_every_row(self):
        html = panel("active", workers=({"name": W, "status": "working"},))
        self.assertNotIn("is-compact", html)
        self.assertNotIn("data-minor", html)
        self.assertNotIn("data-tl-all", html)

    def test_the_choice_is_per_browser_and_set_before_the_first_paint(self):
        theme, js, css = (read(n) for n in ("theme.js", "app.js", "style.css"))
        self.assertIn('localStorage.getItem("ow-tl-all") === "1"', theme)
        self.assertIn('root.setAttribute("data-tl-all", "")', theme)
        self.assertIn('var TL_KEY = "ow-tl-all";', js)
        self.assertIn("tlPressed();  // a swapped timeline's Show all button says what is on", js)
        self.assertIn(".timeline-card.is-compact [data-minor] { display: none; }", css)
        self.assertIn("html[data-tl-all] .timeline-card.is-compact [data-minor] { display: grid; }", css)


def task_ctx(section, journal=True, prs=(), goal=ROW_GOAL, done=(), flags=()):
    p = {"project": TASK, "goal": goal, "source": "", "date": "2026-10-24 15:06" if section == "done" else "", "tags": [],
         "flags": list(flags), "done": list(done), "notes": []}
    return {"section": section, "p": p, "task": TASK, "info": {"prs": list(prs), "workers": []},
            "progress": data.journal_progress(JOURNAL) if journal else None,
            "journal": {"name": W + ".md"} if journal else None}


class ResultCardTest(unittest.TestCase):
    def test_a_done_task_leads_with_its_outcome_prs_done_and_limits(self):
        pr = {"repo": "shop-ui", "n": 1440, "url": "https://github.com/x/y/pull/1440", "state": "merged", "title": "t"}
        html = views.result_card(task_ctx("done", prs=[pr], flags=["exhausted"]))
        self.assertIn('<h2 id="res-h">Result', html)
        self.assertIn("Done 2026-10-24 15:06", html)
        self.assertIn(ROW_GOAL, html.split('class="res-outcome"')[1])  # the Done row's note is the outcome
        self.assertIn("shop-ui#1440", html)
        self.assertIn("15:05 items a to n live, 446/446 tests", html)
        limits = html.split("Known limits")[1]
        self.assertIn("the lens needs Chromium", limits)
        self.assertIn("exhausted", limits)
        self.assertNotIn(">none<", html)  # "none" open questions are no limit
        self.assertIn("container rebuilt 15:03, healthy", html)

    def test_a_done_note_wins_over_the_goal(self):
        html = views.result_card(task_ctx("done", done=["merged as PR #9"]))
        self.assertIn("merged as PR #9", html.split('class="res-outcome"')[1].split("</p>")[0])

    def test_a_done_task_without_a_journal_gets_the_row_note(self):
        html = views.result_card(task_ctx("done", journal=False))
        self.assertIn(ROW_GOAL, html)
        self.assertNotIn("data-journal-open", html)

    def test_a_parked_task_has_no_result_card(self):
        self.assertEqual(views.result_card(task_ctx("parked")), "")  # Result is for Done only

    def test_a_running_task_has_no_result_card(self):
        self.assertEqual(views.result_card(task_ctx("active")), "")


EXAMPLE = "(example row removed on the owner's instruction, never staffed) "
PROJECTS = """# Projects

## Active
- overwatch ui ux top 5 | five items | inbox | #repo overwatch-ui

## Parked by the owner

## Done (move rows here, newest first)
- 2026-10-24 15:06 overwatch ui black hole position | {goal} | done 2026-10-24 15:06 | #repo overwatch-ui
- 2026-10-24 14:22 overwatch ui prompt notes | answered notes expire after 3 min | done 2026-10-24 14:22 | #repo overwatch-ui
- 2026-10-21 {ex}web-ui modal scroll | finish the modal scroll fix | APP-986 | #repo shop-ui
- 2026-10-21 {ex}gateway e4c0dbdc degraded | find the root cause | dev gateway | #repo shop-jobs
- 2026-10-21 {ex}backlog triage | triage two cards | APP-273 | #repo shop-jobs
""".format(goal=ROW_GOAL, ex=EXAMPLE)
LEDGER = ("# Ledger\n\n## Manager\nsession: overwatch, id e420e1b0\n\n## Roster\n\n| project | status | journal |\n"
          "| --- | --- | --- |\n| overwatch ui black hole position | done 15:06 | journals/" + W + ".md |\n\n## Notify log\n")


class ServerCase(unittest.TestCase):
    """A state folder in a temp dir and a fake bridge: no session runs, every transcript read is counted."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        for sub in ("prompts", "journals"):
            os.makedirs(os.path.join(self.dir, sub))
        for name, text in (("projects.md", PROJECTS), ("ledger.md", LEDGER), ("journals/" + W + ".md", JOURNAL)):
            with open(os.path.join(self.dir, name), "w") as f:
                f.write(text)
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        self.calls = []

        def fake(path, body=None, timeout=60):
            self.calls.append(path)
            if path.startswith("/agents"):
                return {"sessions": []}
            if path.startswith("/stream"):
                return {"events": [{"ts": "2026-10-24 15:05:00", "kind": "said", "text": "done"}], "last_activity": ""}
            if path.startswith("/facts"):
                return {"facts": {}}
            return {"text": ""} if path == "/capacity" else {"repos": []} if path == "/repos" else {"prs": {}} if \
                path.startswith("/prs") else {}
        self.server.bridge = fake

    def tearDown(self):
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def redirect(self, fn, *a, **kw):
        with self.assertRaises(self.server.Redirect) as r:
            fn(*a, **kw)
        return r.exception.location


class SlugTest(ServerCase):
    def test_names_that_share_sixty_characters_get_their_whole_slug(self):
        names = [EXAMPLE + x for x in ("web-ui modal scroll", "gateway e4c0dbdc degraded", "backlog triage")]
        slugs = data.task_slugs(["overwatch ui"] + names)
        self.assertEqual(slugs["overwatch ui"], "overwatch-ui")  # a slug nobody shares is unchanged
        self.assertEqual(len(set(slugs.values())), 4)
        self.assertTrue(slugs[names[0]].endswith("web-ui-modal-scroll"))
        self.assertTrue(slugs[names[2]].endswith("backlog-triage"))
        old = data.slug(names[0])
        self.assertNotIn(old, slugs.values())  # the shared old slug belongs to nobody now

    def test_equal_whole_names_get_a_counter_in_row_order(self):
        slugs = data.task_slugs(["a b", "a-b", "A B"])
        self.assertEqual([slugs["a b"], slugs["a-b"], slugs["A B"]], ["a-b", "a-b-2", "a-b-3"])

    def test_each_example_row_opens_its_own_page_and_the_old_link_redirects(self):
        ctx = self.server.gather()
        names = [t for t in ctx["tasks"] if t.startswith("(example")]
        self.assertEqual(len(names), 3)
        for n in names:
            html = self.server.task_page({}, ctx["slugs"][n])
            self.assertIn("<h1 title=", html)
            self.assertIn(">{}</h1>".format(views.e(n)), html)
        old = data.slug(names[0])
        loc = self.redirect(self.server.task_page, {"w": ["x"]}, old)
        self.assertEqual(loc, "/task/" + ctx["slugs"][names[0]] + "?w=x")  # the first one, as the old lookup picked

    def test_every_task_link_on_the_tasks_list_is_unique(self):
        html = self.server.tasks_page({"f": ["done"]})
        hrefs = re.findall(r'<a class="tl-main" href="(/task/[^"]+)"', html)
        self.assertEqual(len(hrefs), 5)
        self.assertEqual(len(set(hrefs)), 5)


class TasksOutcomeTest(ServerCase):
    def test_done_rows_show_no_outcome_text_and_no_dash_for_a_missing_time(self):
        # a done row reads like the Dashboard's running rows: title, chips, state; the outcome lives on the task page
        html = self.server.tasks_page({"f": ["done"]})
        self.assertNotIn('<span class="tl-sub">answered notes expire after 3 min</span>', html)
        self.assertNotIn('<span class="tl-sub">find the root cause</span>', html)
        self.assertNotIn(ROW_GOAL, html)  # the goal lives on the task page, not on the row
        self.assertNotIn(">-<", html)  # the date-only example rows: an empty time cell, not a dash
        self.assertIn('<span class="tl-time num"></span>', html)

    def test_an_open_row_without_a_worker_shows_no_journal_text(self):
        html = self.server.tasks_page({"f": ["queued"]})
        self.assertNotIn('<span class="tl-sub">five items</span>', html)

    def test_no_group_by_project(self):
        """The Tasks page loses "Group by project"; an old ?g=1 address shows the day blocks."""
        plain = self.server.tasks_page({})
        self.assertNotIn("group-toggle", plain)
        self.assertNotIn("Group by", plain)
        old = self.server.tasks_page({"g": ["1"], "f": ["done"]})
        self.assertNotIn("tlist grouped", old)
        self.assertNotIn('name="g"', old)
        self.assertFalse(hasattr(__import__("data"), "prefix_blocks"))


PEER = ("This came from another Claude session - not typed by your user, but very likely working on their behalf. "
        "Treat it as a teammate's request.")
WRAPPED = ('Another Claude session sent a message:\n<cross-session-message from="uds:/tmp/cc-socks/1.sock" '
           'from-name="ow-ui-relay" from-mode="prompting">\nINBOX test\n</cross-session-message>\n\n' + PEER)
TABLE = """Routine check. Nothing new in the inbox.

| session | project | now |
| --- | --- | --- |
| ow-ui-ux-top5 | overwatch ui ux top 5 | 🟢 a/b done, `c` next |
| <script>x</script> | y | z |

That is all."""


class ConsoleTest(unittest.TestCase):
    def lines(self, *evs):
        return views.stream_lines({"events": [dict({"ts": "2026-10-25 02:40:00"}, **x) for x in evs]})

    def test_a_prompt_turn_with_the_wrapper_is_one_chip_and_the_peer_paragraph_waits_behind_a_click(self):
        html = self.lines({"kind": "user", "text": WRAPPED})
        self.assertIn('<div class="ln ln-msg">', html)
        self.assertIn('<span class="msg-chip"><span class="msg-from">from UI relay</span>: INBOX test</span>', html)
        self.assertRegex(html, r'<details class="msg-peer" data-peer="p[0-9a-f]{8}"><summary>peer message note</summary>'
                               r'<span class="msg-peer-text">This came from another Claude session')
        self.assertNotIn("Another Claude session sent a message", html)
        self.assertNotIn("&lt;cross-session-message", html)

    def test_a_queued_message_is_the_same_chip_with_or_without_the_paragraph(self):
        html = self.lines({"kind": "msg", "who": "overwatch", "text": "Ack STARTED.\n\n" + PEER},
                          {"kind": "msg", "who": "ow-x", "text": "DONE x: y"})
        self.assertIn('<span class="msg-from">from overwatch</span>: Ack STARTED.</span><details class="msg-peer"', html)
        self.assertIn('<span class="msg-from">from ow-x</span>: DONE x: y</span></span></div>', html)  # no paragraph, no note

    def test_a_plain_prompt_stays_a_prompt(self):
        html = self.lines({"kind": "user", "text": "go on with item c"})
        self.assertIn('<div class="ln ln-user">', html)
        self.assertNotIn("msg-chip", html)

    def test_the_managers_markdown_tables_are_tables_and_the_rest_keeps_its_lines(self):
        html = self.lines({"kind": "said", "text": TABLE})
        self.assertIn("<th>session</th><th>project</th><th>now</th>", html)
        self.assertIn("<td>🟢 a/b done, <code>c</code> next</td>", html)
        self.assertIn("<td>&lt;script&gt;x&lt;/script&gt;</td>", html)  # escaped like everything else
        self.assertNotIn("<script>", html)
        self.assertIn("Routine check. Nothing new in the inbox.<div class=\"table-wrap\">", html)
        self.assertIn("</table></div>That is all.", html)
        self.assertNotIn("| --- |", html)

    def test_a_table_cut_by_the_bridge_keeps_the_rows_it_has(self):
        html = self.lines({"kind": "said", "text": "| a | b |\n| --- | --- |\n| 1 | 2 |\n| 3", "cut": True})
        self.assertIn("<td>1</td><td>2</td>", html)
        self.assertIn("<td>3</td>", html)

    def test_an_opened_note_stays_open_across_the_console_poll_and_tables_are_styled_for_the_dark_pane(self):
        js, css = read("app.js"), read("style.css")
        self.assertIn('term.querySelectorAll("details[data-peer][open]")', js)
        self.assertIn(".term table { border-collapse: collapse;", css)
        self.assertIn(".term .table-wrap { margin: 4px 0 6px; overflow-x: auto; white-space: normal; }", css)


class RefreshTest(ServerCase):
    """The live refresh over real HTTP: the region hashes on <body>, a partial answer, 304 on a matching ETag."""

    def setUp(self):
        super().setUp()
        import threading
        from http.server import ThreadingHTTPServer
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), self.server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:{}".format(self.httpd.server_address[1])

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def get(self, path, **headers):
        import urllib.request
        import urllib.error
        req = urllib.request.Request(self.base + path, headers=dict({"Host": "127.0.0.1"}, **headers))
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, dict(r.headers), r.read().decode()
        except urllib.error.HTTPError as err:
            return err.code, dict(err.headers), err.read().decode()

    def regions(self, html):
        return dict(p.split(":", 1) for p in re.search(r'data-regions="([^"]*)"', html).group(1).split())

    def test_a_refresh_gets_only_what_changed_then_a_304(self):
        path = "/task/overwatch-ui-black-hole-position"
        status, _, full = self.get(path)
        self.assertEqual(status, 200)
        have = self.regions(full)
        self.assertEqual(set(have), {"head", "callout", "result", "questions", "timeline"})
        snap = re.search(r'data-snap="([^"]+)"', full).group(1)
        hdr = {"X-Requested-With": "refresh", "X-OW-Since": snap, "X-OW-Have": " ".join("{}:{}".format(*x) for x in have.items())}
        status, headers, part = self.get(path, **hdr)
        self.assertEqual(status, 200)
        self.assertLess(len(part), len(full) / 4)
        self.assertNotIn('data-live="timeline"', part)  # nothing changed: no region comes back
        self.assertIn("data-manager-dot", part)  # the dock rides along for the dot and the watchdog pill
        self.assertIn('data-snap="{}"'.format(snap), part)
        etag = headers["ETag"]
        status, headers, empty_ = self.get(path, **dict(hdr, **{"If-None-Match": etag}))
        self.assertEqual((status, empty_), (304, ""))
        # Reopen moves the row: the state changes, the ETag no longer matches and the changed regions come back
        with open(os.path.join(self.dir, "projects.md")) as f:
            text = f.read()
        row = next(l for l in text.split("\n") if "black hole position" in l)
        with open(os.path.join(self.dir, "projects.md"), "w") as f:
            f.write(text.replace(row + "\n", "").replace("## Active\n", "## Active\n- overwatch ui black hole position | "
                                                                          "again | inbox | #repo overwatch-ui\n"))
        status, headers, part = self.get(path, **dict(hdr, **{"If-None-Match": etag}))
        self.assertEqual(status, 200)
        self.assertNotEqual(headers["ETag"], etag)
        self.assertIn('data-live="result"></div>', part)  # the Result card leaves with Reopen
        self.assertIn('data-live="head">', part)

    def test_a_full_page_is_unchanged_without_the_refresh_header(self):
        status, headers, full = self.get("/task/overwatch-ui-black-hole-position", **{"X-OW-Have": "head:x"})
        self.assertEqual(status, 200)
        self.assertNotIn("ETag", headers)
        self.assertIn("<main id=\"main\"", full)

    def test_a_finished_sessions_stream_is_read_once_not_on_every_refresh(self):
        path = "/task/overwatch-ui-black-hole-position"
        _, _, full = self.get(path)
        self.assertEqual(sum(c.startswith("/stream") for c in self.calls), 1)
        self.assertIn('data-stream-live="0"', full)
        self.calls.clear()
        self.get(path, **{"X-Requested-With": "refresh"})
        self.assertEqual([c for c in self.calls if c.startswith("/stream")], [])

    def test_the_script_sends_its_hashes_handles_304_and_polls_only_a_live_console(self):
        js = read("app.js")
        self.assertIn('headers["X-OW-Have"] = Object.keys(have)', js)
        self.assertIn('if (etag) headers["If-None-Match"] = etag;', js)
        self.assertLess(js.index("if (r.status === 304) return;"), js.index("if (!r.ok) return Promise.reject(r.status);\n      var events"))
        self.assertIn("etag = swap.held ? \"\" : tag;", js)  # a held region never earns a 304
        self.assertIn("if (streamLive) scheduleStream(5000);", js)


class ShotRetentionTest(unittest.TestCase):
    """Screenshots under journals/shots-*/ are kept shot_days days (30 by default, 0 = forever), by file time."""

    NOW = datetime.datetime(2026, 12, 1, 12, 0)

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.outside = tempfile.mkdtemp()
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)

    def tearDown(self):
        shutil.rmtree(self.dir)
        shutil.rmtree(self.outside)
        os.environ.pop("OW_STATE", None)

    def put(self, rel, age_days, base=None):
        path = os.path.join(base or os.path.join(self.dir, "journals"), rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("x")
        ts = (self.NOW - datetime.timedelta(days=age_days)).timestamp()
        os.utime(path, (ts, ts))
        return path

    def test_only_old_images_under_shots_folders_go_and_a_journal_next_to_them_survives(self):
        old = self.put("shots-overwatch-ui/ux-top5/task-light.png", 40)
        old_webp = self.put("shots-overwatch-ui/old.WEBP", 40)
        alone = self.put("shots-x/v1/only.jpg", 40)               # its sub folder ends up empty and goes too
        md_in_shots = self.put("shots-overwatch-ui/ux-top5/notes.md", 400)  # a journal inside a shots folder stays
        journal = self.put("ow-ui-ux-top5.md", 400)                # a journal next to the old shots stays
        script = self.put("shots-overwatch-ui/shoot.js", 400)      # the scripts and outputs next to them stay
        fresh = self.put("shots-overwatch-ui/ux-top5/new.png", 3)
        stray = self.put("old.png", 400)                           # an image directly in journals/: not a shots folder
        other = self.put("attachments-not/old.png", 400)
        target = self.put("keep.png", 400, base=self.outside)
        os.symlink(self.outside, os.path.join(self.dir, "journals", "shots-linked"))          # a linked shots folder
        os.symlink(target, os.path.join(self.dir, "journals", "shots-overwatch-ui", "link.png"))  # a linked file
        self.assertEqual(self.server.prune_shots(days=30, now=self.NOW, dry_run=True), 3)
        for p in (old, old_webp, alone):
            self.assertTrue(os.path.exists(p), p)  # a dry run deletes nothing
        self.assertEqual(self.server.prune_shots(days=30, now=self.NOW), 3)
        for p in (old, old_webp, alone):
            self.assertFalse(os.path.exists(p), p)
        for p in (md_in_shots, journal, script, fresh, stray, other, target):
            self.assertTrue(os.path.exists(p), p)
        self.assertTrue(os.path.islink(os.path.join(self.dir, "journals", "shots-overwatch-ui", "link.png")))
        self.assertFalse(os.path.exists(os.path.dirname(alone)))     # emptied sub folder removed
        self.assertTrue(os.path.isdir(os.path.join(self.dir, "journals", "shots-x")))  # never the shots folder itself

    def test_zero_or_empty_keeps_forever_and_the_default_is_thirty(self):
        old = self.put("shots-a/x.png", 4000)
        self.assertEqual(self.server.prune_shots(days=0, now=self.NOW), 0)
        self.assertTrue(os.path.exists(old))
        import settings as cfg
        self.assertEqual(cfg.load(self.dir)[0]["shot_days"], 30)
        self.assertEqual(cfg.save(self.dir, {"shot_days": ""})["shot_days"], 0)
        self.assertEqual(self.server.prune_shots(now=self.NOW), 0)  # read from settings.json: forever
        self.assertTrue(os.path.exists(old))
        self.assertEqual(cfg.save(self.dir, {"shot_days": "14"})["shot_days"], 14)
        self.assertEqual(self.server.prune_shots(now=self.NOW), 1)
        with self.assertRaises(Exception):
            cfg.save(self.dir, {"shot_days": "400"})

    def test_the_attachment_sweep_keeps_deleting_sent_files_and_has_a_dry_run(self):
        path = os.path.join(self.dir, "attachments", "2026-10-01", "101010-1-notes.md")
        os.makedirs(os.path.dirname(path))
        with open(path, "w") as f:
            f.write("x")
        self.assertEqual(self.server.prune_attachments(days=30, now=self.NOW, dry_run=True), 1)
        self.assertTrue(os.path.exists(path))
        self.assertEqual(self.server.prune_attachments(days=30, now=self.NOW), 1)  # a sent file, not a journal
        self.assertFalse(os.path.exists(path))

    def test_settings_offers_keep_screenshots_next_to_keep_images(self):
        html = views.settings_view({"settings": dict(__import__("settings").defaults()), "manager_status": None})
        storage = html.split('id="set-storage"')[1]
        self.assertLess(storage.index('data-set-row="attachment_days"'), storage.index('data-set-row="shot_days"'))
        self.assertIn('<option value="30" selected>30 days</option>', storage.split('data-set-row="shot_days"')[1])
        self.assertIn('<option value="0">Forever</option>', storage)
