"""The Daily digest opens over the page it was clicked on (Dashboard, Tasks,
/preview) instead of leaving it, with "Daily digest" as the title and the date as a small caption; and the manager's
Start / Stop / Restart / Force stop show their effect at once and follow the real state without a reload. Every state
here is a temp folder (never the live one).
Run: python3 -m unittest discover -s tests"""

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
import views  # noqa: E402

from test_ux2 import LEDGER, PROJECTS  # noqa: E402
from test_manager_cmd import status  # noqa: E402

DATE = "2026-10-28"


def read_static(name):
    with open(os.path.join(HERE, "..", "app", "static", name)) as f:
        return f.read()


def css_rule(css, selector):
    return css.split("\n" + selector + " {", 1)[1].split("}", 1)[0]


class Pages(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        for sub in ("journals", "digest"):
            os.makedirs(os.path.join(self.dir, sub))
        os.environ["OW_STATE"] = self.dir
        self.write("projects.md", PROJECTS)
        self.write("ledger.md", LEDGER.format(""))
        import server
        self.server = importlib.reload(server)
        self.st = status("running in tmux")

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": []}
            if path == "/manager/status":
                return self.st
            if path == "/capacity":
                return {"text": ""}
            if path == "/repos":
                return {"repos": []}
            if path.startswith("/prs"):
                return {"prs": {}}
            return {}
        self.server.bridge = fake
        self.addCleanup(setattr, views._regions, "got", None)

    def tearDown(self):
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def write(self, name, text):
        with open(os.path.join(self.dir, name), "w") as f:
            f.write(text)

    def digest(self, date=None):
        import datetime as dt
        date = date or dt.date.today().isoformat()
        self.write("digest/{}.md".format(date), "# Overwatch digest\n\n## What moved\n\nFive cards closed.\n")
        return date

    def render(self, build):
        """The page and the inner html of each live region it rendered."""
        views.collect_regions()
        html = build()
        return html, dict((k, h) for k, _, h in views.collected_regions())


class DigestModal(Pages):
    def test_the_dashboard_line_opens_the_dialog_which_sits_outside_every_region(self):
        date = self.digest()
        html, regions = self.render(lambda: self.server.dashboard_page({}))
        self.assertIn('<a class="digest-open" href="/digest?d={0}" data-digest-open data-digest-date="{0}">'.format(date),
                      regions["digest"])
        self.assertEqual(html.count("data-digest-dialog"), 1)
        for key, inner in regions.items():
            self.assertNotIn("data-digest-dialog", inner, key)  # a refresh never closes or empties it
        dialog = re.search(r'<dialog class="compose digest-pop glass-float" data-digest-dialog aria-labelledby="digest-pop-h">'
                           r'(.*?)</dialog>', html, re.S)
        self.assertIsNotNone(dialog)
        self.assertIn('<button type="button" class="icon-btn digest-pop-x" data-digest-close aria-label="Close the digest"',
                      dialog.group(1))
        self.assertIn('<div class="digest-pop-body" data-digest-body tabindex="-1"></div>', dialog.group(1))  # filled on open
        self.assertNotIn("data-close-item", dialog.group(1))  # the item Esc handler never navigates from inside it

    def test_tasks_digest_rows_open_the_same_dialog(self):
        date = self.digest("2026-10-27")
        html, regions = self.render(lambda: self.server.tasks_page({"f": ["digests"]}))
        self.assertIn('<a class="tl-main" href="/digest?d={0}" data-digest-open data-digest-date="{0}">'.format(date),
                      regions["tasks"])
        self.assertEqual(html.count("data-digest-dialog"), 1)
        self.assertNotIn("data-digest-dialog", regions["tasks"])

    def test_the_fragment_is_heading_and_prose_only_without_a_page_or_gather(self):
        self.digest(DATE)

        def no_gather(*a, **kw):
            raise AssertionError("the fragment reads only the digest file")
        self.server.gather = no_gather
        part = self.server.digest_page({"d": [DATE], "part": ["1"]})
        self.assertTrue(part.startswith('<header class="digest-head"><h2 class="digest-title" id="digest-pop-h">'
                                        '<span class="need-kind k-digest">{}Daily digest</span>'
                                        '<span class="digest-date num">28 Oct 2026</span></h2></header>'.format(views.ICON["digest"])),
                        part[:300])
        self.assertIn("<h2>What moved</h2>", part)
        for gone in ("<html", "<main", "<nav", "data-live"):
            self.assertNotIn(gone, part)
        self.assertIn("There is no daily digest for 2020-01-01", self.server.digest_page({"d": ["2020-01-01"], "part": ["1"]}))
        self.assertIs(self.server.GET_ROUTES["/digest"], self.server.digest_page)

    def test_the_page_heading_is_the_title_with_the_date_as_a_small_caption(self):
        self.digest(DATE)
        page = self.server.digest_page({"d": [DATE]})
        self.assertIn('<h1 class="digest-title"><span class="need-kind k-digest">{}Daily digest</span>'
                      '<span class="digest-date num">28 Oct 2026</span></h1>'.format(views.ICON["digest"]), page)
        self.assertNotIn('</span> <span class="num">28 Oct 2026</span></h1>', page)  # no longer the title's size
        # the direct link still closes back to the Dashboard (Esc presses it on that page)
        self.assertIn('<a class="icon-btn digest-x" href="/" aria-label="Close the digest" title="Close" data-close-item>', page)
        css = read_static("style.css")
        date = css_rule(css, ".digest-date")
        for decl in ("font-size: var(--t1)", "font-weight: 400", "color: var(--muted)"):
            self.assertIn(decl, date)
        self.assertIn("font-size: var(--t1)", css_rule(css, ".crumbs"))  # the crumbs' size

    def test_preview_has_the_dialog_with_its_sample_inside_and_never_fetches(self):
        html = self.server.preview_page({})
        main = html.split("<main")[1]
        dialog = re.search(r'<dialog class="compose digest-pop glass-float" data-digest-dialog data-digest-static '
                           r'data-digest-date="{}" aria-labelledby="digest-pop-h">(.*?)</dialog>'.format(DATE), main, re.S)
        self.assertIsNotNone(dialog)
        self.assertIn('<span class="digest-date num">28 Oct 2026</span>', dialog.group(1))
        self.assertIn("Overwatch digest (sample)", dialog.group(1))
        openers = re.findall(r'href="/digest\?d=([0-9-]+)" data-digest-open data-digest-date="([0-9-]+)"', main)
        self.assertEqual(openers, [(DATE, DATE), (DATE, DATE)])  # the Dashboard line sample and "Open the sample"
        self.assertNotIn('method="post"', main)
        self.assertNotIn('type="submit"', main)

    def test_js_opens_fills_and_closes_without_leaving_the_page(self):
        js = read_static("app.js")
        block = js.split('var digestDlg = document.querySelector("dialog[data-digest-dialog]");', 1)[1].split(
            "// ------------------------------------------------------------", 1)[0]
        self.assertIn('ev.target.closest("a[data-digest-open]")', block)
        self.assertIn("ev.preventDefault();", block)
        self.assertIn("!ev.metaKey && !ev.ctrlKey && !ev.shiftKey", block)  # a new tab still gets the page
        self.assertIn('u.searchParams.set("part", "1");', block)
        self.assertIn('if (digestDlg.hasAttribute("data-digest-static")) { showDigest(); return; }', block)  # /preview: no fetch
        self.assertIn("digestDlg.showModal()", block)
        self.assertIn('closest("[data-digest-close]")) { digestDlg.close();', block)
        self.assertIn("dOpener.focus({ preventScroll: true })", block)  # the page stays where it was
        self.assertIn(".catch(function () { location.href = link.href; })", block)

    def test_esc_closes_the_dialog_first_and_the_item_handler_stays_out(self):
        js = read_static("app.js")
        first = js.split('if (ev.key === "Escape") {', 1)[1].split("return;\n    }", 1)[0]
        self.assertIn('(document.querySelector("dialog[open]") || document).querySelector("details.menu[open], details.reveal[open]")',
                      first)  # a disclosure behind the dialog never eats the Esc that closes it
        item = js.split('if (ev.key !== "Escape"', 1)[1].split("\n  });", 1)[0]
        self.assertIn('if (document.querySelector("dialog[open]")', item)


class ManagerFeedback(Pages):
    def live_manager(self, st, running="", saved=None):
        import settings as cfg
        empty = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, empty)
        s = cfg.load(empty)[0]
        if saved:
            s["manager_model"] = saved
        _, regions = self.render(lambda: views.settings_view({"settings": s, "settings_error": "", "manager_status": st,
                                                               "manager_status_error": "", "manager_running_model": running}))
        return regions["manager"]

    def form(self, html, action, force=False):
        forms = re.findall(r'<form method="post" action="{}" class="confirm-box glass-float"([^>]*)>(.*?)</form>'.format(action), html, re.S)
        return next(attrs for attrs, body in forms if ('name="force" value="1"' in body) == force)

    def test_each_action_carries_its_optimistic_state(self):
        live = self.live_manager(status("running in tmux"), "claude-fable-5-2", saved="claude-opus-5-6")
        self.assertEqual(self.form(live, "/manager/stop"), ' data-optimistic="stopping" data-pending="Stopping…"')
        self.assertEqual(self.form(live, "/manager/stop", force=True), ' data-optimistic="stopping" data-pending="Stopping…"')
        self.assertEqual(self.form(live, "/manager/restart"), ' data-optimistic="restarting" data-pending="Restarting…"')
        start = self.live_manager(status("not running"))
        self.assertEqual(self.form(start, "/manager/start"), ' data-optimistic="starting" data-pending="Starting…"')
        stopping = self.live_manager(status("stopping"))
        self.assertEqual(self.form(stopping, "/manager/stop", force=True), ' data-optimistic="stopping" data-pending="Stopping…"')

    def test_the_state_row_and_its_buttons_are_the_live_region(self):
        live = self.live_manager(status("running in tmux"))
        self.assertIn('data-set-row="manager_state"', live)
        self.assertIn('<span class="mgr-state" data-manager-state="running in tmux">', live)
        self.assertIn('action="/manager/stop"', live)

    def test_a_refresh_brings_the_new_state_of_the_block(self):
        _, regions = self.render(lambda: self.server.settings_page({}))
        old = views.region_hash(regions["manager"])
        self.st = status("stopping", stopping_since=1)
        self.server._req.refresh, self.server._req.have = True, {"manager": old}
        try:
            views.collect_regions()
            doc = self.server.settings_page({})
        finally:
            self.server._req.refresh, self.server._req.have = False, {}
        self.assertIn('<div class="live" data-live="manager">', doc)
        self.assertIn('data-manager-state="stopping"', doc)
        self.assertNotIn("<main", doc)  # only what changed

    def test_js_shows_the_word_at_once_and_holds_it_until_the_state_changes(self):
        js = read_static("app.js")
        block = js.split('var MGR_KEY = "ow-mgr-pending"', 1)[1].split("// ------------------------------------------------------------", 1)[0]
        self.assertIn('MGR_FAST = { starting: "booting", stopping: "stopping", restarting: "stopping" }', block)  # fast refresh
        self.assertIn('st.setAttribute("data-manager-state", MGR_FAST[p.kind]);', block)
        self.assertIn('<span class="dot dot-waiting" aria-hidden="true"></span>', block)
        self.assertIn("if (reg.__server === undefined) reg.__server = reg.innerHTML;", block)  # an unchanged refresh keeps it
        self.assertIn("sessionStorage.setItem(MGR_KEY", block)  # across the post's redirect
        self.assertIn('st.getAttribute("data-manager-state") !== p.from) { mgrForget(); return; }', block)
        self.assertIn("refused ||", block)  # a refused post shows the real state
        self.assertIn('var refused = url.searchParams.has("err");', js.split('url.searchParams.delete("err")', 1)[0])
        swap = js.split("var swap = function (html) {", 1)[1].split("swap.held = held;", 1)[0]
        self.assertIn('if (key === "manager") mgrCheck();', swap)
        self.assertIn('[data-manager-state="booting"], [data-manager-state="stopping"]', js)  # liveTick's fast pace
        self.assertIn("pointer-events: none", css_rule(read_static("style.css"), ".is-pending-off"))


if __name__ == "__main__":
    unittest.main()
