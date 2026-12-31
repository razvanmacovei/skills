"""Tests for the favicon (head links on every page, icon routes served as images) and the PR chips (the state as a
word in GitHub's colours: open green, merged purple, closed red, draft grey).
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import http.client
import importlib
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import views  # noqa: E402

APP = os.path.join(HERE, "..", "app")


def read(*parts):
    with open(os.path.join(APP, *parts)) as f:
        return f.read()


class FaviconTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, "projects.md"), "w") as f:
            f.write("# Projects\n\n## Active\n\n## Parked by the owner\n\n## Done (move rows here, newest first)\n")
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        self.server.Handler.log_message = lambda *a: None
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), self.server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def get(self, path):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=5)
        conn.request("GET", path, headers={"Host": "127.0.0.1"})
        res = conn.getresponse()
        body = res.read()
        conn.close()
        return res.status, res.getheader("Content-Type", ""), body

    def test_head_links_the_favicon_and_the_icon_routes_return_images(self):
        head = views.page("Tasks", "", "/tasks").split("</head>")[0]
        self.assertIn('<link rel="icon" href="/static/favicon.svg?v=7" type="image/svg+xml">', head)
        self.assertIn('<link rel="icon" href="/static/favicon-32.png?v=7" type="image/png" sizes="32x32">', head)
        self.assertIn('<link rel="apple-touch-icon" href="/static/apple-touch-icon.png?v=7">', head)
        for path, ctype, magic in (("/static/favicon.svg", "image/svg+xml", b"<svg"),
                                   ("/static/favicon-32.png", "image/png", b"\x89PNG"),
                                   ("/static/apple-touch-icon.png", "image/png", b"\x89PNG"),
                                   ("/favicon.ico", "image/png", b"\x89PNG"),
                                   ("/apple-touch-icon.png", "image/png", b"\x89PNG")):
            status, got, body = self.get(path)
            self.assertEqual((status, got), (200, ctype), path)
            self.assertTrue(body.startswith(magic), path)
        # the 404 page goes through the same head
        status, _, body = self.get("/no-such-page")
        self.assertEqual(status, 404)
        self.assertIn(b'href="/static/favicon.svg?v=7"', body)
        self.assertEqual(self.get("/static/style.css")[1], "text/css; charset=utf-8")


class PrChipTest(unittest.TestCase):
    def chip(self, **kw):
        p = {"repo": "shop-ui", "n": 2006, "url": "https://github.com/example/shop-ui/pull/2006",
             "title": "fix(gateway-create): preselect default options"}
        p.update(kw)
        return views.pr_chip(p)

    def assert_chip(self, html, word):
        self.assertIn('class="prc prc-{}"'.format(word), html)
        self.assertIn('<span class="prc-word">{}</span>'.format(word), html)
        self.assertEqual(re.sub(r"<[^>]+>", "", html), "shop-ui#2006 " + word)
        self.assertIn('title="{} · fix(gateway-create)'.format(word), html)

    def test_open_is_green_with_the_word(self):
        self.assert_chip(self.chip(state="open", draft=False), "open")

    def test_merged_is_purple_with_the_word(self):
        self.assert_chip(self.chip(state="merged", draft=False), "merged")

    def test_closed_is_red_with_the_word(self):
        self.assert_chip(self.chip(state="closed", draft=False), "closed")

    def test_draft_is_grey_with_the_word(self):
        self.assert_chip(self.chip(state="open", draft=True), "draft")
        # draft only describes an open PR; a merged draft flag (gh keeps it) still reads merged
        self.assert_chip(self.chip(state="merged", draft=True), "merged")
        # no gh answer: no draft key, the hint state stands
        self.assert_chip(self.chip(state="open"), "open")

    def test_each_state_class_has_githubs_colour_in_light_and_dark(self):
        css = read("static", "style.css")
        dark = css.split('html[data-theme="dark"] {', 1)[1].split("}", 1)[0]
        light = css.split(":root {", 1)[1].split("}", 1)[0]
        for state, lhex, dhex in (("open", "#1a7f37", "#3fb950"), ("merged", "#8250df", "#a371f7"),
                                  ("closed", "#d1242f", "#f85149"), ("draft", "#59636e", "#9198a1")):
            self.assertRegex(light, r"--pr-{}: {};".format(state, lhex))
            self.assertRegex(dark, r"--pr-{}: {};".format(state, dhex))
            self.assertIn(".prc-{0} {{ --pr: var(--pr-{0}); }}".format(state), css)
        self.assertRegex(css, r'\.prc\[class\*="prc-"\] \{ color: var\(--pr\);')

    def test_task_page_list_does_not_repeat_the_word(self):
        # the chip carries the word now; the task page's PR list no longer adds a trailing state span
        src = read("views.py")
        self.assertNotIn('class="pr-state', src)


if __name__ == "__main__":
    unittest.main()
