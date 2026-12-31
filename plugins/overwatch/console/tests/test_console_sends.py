"""A line typed on a task page or the manager console survives a reload while the relay runs (about 13 s): the server
keeps each send and its state (sending, delivered, failed), the page embeds the sends of its session (data-sends), the
console's poll carries their states (X-Sends), and a send the server took is finished and recorded even when the page
that posted it went away mid-send.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import http.client
import importlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from urllib.parse import unquote, urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, HERE)
import views  # noqa: E402

from test_v6_images import LEDGER, PROJECTS  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        for name, text in (("projects.md", PROJECTS), ("ledger.md", LEDGER)):
            with open(os.path.join(self.dir, name), "w") as f:
                f.write(text)
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        self.release = threading.Event()
        self.release.set()
        self.started = threading.Event()
        self.fail = None
        self.sent = []

        def fake(path, body=None, timeout=60):
            if path == "/send":
                self.started.set()
                self.release.wait(10)
                if self.fail:
                    raise self.fail
                self.sent.append(body)
                return {"ok": True, "to": body["to"]}
            if path.startswith("/agents"):
                return {"sessions": []}
            if path.startswith("/stream"):
                return {"events": [], "last_activity": ""}
            if path.startswith("/facts"):
                return {"facts": {}}
            if path == "/repos":
                return {"repos": []}
            if path == "/capacity":
                return {"text": ""}
            if path.startswith("/prs"):
                return {"prs": {}}
            return {}
        self.server.bridge = fake
        self.server.bridge_cached = lambda path, timeout=60: fake(path)

    def tearDown(self):
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)


class Store(Base):
    def test_a_send_is_recorded_before_the_relay_and_marked_after(self):
        self.release.clear()
        t = threading.Thread(target=self.server.act_send_json, args=({"to": ["ow-a"], "text": ["hi there"], "sid": ["abc123def"]},))
        t.start()
        self.assertTrue(self.started.wait(5))
        (s,) = self.server.sends_for("ow-a")
        self.assertEqual((s["id"], s["text"], s["state"]), ("abc123def", "hi there", "sending"))  # held while the relay runs
        self.assertRegex(s["clock"], r"^\d\d:\d\d:\d\d$")
        self.release.set()
        t.join(5)
        self.assertEqual(self.server.sends_for("ow-a")[0]["state"], "delivered")
        self.assertEqual(self.server.sends_for("ow-b"), [])  # per session

    def test_a_failed_send_is_recorded_with_the_bridges_words_and_still_raises(self):
        self.fail = self.server.UserError("ow-a is not live", "not_live")
        with self.assertRaises(self.server.UserError):
            self.server.act_send_json({"to": ["ow-a"], "text": ["hi"], "sid": ["abc123def"]})
        (s,) = self.server.sends_for("ow-a")
        self.assertEqual((s["state"], s["error"]), ("failed", "ow-a is not live"))
        self.fail = self.server.BridgeDown("refused")
        with self.assertRaises(self.server.BridgeDown):
            self.server.act_send({"to": ["ow-a"], "text": ["again"]})  # the form without JavaScript is recorded too
        self.assertEqual([x["state"] for x in self.server.sends_for("ow-a")], ["failed", "failed"])

    def test_ids_age_and_size(self):
        self.server.act_send_json({"to": ["ow-a"], "text": ["x"], "sid": ['"><script>']})  # not an id: one is made
        (s,) = self.server.sends_for("ow-a")
        self.assertRegex(s["id"], r"^[0-9a-f]{16}$")
        self.assertEqual(self.server.sends_for("ow-a", now=time.time() + self.server.SENDS_KEEP + 1), [])  # old ones go
        for i in range(self.server.SENDS_MAX + 5):
            self.server.send_tracked("ow-b", "m{}".format(i), "id{:06d}".format(i))
        self.assertEqual(len(self.server.SENDS), self.server.SENDS_MAX)
        self.assertEqual(self.server.sends_for("ow-b")[-1]["text"], "m{}".format(self.server.SENDS_MAX + 4))
        s = self.server.sends_for("ow-b")[0]
        s["state"] = "changed"  # a copy: the page cannot change the store
        self.assertNotEqual(self.server.sends_for("ow-b")[0]["state"], "changed")


class Pages(Base):
    MANAGER = {"name": "overwatch", "sessionId": "e420e1b0-0000", "id": "e420e1b0", "kind": "interactive", "status": "busy",
               "state": "working", "startedAt": 1792900000000, "pid": str(os.getpid())}

    def test_the_manager_console_shows_its_held_send_after_a_reload(self):
        bridge = self.server.bridge

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": [self.MANAGER]}
            return bridge(path, body, timeout)
        self.server.bridge = fake
        self.server.bridge_cached = lambda path, timeout=60: fake(path)
        self.server.send_tracked("overwatch", "redeploy la ui", "k2abc34")
        self.server.send_tracked("ow-other", "not this one", "k3abc45")
        page = self.server.manager_page({})
        attr = re.search(r'data-sends="([^"]*)"', page).group(1)
        import html as h
        self.assertEqual([(x["id"], x["text"], x["state"]) for x in json.loads(h.unescape(attr))],
                         [("k2abc34", "redeploy la ui", "delivered")])


class Markup(unittest.TestCase):
    def test_the_console_embeds_its_sends(self):
        sends = [{"id": "abc123def", "to": "ow-a", "text": 'say "hi" <b>', "at": 1, "clock": "10:47:12", "state": "sending",
                  "error": ""}]
        ctx = {"selected": {"name": "ow-a", "status": "working", "live": True}, "stream": {"events": [], "last": ""},
               "sends": sends}
        html = views.console(ctx)
        attr = re.search(r'<div class="term-echoes" data-echoes data-sends="([^"]*)" aria-live="polite"></div>', html).group(1)
        import html as h
        self.assertEqual(json.loads(h.unescape(attr)), [{"id": "abc123def", "text": 'say "hi" <b>', "clock": "10:47:12",
                                                        "state": "sending", "error": ""}])
        self.assertNotIn("<b>", attr)  # escaped in the attribute


class OverHttp(Base):
    def setUp(self):
        super().setUp()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), self.server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def conn(self):
        return http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)

    def x_sends(self):
        c = self.conn()
        c.request("GET", "/stream?w=ow-a&n=50", headers={"Host": "127.0.0.1", "X-Requested-With": "stream"})
        r = c.getresponse()
        r.read()
        return json.loads(unquote(r.getheader("X-Sends")))

    def test_a_reload_mid_send_finds_the_send_and_its_outcome(self):
        self.release.clear()
        post = self.conn()
        post.request("POST", "/session/send.json", body=urlencode({"to": "ow-a", "text": "the 10:47 line", "sid": "k1abc23"}),
                     headers={"Host": "127.0.0.1", "Origin": "http://127.0.0.1:7316", "X-Requested-With": "send",
                              "Content-Type": "application/x-www-form-urlencoded"})
        self.assertTrue(self.started.wait(5))
        post.sock.close()  # the page reloads: the posting connection is gone before the answer
        self.assertEqual(self.x_sends(), [{"id": "k1abc23", "state": "sending", "error": ""}])  # the reloaded page sees it
        self.release.set()
        for _ in range(50):
            if self.x_sends()[0]["state"] != "sending":
                break
            time.sleep(0.1)
        self.assertEqual(self.x_sends(), [{"id": "k1abc23", "state": "delivered", "error": ""}])
        self.assertEqual(self.sent, [{"to": "ow-a", "text": "the 10:47 line"}])  # delivered once, never lost

    def test_no_sends_is_an_empty_list(self):
        self.assertEqual(self.x_sends(), [])


class Script(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            self.js = f.read()

    def test_the_page_restores_the_held_sends_and_follows_their_state(self):
        js = self.js
        self.assertIn('JSON.parse(echoBox.getAttribute("data-sends") || "[]")', js)
        self.assertIn("var x = makeEcho(s.text, s.state, s.clock, s.error, s.id);", js)
        self.assertIn("return !ts || ts.textContent < s.clock;", js)  # a log row from before the send is not its read
        self.assertIn('body.set("sid", x.sid);', js)
        self.assertIn('var sends = r.headers.get("X-Sends");', js)
        follow = js.split("var followSends = function (list) {")[1].split("    };")[0]
        self.assertIn('if (x.sid !== s.id || x.state !== "sending") return;', follow)
        self.assertIn('if (s.state === "delivered") moveEcho(x, "ok");', follow)
        self.assertIn('else if (s.state === "failed") moveEcho(x, "fail", s.error || "the send failed");', follow)


if __name__ == "__main__":
    unittest.main()
