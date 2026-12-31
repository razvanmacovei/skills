"""v6 images: the attachments field on inbox.md and answers.md lines, upload checks (type by magic bytes, size,
count), the confined image route, the task's screenshot gallery and region comments delivered to the live worker or
to the manager. Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import http.client
import importlib
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.parse import urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import data  # noqa: E402
import statefiles as sf  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 40
WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"\x00" * 30
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
GIF = b"GIF89a" + b"\x00" * 40
HOST = "/work/.claude/overwatch"

PROJECTS = """# Projects

## Active

- shot task | gallery | s | #repo overwatch-ui
- quiet task | no worker | s | #repo overwatch-ui

## Parked by the owner

## Done (move rows here, newest first)
"""
LEDGER = """# Ledger

## Manager

- session: overwatch, id e420e1b0

## Roster

| project | worker | status | journal |
| --- | --- | --- | --- |
| shot task | shot-task | active | journals/shot-task.md |
| quiet task | quiet-task | done | journals/quiet-task.md |
"""


class LineFormatTest(unittest.TestCase):
    def test_inbox_line_with_and_without_attachments(self):
        plain = "- 2026-10-23 10:00 | an idea | status: new"
        withf = "- 2026-10-23 10:01 | an idea | attachments: /h/attachments/2026-10-23/100100-1.png, /h/b.png | status: new"
        taken = withf + " | status: taken 10:05, task: x"
        got = data.inbox("\n".join([plain, withf, taken]))
        self.assertEqual([g["text"] for g in got], ["an idea"] * 3)
        self.assertEqual(got[0]["attachments"], [])
        self.assertEqual(got[1]["attachments"], ["/h/attachments/2026-10-23/100100-1.png", "/h/b.png"])
        self.assertTrue(got[1]["new"])
        self.assertEqual((got[2]["new"], got[2]["task"]), (False, "x"))

    def test_inbox_tracker_field_alone_and_after_attachments(self):
        lines = ["- 2026-10-23 10:00 | plain | status: new",
                 "- 2026-10-23 10:01 | with card | tracker: yes | status: new",
                 "- 2026-10-23 10:02 | both | attachments: /h/a.png | tracker: yes | status: new | status: taken 10:05, task: t"]
        got = data.inbox("\n".join(lines))
        self.assertEqual([(g["text"], g["tracker"], g["attachments"]) for g in got],
                         [("plain", False, []), ("with card", True, []), ("both", True, ["/h/a.png"])])
        self.assertEqual(got[2]["task"], "t")
        # the UI writes the field no more; an old line keeps parsing
        d = tempfile.mkdtemp()
        try:
            path = os.path.join(d, "inbox.md")
            line = sf.inbox_add(path, "make a card", ["/h/a.png"])
            self.assertTrue(line.endswith("| make a card | attachments: /h/a.png | status: new"), line)
            self.assertTrue(sf.inbox_edit(path, line, "make a card now").endswith("| make a card now | attachments: /h/a.png | status: new"))
            self.assertNotIn("tracker", open(path).read().split("## Lines")[0])
        finally:
            shutil.rmtree(d)

    def test_answer_lines_keep_parsing_and_take_the_field_and_kind_comment(self):
        old = "- 2026-10-22 23:25 | answer | overwatch ui v3 | da | re: queue 23:16 | status: pending | status: taken 23:31"
        att = "- 2026-10-23 10:02 | answer | t | look | re: - | attachments: /h/a.png | status: pending"
        com = "- 2026-10-23 10:03 | comment | t | too dark [screenshot comment] | re: - | attachments: /h/c.png, /h/f.png | status: pending"
        got = data.answers("\n".join([old, att, com]))
        self.assertEqual([g["kind"] for g in got], ["answer", "answer", "comment"])
        self.assertEqual(got[0]["attachments"], [])
        self.assertEqual((got[0]["re"], got[0]["status"], got[0]["pending"]), ("queue 23:16", "taken 23:31", False))
        self.assertEqual(got[1]["attachments"], ["/h/a.png"])
        self.assertEqual((got[1]["text"], got[1]["re"]), ("look", "-"))
        self.assertEqual(got[2]["attachments"], ["/h/c.png", "/h/f.png"])

    def test_writers_put_the_field_before_the_status_and_edits_keep_it(self):
        d = tempfile.mkdtemp()
        try:
            inbox, answers = os.path.join(d, "inbox.md"), os.path.join(d, "answers.md")
            line = sf.inbox_add(inbox, "see this", ["/h/a.png", "/h/b.png"])
            self.assertTrue(line.endswith("| see this | attachments: /h/a.png, /h/b.png | status: new"), line)
            new = sf.inbox_edit(inbox, line, "see this, changed")
            self.assertIn("| attachments: /h/a.png, /h/b.png | status: new", new)
            self.assertEqual(data.inbox(open(inbox).read())[0]["attachments"], ["/h/a.png", "/h/b.png"])
            self.assertTrue(sf.inbox_add(inbox, "no images").endswith("| no images | status: new"))
            a = sf.answers_add(answers, "answer", "t", "hi", "-", ["/h/a.png"])
            self.assertTrue(a.endswith("| hi | re: - | attachments: /h/a.png | status: pending"), a)
            a2 = sf.answers_edit(answers, a, "answer", "t", "hi again", "-")
            self.assertIn("| re: - | attachments: /h/a.png | status: pending", a2)
            self.assertIn("comment", open(answers).read().split("## Lines")[0])  # the header documents the kind
            self.assertIn("attachments:", open(inbox).read().split("## Lines")[0])
        finally:
            shutil.rmtree(d)


class AttachmentCheckTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_type_comes_from_the_magic_bytes(self):
        self.assertEqual([sf.image_kind(b) for b in (PNG, JPG, WEBP, SVG, GIF, b"")], ["png", "jpg", "webp", "", "", ""])

    def test_save_refuses_other_types_empty_and_oversized(self):
        for body in (SVG, GIF, b"", b"<html>" + b"x" * 30):
            with self.assertRaises(sf.StateError):
                sf.save_attachment(self.dir, body)
        with self.assertRaises(sf.StateError):
            sf.save_attachment(self.dir, PNG + b"\x00" * sf.MAX_IMAGE)
        name = sf.save_attachment(self.dir, JPG)
        self.assertRegex(name, r"^\d{4}-\d{2}-\d{2}/\d{6}-1\.jpg$")  # the extension follows the bytes
        self.assertRegex(sf.save_attachment(self.dir, JPG), r"-[12]\.jpg$")

    def test_check_limits_count_names_and_content(self):
        names = [sf.save_attachment(self.dir, PNG) for _ in range(7)]
        got = sf.check_attachments(self.dir, names[:6], HOST)
        self.assertEqual(len(got), 6)
        self.assertTrue(all(p.startswith(HOST + "/attachments/") for p in got))
        with self.assertRaises(sf.StateError):
            sf.check_attachments(self.dir, names, HOST)  # 7 > 6
        for bad in ("../projects.md", "2026-10-23/x.png", "/etc/passwd", "2026-10-23/100000-1.svg"):
            with self.assertRaises(sf.StateError):
                sf.check_attachments(self.dir, [bad], HOST)
        with self.assertRaises(sf.StateError):
            sf.check_attachments(self.dir, ["2026-10-23/235959-9.png"], HOST)  # does not exist
        renamed = names[0].rsplit(".", 1)[0] + "9.png"
        with open(os.path.join(self.dir, "attachments", renamed), "wb") as f:
            f.write(SVG)
        with self.assertRaises(sf.StateError):
            sf.check_attachments(self.dir, [renamed], HOST)  # a .png name with SVG bytes
        self.assertEqual(sf.check_attachments(self.dir, ["", " "], HOST), [])


class GalleryTest(unittest.TestCase):
    FILES = {
        "journals/shots-overwatch-ui/v5": ["a-light.png", "a-dark.png", "notes.txt"],
        "journals/shots-overwatch-ui/console-top": ["b.png", "c.png"],
        "journals/shots-overwatch-ui": [],
        "journals/shots-ops": ["x.png", "y.webp"],
        "journals/shots-shared": ["one.png", "two.png"],
        "attachments/2026-10-23": ["101010-1.png"],
    }

    def list_images(self, rel):
        return sorted(n for n in self.FILES.get(rel, []) if n.endswith(data.IMAGE_EXT))

    def test_folders_files_and_order(self):
        text = """screens in journals/shots-overwatch-ui/v5/ (24 files)
console: shots-overwatch-ui/console-top/c.png / -dark.png
ops: journals/shots-ops/
one shared: journals/shots-shared/two.png and a missing journals/shots-shared/nope.png
scripts: shots-overwatch-ui/proof.sh, shots-overwatch-ui/
crop attachments/2026-10-23/101010-1.png and gone attachments/2026-10-23/111111-1.png"""
        got = data.gallery([text], self.list_images)
        self.assertEqual(got, [
            "journals/shots-overwatch-ui/v5/a-dark.png", "journals/shots-overwatch-ui/v5/a-light.png",
            "journals/shots-overwatch-ui/console-top/c.png", "journals/shots-overwatch-ui/console-top/b.png",
            "journals/shots-ops/x.png", "journals/shots-ops/y.webp",
            "journals/shots-shared/two.png",
            "attachments/2026-10-23/101010-1.png"])

    def test_nothing_named_nothing_shown_and_the_cap(self):
        self.assertEqual(data.gallery(["no screenshots here", ""], self.list_images), [])
        many = {"journals/shots-big/run": ["{:03d}.png".format(i) for i in range(80)]}
        got = data.gallery(["journals/shots-big/run/"], lambda rel: many.get(rel, []))
        self.assertEqual(len(got), data.GALLERY_MAX)


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        for d in ("journals/shots-ui/run", "prompts", "outside"):
            os.makedirs(os.path.join(self.dir, d))
        files = {"projects.md": PROJECTS, "ledger.md": LEDGER,
                 "journals/shot-task.md": "# j\nupdated: 2026-10-23 10:00\nshots in journals/shots-ui/run/\n",
                 "journals/quiet-task.md": "# j\nshots journals/shots-ui/run/a.png\n"}
        for name, text in files.items():
            with open(os.path.join(self.dir, name), "w") as f:
                f.write(text)
        for name, body in (("journals/shots-ui/run/a.png", PNG), ("journals/shots-ui/run/evil.png", SVG),
                           ("journals/shots-ui/run/logo.svg", SVG), ("journals/top.png", PNG), ("outside/x.png", PNG)):
            with open(os.path.join(self.dir, name), "wb") as f:
                f.write(body)
        os.symlink(os.path.join(self.dir, "outside"), os.path.join(self.dir, "journals", "shots-link"))
        os.environ["OW_STATE"] = self.dir
        os.environ["OW_STATE_HOST"] = HOST
        import server
        self.server = importlib.reload(server)
        self.server.Handler.log_message = lambda *a: None
        self.sent = []
        self.live = [{"name": "shot-task", "id": "aaaa1111", "sessionId": "aaaa1111-0", "kind": "background",
                      "status": "busy", "startedAt": 1, "cwd": "/work/overwatch-ui"}]

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": self.live}
            if path == "/send":
                self.sent.append(body)
                return {"ok": True, "to": body["to"]}
            if path == "/repos":
                return {"repos": []}
            if path == "/capacity":
                return {"text": ""}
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
        os.environ.pop("OW_STATE_HOST", None)

    def req(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        h = {"Host": "127.0.0.1", "Origin": "http://127.0.0.1:7316"}
        h.update(headers or {})
        conn.request(method, path, body=body, headers=h)
        res = conn.getresponse()
        out = (res.status, res.getheader("Content-Type", ""), res.read(), res.getheader("Location", ""))
        conn.close()
        return out

    def upload(self, body, headers=None):
        st, ct, raw, _ = self.req("POST", "/attach", body, dict({"X-OW-Upload": "1"}, **(headers or {})))
        return st, json.loads(raw)

    def form(self, path, fields):
        return self.req("POST", path, urlencode(fields), {"Content-Type": "application/x-www-form-urlencoded"})

    def test_upload_checks_header_type_and_size(self):
        st, j = self.upload(PNG)
        self.assertEqual(st, 200)
        self.assertTrue(j["path"].startswith(HOST + "/attachments/"))  # the manager reads host paths
        self.assertNotIn("/state", j["path"])
        self.assertTrue(os.path.isfile(os.path.join(self.dir, "attachments", j["name"])))
        self.assertEqual(self.req("POST", "/attach", PNG)[0], 400)  # a plain form post cannot upload
        st, j = self.upload(SVG)
        self.assertEqual(st, 400)
        self.assertIn("PNG, JPEG and WebP", j["error"])
        # refused on the declared length, before the body is read
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        conn.putrequest("POST", "/attach", skip_host=True)
        for k, v in (("Host", "127.0.0.1"), ("Origin", "http://127.0.0.1:7316"), ("X-OW-Upload", "1"),
                     ("Content-Length", str(sf.MAX_IMAGE + 1))):
            conn.putheader(k, v)
        conn.endheaders()
        res = conn.getresponse()
        self.assertEqual((res.status, json.loads(res.read())["error"]), (413, "an image may be 10 MB at most"))
        conn.close()
        self.assertEqual(self.upload(PNG + b"\x00" * (sf.MAX_IMAGE - len(PNG)))[0], 200)  # exactly 10 MB is fine
        st, _, _, _ = self.req("POST", "/attach", PNG, {"X-OW-Upload": "1", "Origin": "http://evil.example"})
        self.assertEqual(st, 403)

    def test_image_route_is_confined_and_typed_by_bytes(self):
        name = self.upload(WEBP)[1]["name"]
        ok = {"journals/shots-ui/run/a.png": "image/png", "attachments/" + name: "image/webp"}
        for rel, ctype in ok.items():
            st, ct, body, _ = self.req("GET", "/img?" + urlencode({"f": rel}))
            self.assertEqual((st, ct), (200, ctype), rel)
        for rel in ("journals/shots-ui/run/evil.png", "journals/shots-ui/run/logo.svg", "journals/top.png",
                    "journals/shots-link/x.png", "journals/shots-ui/../../outside/x.png", "outside/x.png",
                    "projects.md", "/etc/hosts", "journals/shots-ui/run/.hidden.png", ""):
            self.assertEqual(self.req("GET", "/img?" + urlencode({"f": rel}))[0], 404, rel)

    def test_messages_carry_checked_host_paths(self):
        names = [self.upload(PNG)[1]["name"] for _ in range(2)]
        st, _, _, loc = self.form("/inbox/save", {"text": "look at these", "attachments": ",".join(names), "back": "/"})
        self.assertEqual(st, 303)
        self.assertIn("ok=", loc)
        line = [l for l in open(os.path.join(self.dir, "inbox.md")).read().split("\n") if l.startswith("- 20")][0]
        self.assertIn("| attachments: {0}/attachments/{1}, {0}/attachments/{2} | status: new".format(HOST, *names), line)
        self.form("/inbox/save", {"text": "card please", "tracker": "yes", "back": "/"})  # a stray tracker field changes nothing
        self.form("/inbox/save", {"text": "no card", "back": "/"})
        jl = [l for l in open(os.path.join(self.dir, "inbox.md")).read().split("\n") if l.startswith("- 20")]
        self.assertTrue(jl[1].endswith("| card please | status: new"), jl[1])
        self.assertTrue(jl[2].endswith("| no card | status: new"), jl[2])
        self.assertNotIn('name="tracker"', self.server.dashboard_page({}))
        st, _, _, loc = self.form("/answers/save", {"kind": "answer", "task": "shot task", "ref": "-", "text": "see",
                                                    "attachments": names[0], "back": "/task/shot-task"})
        self.assertIn("ok=", loc)
        self.assertIn("| re: - | attachments: {}/attachments/{} | status: pending".format(HOST, names[0]),
                      open(os.path.join(self.dir, "answers.md")).read())
        for bad in ([names[0]] * 7, ["../ledger.md"], ["2026-01-01/000000-1.png"]):
            st, _, _, loc = self.form("/inbox/save", {"text": "x", "attachments": ",".join(bad), "back": "/"})
            self.assertIn("err=", loc, bad)
        self.assertEqual(len([l for l in open(os.path.join(self.dir, "inbox.md")) if l.startswith("- 20")]), 3)  # the three sent above, no refused one

    def comment(self, task):
        crop = self.upload(PNG)[1]["name"]
        st, ct, raw, _ = self.form("/comment", {"task": task, "image": "journals/shots-ui/run/a.png", "rect": "10,20,300,120",
                                                "size": "2880,1800", "crop": crop, "text": "this label is cut"})
        return st, json.loads(raw), crop

    def test_comment_goes_to_the_live_worker(self):
        st, j, crop = self.comment("shot task")
        self.assertEqual((st, j["to"]), (200, "worker shot-task"))
        self.assertEqual(len(self.sent), 1)
        msg = self.sent[0]
        self.assertEqual(msg["to"], "shot-task")
        for part in ("this label is cut", HOST + "/journals/shots-ui/run/a.png", "(2880x1800 px)",
                     "x=10, y=20, width=300, height=120", HOST + "/attachments/" + crop):
            self.assertIn(part, msg["text"])
        self.assertFalse(os.path.exists(os.path.join(self.dir, "answers.md")))  # not also to the manager
        side = json.load(open(os.path.join(self.dir, "attachments", crop.rsplit(".", 1)[0] + ".json")))
        self.assertEqual((side["image"], side["rect"], side["to"]), ("journals/shots-ui/run/a.png", [10, 20, 300, 120], "worker shot-task"))
        html = self.server.task_page({}, "shot-task")
        self.assertIn('data-shot="journals/shots-ui/run/a.png"', html)
        self.assertIn("this label is cut", html)
        self.assertIn("to worker shot-task", html)

    def test_comment_without_a_worker_is_an_answers_line(self):
        st, j, crop = self.comment("quiet task")
        self.assertEqual((st, j["to"]), (200, "manager"))
        self.assertEqual(self.sent, [])
        got = data.answers(open(os.path.join(self.dir, "answers.md")).read())
        self.assertEqual(len(got), 1)
        a = got[0]
        self.assertEqual((a["kind"], a["task"], a["re"], a["pending"]), ("comment", "quiet task", "-", True))
        self.assertIn("this label is cut", a["text"])
        self.assertIn("region x=10 y=20 w=300 h=120 of {}/journals/shots-ui/run/a.png".format(HOST), a["text"])
        self.assertEqual(a["attachments"], [HOST + "/attachments/" + crop, HOST + "/journals/shots-ui/run/a.png"])
        # visible in the UI: the task page's timeline shows it as "you commented", and the image lists it
        html = self.server.task_page({}, "quiet-task")
        self.assertIn('<span class="ev-label">comment · by the owner</span>', html.split('data-live="timeline"')[1])
        self.assertIn("to manager", html)

    def test_comment_refusals(self):
        crop = self.upload(PNG)[1]["name"]
        base = {"task": "quiet task", "image": "journals/shots-ui/run/a.png", "rect": "1,2,3,4", "size": "10,10",
                "crop": crop, "text": "x"}
        for change in ({"text": " "}, {"image": "projects.md"}, {"image": "journals/shots-ui/run/logo.svg"},
                       {"crop": "../projects.md"}, {"rect": "1,2,3"}, {"rect": "a,b,c,d"}, {"task": "nope"}):
            st, _, raw, _ = self.form("/comment", dict(base, **change))
            self.assertEqual(st, 400, change)
            self.assertIn("error", json.loads(raw))
        self.assertEqual(self.sent, [])

    def test_point_comment_message(self):
        c = {"text": "here", "image": "journals/shots-ui/run/a.png", "rect": [5, 6, 0, 0], "size": [100, 50],
             "crop": "attachments/2026-10-23/101010-1.png"}
        self.assertIn("Region: point x=5, y=6", self.server.comment_message(c, HOST))
        self.assertIn("point 5,6 of " + HOST, self.server.comment_line_text(c, HOST))


if __name__ == "__main__":
    unittest.main()
