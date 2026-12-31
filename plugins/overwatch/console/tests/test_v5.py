"""Tests for v5: History day blocks and pages, the "starting" state from the ledger Roster, ideas under the prompt
only while their task is not running, the run facts block, workers mapped by a row note, and the chrome (no cost,
no search, Manager on the right, theme toggle, live regions outside the prompt).
Run: python3 -m unittest discover -s tests"""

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
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import data  # noqa: E402
import views  # noqa: E402

TODAY = datetime.date(2026, 10, 23)


class DayBlocksTest(unittest.TestCase):
    def entries(self):
        return [{"date": "2026-10-20", "time": "10:00", "n": 1}, {"date": "", "time": "", "n": 2},
                {"date": "2026-10-23", "time": "08:00", "n": 3}, {"date": "2026-10-22", "time": "23:59", "n": 4},
                {"date": "2026-10-23", "time": "09:30", "n": 5}]

    def test_newest_first_with_today_yesterday_dated_and_undated_last(self):
        blocks = data.day_blocks(data.history_sort(self.entries()), TODAY)
        self.assertEqual([label for label, _ in blocks], ["Today", "Yesterday", "20 Oct 2026", "Undated"])
        self.assertEqual([x["n"] for x in blocks[0][1]], [5, 3])

    def test_pages_of_100_keep_the_day_grouping(self):
        items = [{"date": "2026-10-23", "time": "%02d:%02d" % divmod(i, 60), "n": i} for i in range(150)]
        items += [{"date": "2026-10-22", "time": "12:00", "n": 1000 + i} for i in range(100)]
        ordered = data.history_sort(items)
        first, page, pages = data.paginate(ordered, 1)
        self.assertEqual((len(first), page, pages), (100, 1, 3))
        second, _, _ = data.paginate(ordered, 2)
        # page 2 ends Today and starts Yesterday: both get their own heading on that page
        self.assertEqual([(label, len(xs)) for label, xs in data.day_blocks(second, TODAY)], [("Today", 50), ("Yesterday", 50)])
        self.assertEqual(data.paginate(ordered, 9)[1:], (3, 3))
        self.assertEqual(data.paginate(ordered, 0)[1], 1)
        self.assertEqual(data.paginate([], 1), ([], 1, 1))

    def test_page_numbers_skip_long_runs(self):
        self.assertEqual(data.page_numbers(6, 20), [1, None, 4, 5, 6, 7, 8, None, 20])
        self.assertEqual(data.page_numbers(1, 3), [1, 2, 3])

    def test_history_view_has_day_headings_and_a_pager_that_keeps_the_search(self):
        # History is part of Tasks now (item 7, 2026-10-23): the same day blocks and pager on /tasks
        p = data.parse_row("- 2026-10-23 09:00 one | g | s | #repo x")
        ctx = {"term": "gate", "blocks": data.day_blocks([{"kind": "task", "task": "one", "date": "2026-10-23", "time": "09:00"}],
                                                         TODAY),
               "tasks": {"one": {"p": p}}, "task_info": {"one": {"prs": [], "state": "done", "workers": [], "needs": []}},
               "total": 250, "page": 2, "pages": 3, "filter": "done", "repo": "", "repos": [],
               "counts": {k: 0 for k in data.STATE_ORDER}}
        html = views.tasks_view(ctx)
        self.assertIn('<h2 class="day-h">Today', html)
        self.assertIn('href="/tasks?f=done&amp;q=gate" rel="prev"', html)
        self.assertIn('href="/tasks?f=done&amp;q=gate&amp;page=3" rel="next"', html)
        self.assertIn('<span class="pg" aria-current="page">2</span>', html)
        self.assertNotIn("Log", html)
        self.assertNotIn("Journals", html)
        self.assertNotIn("/journal?", html)


class DoneStampTest(unittest.TestCase):
    def test_both_row_shapes_and_the_journal_fallbacks(self):
        prefixed = "- 2026-10-22 23:36 po list | list at warehouses:manage | the owner | #repo shop-api"
        field = "- create route at warehouses:manage | PR #2007 merged | done 2026-10-23 00:29 | #repo shop-ui"
        bare = "- old task | g | s | #repo x"
        stamp = lambda row, *a: data.done_stamp(data.parse_row(row), row, *a)
        self.assertEqual(stamp(prefixed), "2026-10-22 23:36")
        self.assertEqual(stamp(field), "2026-10-23 00:29")
        self.assertEqual(stamp(bare, "# j\nupdated: 2026-10-21 18:05 by w\n"), "2026-10-21 18:05")
        mtime = datetime.datetime(2026, 10, 20, 7, 30).timestamp()
        self.assertEqual(stamp(bare, "# no updated line", mtime), "2026-10-20 07:30")
        self.assertEqual(stamp(bare), "")


class StartingTest(unittest.TestCase):
    NOW = datetime.datetime(2026, 10, 23, 9, 20)

    def test_roster_phrases(self):
        r = lambda s, idea=False: data.start_reason(s, idea, self.NOW)
        self.assertEqual(r("prompt written 09:12, spawn next"), "preparing")
        self.assertEqual(r("waiting for capacity (8/8)"), "waiting for capacity")
        self.assertEqual(r("blocked-on-owner: merge grant"), "waiting for you")
        self.assertEqual(r("active (worker e46a184f, 09:10)"), "launching")
        self.assertEqual(r("active (worker e46a184f, 08:40)"), "")  # launched 40 min ago and still no session
        self.assertEqual(r("done 22:06"), "")
        self.assertEqual(r("interrupted"), "")
        self.assertEqual(r("", idea=True), "preparing")
        self.assertEqual(r(""), "")

    def test_state(self):
        p = data.parse_row("- t | g | s | #repo x")
        self.assertEqual(data.task_state("active", p, False, None, "preparing"), "starting")
        self.assertEqual(data.task_state("active", p, True, None, "preparing"), "running")
        self.assertEqual(data.task_state("active", p, False, None, ""), "queued")
        self.assertEqual(data.task_state("active", p, False, [{"open": True}], "preparing"), "waiting")


def dash_ctx(states, inbox):
    tasks, info = {}, {}
    for name, (state, start, workers) in states.items():
        tasks[name] = {"p": data.parse_row("- {} | g | s | #repo x".format(name)), "section": "active", "row": ""}
        info[name] = {"state": state, "start": start, "workers": workers, "needs": [], "prs": []}
    # what server.gather adds, at 09:15 on the fixture day (the ideas below were taken 09:05 to 09:09)
    starting, _ = data.idea_placeholders(inbox, tasks, "2026-10-23", datetime.datetime(2026, 10, 23, 9, 15))
    return {"tasks": tasks, "task_info": info, "inbox_all": inbox, "today": "2026-10-23", "needs": [], "orphans": [],
            "idea_placeholders": starting, "answered_ideas": data.answered_ideas(inbox,
            datetime.datetime(2026, 10, 23, 9, 15)), "done_recent": [], "stats": {"running": 1, "needs": 0, "queued": 0, "starting": 1, "done_24h": 0, "open_prs": []}}


def idea(text, status):
    """One inbox.md line as data.inbox parses it."""
    line = "- 2026-10-23 09:00 | {} | status: new".format(text) + ("" if status == "new" else " | status: " + status)
    return data.inbox(line)[0]


class DashboardTest(unittest.TestCase):
    def setUp(self):
        w = {"name": "run-1", "started": None, "last": "", "status": "working", "prs": []}
        self.ctx = dash_ctx({"runs": ("running", "", [w]), "starts": ("starting", "preparing", []), "ends": ("done", "", [])},
                            [idea("idea A", "taken 09:05, task: runs"), idea("idea B", "taken 09:06, task: starts"),
                             idea("idea C", "taken 09:07, task: ends"), idea("idea D", "new"),
                             idea("idea E", "declined 09:08, already shipped"), idea("idea F", "taken 09:09, task: unwritten")])

    def test_idea_lines_only_while_not_taken(self):
        # item 8: under the prompt only what the manager has not taken yet, in words
        html = views.idea_lines(self.ctx)
        for gone in ("idea A", "idea B", "idea C", "idea E", "idea F"):
            self.assertNotIn(gone, html)
        self.assertIn("idea D", html)
        self.assertIn("waiting for the manager", html)
        self.assertIn('<summary class="btn-link">edit</summary>', html)
        self.assertNotIn("typing", html)  # no dots

    def test_running_lists_starting_tasks_and_the_prompt_is_outside_live_regions(self):
        html = views.dashboard(self.ctx)
        self.assertNotIn("/tasks/new", html)
        self.assertNotIn("New task", html)
        running = html.split('data-live="running"')[1]
        self.assertIn(">starts<", running)
        self.assertIn("preparing", running)
        self.assertIn(">unwritten<", running)  # taken, row not written yet: starting, preparing, in Running only
        self.assertIn('<span class="count num">3</span>', running)
        self.assertEqual(html.count(">starts<"), 1)  # never twice on the Dashboard
        ask = html.split('<section class="ask"')[1].split("</form>")[0]
        self.assertNotIn("data-live", ask)
        for key in ("pills", "ideas", "needyou", "running"):
            self.assertEqual(html.count('data-live="{}"'.format(key)), 1, key)
        self.assertNotIn('data-live="done"', html)  # no Done on the Dashboard: Tasks has it, one click from the numbers
        self.assertIn('href="/tasks?f=done24"', html.split('data-live="pills"')[1])  # exactly the set the pill counts
        self.assertLess(html.index('<section class="ask"'), html.index('data-live="pills"'))  # the prompt comes first
        # Running is a quiet list without a card behind it
        self.assertIn('<div class="plain"><ul class="tlist quiet">', running)
        self.assertNotIn("glass card", running.split("</section>")[0])
        self.assertIn('href="/tasks?f=starting"', html)
        self.assertNotIn("$", html)


class DashboardRunningEmptyTest(unittest.TestCase):
    """With nothing in Running the whole section is left out (no heading, no count, no
    "Nothing running"); its live region stays, empty, so a refresh can bring the section back."""

    def test_nothing_running_leaves_the_section_out(self):
        html = views.dashboard(dash_ctx({"ends": ("done", "", [])}, []))
        self.assertIn('<div class="live" data-live="running"></div>', html)
        self.assertNotIn('id="running-h"', html)
        self.assertNotIn(">Running<", html)
        self.assertNotIn("Nothing running", html)
        self.assertIn('data-live="pills"', html)  # the numbers stay

    def test_one_running_task_shows_heading_count_and_row(self):
        w = {"name": "run-1", "started": None, "last": "", "status": "working", "prs": []}
        html = views.dashboard(dash_ctx({"runs": ("running", "", [w])}, []))
        running = html.split('data-live="running">')[1]  # the last region on the Dashboard
        self.assertIn('<h2 id="running-h">Running<span class="count num">1</span></h2>', running)
        self.assertIn(">runs<", running)
        self.assertNotIn("run-1", running)  # no worker name on the Dashboard row
        self.assertNotIn("Nothing running", html)


class ChromeTest(unittest.TestCase):
    """No top bar: a dock at the bottom (overwatch, Tasks, Settings) and the theme icon alone in the top right corner."""

    def dock(self, html):
        return html.split('<nav class="dock" aria-label="Views">')[1].split("</nav>")[0]

    def test_no_top_bar_and_the_theme_icon_alone_in_the_corner(self):
        html = views.page("x", "", "/", {"manager": {"status": "busy"}})
        self.assertNotIn('action="/search"', html)
        for gone in ('<header class="bar"', 'class="views"', "bar-end", "bar-manager"):
            self.assertNotIn(gone, html)
        corner = html.split('<div class="corner">')[1].split("</div>\n")[0]
        self.assertEqual(corner.count("data-theme-set="), 3)
        self.assertEqual(corner.count("<summary"), 1)  # one small icon; the three modes sit in its menu
        self.assertIn('aria-label="Theme: Light"', corner)  # the icon has a label (theme.js keeps it current)
        self.assertIn('role="menu"', corner)
        self.assertEqual(corner.count('role="menuitemradio"'), 3)
        self.assertNotIn("/manager", corner)
        self.assertLess(html.index('<div class="corner">'), html.index("<main"))
        head = html.split("</head>")[0]
        self.assertLess(head.index("/static/theme.js"), head.index("/static/style.css"))
        self.assertNotIn("defer", head)

    def test_dock_has_three_items_and_marks_the_current_page(self):
        for active, current in (("/", "/"), ("/tasks", "/tasks"), ("/settings", "/settings"), ("/manager", "/settings")):
            dock = self.dock(views.page("x", "", active, {"manager": {"status": "busy"}}))
            self.assertEqual(re.findall(r'<a class="dock-item[^"]*" href="([^"]+)"', dock), ["/", "/tasks", "/settings"])
            self.assertEqual(re.findall(r'href="([^"]+)" aria-current="page"', dock), [current], active)
            self.assertNotIn("/manager", dock)  # the Manager lives at the top of Settings
        home = self.dock(views.page("x", "", "/", {}))
        self.assertIn('<a class="dock-item dock-home" href="/" aria-current="page"><span class="brand-mark" aria-hidden="true">'
                      '</span><span class="dock-word">overwatch</span></a>', home)
        self.assertNotIn("aria-current", self.dock(views.page("Not found", "", None, {})))  # an error page marks nothing

    def test_dock_comes_before_main_so_tab_reaches_it_early(self):
        html = views.page("x", "", "/tasks", {})
        self.assertLess(html.index('<a class="skip" href="#main">'), html.index('<nav class="dock"'))
        self.assertLess(html.index('<nav class="dock"'), html.index('<main id="main"'))
        self.assertNotIn('tabindex="-1"', self.dock(html))

    def test_findings_badge_sits_on_the_dock_next_to_overwatch(self):
        html = views.page("x", "", "/", {"watchdog": {"ok": False, "level": "alert", "findings": ["no cron", "lock"]}})
        dock = self.dock(html)
        self.assertEqual(html.count("data-wd-slot"), 1)
        after_home = dock.split('<span class="dock-word">overwatch</span></a>')[1]
        self.assertTrue(after_home.lstrip().startswith('<span class="wd-slot" data-wd-slot><details class="menu wd-menu" '
                                                       'data-wd-menu><summary class="wd-pill wd-alert"'))
        self.assertIn("2 findings", dock)
        warn = self.dock(views.page("x", "", "/", {"watchdog": {"ok": False, "level": "warn", "findings": ["x"]}}))
        self.assertIn("wd-pill wd-warn", warn)
        self.assertIn('<span class="wd-slot" data-wd-slot></span>', self.dock(views.page("x", "", "/", {"watchdog": {"ok": True}})))


class DockStaticTest(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(os.path.dirname(__file__), "..", "app", "static", name)) as f:
            return f.read()

    def test_the_refresh_follows_the_dock_and_no_top_bar_css_is_left(self):
        js, css = self.read("app.js"), self.read("style.css")
        self.assertIn('document.querySelector("[data-manager-dot]")', js)  # the manager dot follows the live refresh
        self.assertIn('document.querySelector("[data-wd-slot]")', js)
        self.assertIn('document.querySelector(".brand-mark")', js)  # the pool colour still reaches the dock's mark
        self.assertNotIn(".bar-manager", js)
        for gone in (".bar-inner", ".bar-end", ".bar-manager", ".views a"):
            self.assertNotIn(gone, css)
        self.assertRegex(css, r"\.dock \{ position: fixed; left: 50%; bottom: ")
        self.assertRegex(css, r"\.corner \{ position: fixed; top: 14px; right: 16px;")
        self.assertIn('.dock-item[aria-current="page"]', css)


class ComposerCentreStaticTest(unittest.TestCase):
    """The Dashboard prompt sits in the middle of the screen, placed from the viewport (never from the content under
    it), the rings are centred on it on every page, and the rings are a touch stronger than the first backdrop's."""

    def setUp(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "app", "static", "style.css")) as f:
            self.css = f.read()

    def test_the_prompt_is_placed_from_the_small_viewport_height(self):
        self.assertIn("--ask-mid: calc(50svh - 37px);", self.css)  # the middle of the screen above the 74px dock
        self.assertIn("--ask-top: max(40px, calc(var(--ask-mid) - 60px - var(--ask-half)));", self.css)
        self.assertIn(".ask { margin: var(--ask-top) auto 0; }", self.css)
        self.assertNotIn("data-tracker-row", self.css)  # no ticket row under the prompt any more
        self.assertNotRegex(self.css, r"\.dash \{[^}]*(min-height|display: flex)")  # no content-driven centring

    def test_the_rings_sit_on_the_black_hole_above_the_prompt_on_every_page(self):
        """The rings' centre (the black hole) moves above the prompt, centred on it."""
        self.assertIn("body::before { --ring-y: var(--hole-y);", self.css)
        self.assertEqual(re.findall(r"--ring-y:", self.css), ["--ring-y:"])  # no page moves them elsewhere

    def test_on_the_dashboard_the_black_hole_sits_just_above_the_prompt(self):
        """The black hole (the rings' centre) a little lower, just above the form,
        50px over the box's top edge, measured from the box so it follows it."""
        self.assertIn("--hole-y: max(56px, calc(60px + var(--ask-top) - 50px));", self.css)
        # 14:59: one place on every page, so the backdrop never moves between the Dashboard, Tasks and Settings
        self.assertEqual(len(re.findall(r"--hole-y: max\(", self.css)), 1)
        self.assertNotIn("body.is-dash {", self.css)
        with open(os.path.join(os.path.dirname(__file__), "..", "app", "static", "app.js")) as f:
            js = f.read()
        place = js.split("var placeHole = function () {")[1].split("};")[0]
        self.assertIn("askForm.getBoundingClientRect().top + window.scrollY", place)
        self.assertIn('document.body.style.setProperty("--hole-y"', place)
        self.assertIn("var HOLE_GAP = 50,", js)
        self.assertIn("window.addEventListener(\"resize\", replace);", js)
        self.assertIn("ro.observe(askForm);", js)

    def test_the_task_page_and_the_tasks_list_fit_a_narrow_screen(self):
        """On a phone or a narrow window a facts chip does not spill over the next line (the
        source note left the header at 14:49), the console toolbar wraps instead of squeezing the name, timeline rows wrap their summary instead of
        cutting it and running past the card, and the Tasks list shows whole names."""
        self.assertIn(".facts .chip { height: auto; min-height: 22px;", self.css)  # every width: it grows with its text
        narrow = self.css.split("@media (max-width: 760px) {")[1:]
        block = "".join(b.split("\n}\n")[0] for b in narrow)
        for rule in (".term-tools { flex-wrap: wrap;", ".term-name { flex: 1 1 60%; min-width: 0; white-space: nowrap;",
                     ".tool-search input { width: 100%; }",
                     ".ev { grid-template-columns: 24px 44px minmax(0, 1fr);", ".ev-label { white-space: normal;",
                     ".ev-detail { grid-column: 3 / -1; white-space: normal;", "-webkit-line-clamp: 2;",
                     ".tl-name { max-width: none; white-space: normal;", ".tl-sub { grid-column: -2 / -1; }"):
            self.assertIn(rule, block)

    def test_the_prompt_is_liquid_glass_with_a_plain_fallback(self):
        """The prompt as Apple's light liquid glass (kube.io): a bezel that refracts the rings
        where the browser can (Chromium: an SVG filter as the backdrop), a specular rim everywhere, plain blur else."""
        box = self.css.split(".ask-box { position: relative;")[1].split("}")[0]
        self.assertIn("background: var(--lens-fill);", box)
        self.assertIn("backdrop-filter: blur(8px) saturate(170%);", box)  # the fallback everywhere
        self.assertIn("html.has-lens .ask-box { -webkit-backdrop-filter: url(#ow-lens); backdrop-filter: url(#ow-lens); }", self.css)
        self.assertIn(".ask-box::before {", self.css)  # the specular rim
        self.assertIn("@media (prefers-reduced-transparency: reduce)", self.css)
        dark = self.css.split('html[data-theme="dark"] {')[1].split("}")[0]
        self.assertIn("--lens-fill:", dark)
        self.assertIn("--lens-fill:", self.css.split(":root {")[1].split("}")[0])
        self.assertNotIn("max(13vh, 40px) + 34px", self.css)  # the old Tasks / Settings centre is gone

    def test_the_rings_are_a_touch_stronger_in_both_themes(self):
        light, dark = re.findall(r"--rings: rgba\((\d+), (\d+), (\d+), ([\d.]+)\);", self.css)
        self.assertEqual(light[:3], ("24", "24", "32"))
        self.assertEqual(dark[:3], ("255", "255", "255"))
        # the same relative step from the first backdrop (0.055 light, 0.042 dark): visible, still a background
        for (*_, alpha), was in ((light, 0.055), (dark, 0.042)):
            self.assertGreaterEqual(float(alpha) / was, 1.4)
            self.assertLessEqual(float(alpha), 0.1)


class RunFactsTest(unittest.TestCase):
    def facts(self, **kw):
        start = datetime.datetime(2026, 10, 22, 22, 0)
        f = {"live": False, "start": start, "end": start + datetime.timedelta(hours=2, minutes=5), "duration": "2 h 05 min",
             "model": "Opus 5.6", "prompt": "You are <b>one</b> worker", "turns": 4, "messages": 90, "tool_calls": 120,
             "subagents": 3, "last": start + datetime.timedelta(hours=2, minutes=5), "mode": "auto"}
        f.update(kw)
        return f

    def test_meta_items_with_hover_titles_and_no_cost(self):
        meta = views.run_meta(self.facts(), sessions=2)
        html = " · ".join(meta)
        for want in ("took 2 h 05 min", "Opus 5.6", '<span class="num">120</span> tool calls',
                     '<span class="num">3</span> subagents', '<span class="num">2</span> sessions'):
            self.assertIn(want, html)
        self.assertNotIn("turn", html)  # The owner dropped turns from the meta line
        self.assertNotIn('title="Times the worker was woken', html)
        self.assertIn('title="Commands, file reads, edits', html)
        self.assertNotIn("<dt>", html)  # one line, no labels-above-values grid
        self.assertNotIn("$", html)
        self.assertNotIn("active", html)  # a finished run shows its span, not "active ... ago"
        live = " ".join(views.run_meta(self.facts(live=True, last=datetime.datetime.now())))
        self.assertIn("running for 2 h 05 min", live)
        self.assertIn("active just now", live)
        self.assertRegex(re.sub(r"<[^>]+>", "", " · ".join(views.run_meta(self.facts(tool_calls=1)))), r"\b1 tool call ·")
        self.assertEqual(views.run_meta(None), [])


class ServerTest(unittest.TestCase):
    LEDGER = """# Ledger
## Manager
session: overwatch
## Roster

| project | goal | priority | source | status | grants | model | journal |
| --- | --- | --- | --- | --- | --- | --- | --- |
| prep task | g | 1 | inbox | prompt written 09:12, spawn next | none | opus | none |

## Live sessions

| title | name | id | project | model | mode | started | last journal | last check | goal |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |

## Notify log
- 2026-10-23 09:01 noted task picked up by side-run
"""
    PROJECTS = """# Projects

## Active

- prep task | g | inbox | #repo x
- noted task | g | ui | #repo x (worker side-run, added from the UI 09:00)

## Parked by the owner

## Done (move rows here, newest first)

- old thing | finished long ago | s | #repo x
"""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "prompts"))
        os.makedirs(os.path.join(self.dir, "journals"))
        for name, text in (("projects.md", self.PROJECTS), ("ledger.md", self.LEDGER),
                           ("prompts/side-run.md", "You are one worker named side-run"),
                           ("journals/old-thing.md", "# old thing journal\nupdated: 2026-10-21 18:05 by old-thing\n")):
            with open(os.path.join(self.dir, name), "w") as f:
                f.write(text)
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        started = (datetime.datetime.now() - datetime.timedelta(minutes=90)).timestamp() * 1000
        self.session = {"name": "side-run", "id": "abcd1234", "sessionId": "abcd1234-0000", "kind": "background",
                        "status": "busy", "startedAt": started, "cwd": "/work/x"}

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": [self.session]}
            if path == "/capacity":
                return {"text": ""}
            if path == "/repos":
                return {"repos": []}
            if path.startswith("/facts"):
                return {"facts": {"side-run": {"model": "claude-sonnet-5-6", "first": "", "last_at": "", "turns": 2,
                                               "messages": 10, "tool_calls": 7, "subagents": 1, "first_prompt": "from the transcript",
                                               "last": {}, "permission_mode": "auto"}}}
            return {}
        self.server.bridge = fake

    def tearDown(self):
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def test_row_note_maps_the_worker_and_roster_marks_starting(self):
        ctx = self.server.gather({})
        self.assertEqual(ctx["orphans"], [])
        self.assertEqual([w["name"] for w in ctx["task_info"]["noted task"]["workers"]], ["side-run"])
        self.assertEqual(ctx["task_info"]["noted task"]["state"], "running")
        self.assertEqual((ctx["task_info"]["prep task"]["state"], ctx["task_info"]["prep task"]["start"]), ("starting", "preparing"))
        self.assertEqual((ctx["stats"]["starting"], ctx["stats"]["queued"]), (1, 0))

    def test_a_done_row_without_a_date_takes_its_journal_date(self):
        ctx = self.server.gather({})
        self.assertEqual(ctx["tasks"]["old thing"]["p"]["date"], "2026-10-21 18:05")
        html = self.server.tasks_page({"f": ["done"]})
        self.assertIn('<h2 class="day-h">21 Oct 2026', html)
        self.assertNotIn("Undated", html)

    def test_session_details_read_passively(self):
        ctx = self.server.gather({})
        w = ctx["task_info"]["noted task"]["workers"][0]
        f = self.server.session_details(w, ctx)
        self.assertEqual((f["model"], f["subagents"], f["tool_calls"], f["turns"]), ("Sonnet 5.6", 1, 7, 2))
        self.assertNotIn("prompt", f)  # the start prompt is the console's pinned first row, not a details field
        self.assertTrue(f["live"])
        self.assertTrue(f["duration"].startswith("1 h 3"))

    def test_task_page_meta_line_carries_the_run_and_the_prompt_is_only_in_the_console(self):
        html = self.server.task_page({}, "noted-task")
        meta = html.split('<p class="facts">')[1].split("</p>")[0]
        text = re.sub(r"<[^>]+>", "", meta)
        for want in ("running for 1 h 3", "Sonnet 5.6", "7 tool calls"):
            self.assertIn(want, text)
        self.assertNotIn("turn", text)
        self.assertRegex(text, r"1 subagent$")
        self.assertNotIn("1h3", meta)  # the age is merged into "running for"
        self.assertNotIn('<section class="run"', html)
        self.assertIn('<dialog class="compose glass-float" id="compose"', html)  # the write box is the header's dialog now
        self.assertNotIn("<summary>Prompt", html)  # no second copy under the console
        self.assertNotIn("run-prompt", html)
        self.assertNotIn("<summary>Row</summary>", html)
        term = html.split('id="term"')[1].split("</div></div>")[0]
        self.assertIn("from the transcript", term)  # the start prompt is the console's first row
        self.assertNotIn("≈", html)
        self.assertNotIn("$", html.split("<main")[1])


if __name__ == "__main__":
    unittest.main()
