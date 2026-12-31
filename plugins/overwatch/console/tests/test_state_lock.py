"""The state files are shared with the manager, which edits them from another process: every UI write takes the
mkdir lock beside the file (<dir>/.<name>.lock, the protocol of the skill's ledger.py and state-edit.sh), compares
(mtime, size, inode) before the atomic replace and redoes the edit on the fresh text when the file changed, so a
manager write that lands between the UI's read and its replace is never lost. A lock held too long or a file that
keeps changing refuses with a clear sentence and writes nothing; the page shows it inline and keeps what was typed.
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
import time
import unittest
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import statefiles as sf  # noqa: E402

PROJECTS = """# Projects

## Active

- running task | a worker runs it | s | #repo overwatch-ui
- stuck task | waits on the owner | s | #repo overwatch-ui #blocked which gateway to use

## Parked by the owner

## Done (move rows here, newest first)

- 2026-10-23 plain task | done | s | #repo overwatch-ui
"""
DECISIONS = """# Decisions

## Answers
- 2026-10-21 | ALL | answer one
"""
LEDGER = """# Ledger

## Manager

- session: overwatch, id e420e1b0
"""
MANAGER_LINE = "- 2026-10-25 03:30 | answer | ALL | written by the manager meanwhile | re: - | status: pending"


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def hold(path):
    """Take the file's lock as the manager would: a fresh lock dir, stamped with this process's clock (under a faked
    clock the file system's own time would make it look stale and the writer would take it over)."""
    lock = sf.lock_path(path)
    os.mkdir(lock)
    now = time.time()
    os.utime(lock, (now, now))
    return lock


def manager_append(line):
    """What the manager's shell append does between the UI's read and its replace (no lock)."""
    def hook(path):
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    return hook


class LockedWriteTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.answers = os.path.join(self.dir, "answers.md")
        self.inbox = os.path.join(self.dir, "inbox.md")
        self.projects = os.path.join(self.dir, "projects.md")
        self.decisions = os.path.join(self.dir, "decisions.md")
        write(self.projects, PROJECTS)
        write(self.decisions, DECISIONS)
        self.wait = sf.LOCK_WAIT
        sf.LOCK_WAIT = 0.3

    def tearDown(self):
        sf.LOCK_WAIT, sf.TEST_BEFORE_REPLACE = self.wait, None
        shutil.rmtree(self.dir)

    def no_lock_left(self, path):
        self.assertFalse(os.path.exists(sf.lock_path(path)), "the lock dir must be released")

    def test_the_lock_sits_beside_the_file(self):
        self.assertEqual(sf.lock_path("/state/inbox.md"), "/state/.inbox.md.lock")

    def test_a_manager_append_between_read_and_replace_survives_an_append(self):
        sf.answers_add(self.answers, "answer", "ALL", "first", "-")
        sf.TEST_BEFORE_REPLACE = manager_append(MANAGER_LINE)
        line = sf.answers_add(self.answers, "answer", "ALL", "second from the UI", "-")
        text = read(self.answers)
        self.assertIn(MANAGER_LINE, text)
        self.assertIn(line, text)
        self.assertLess(text.index(MANAGER_LINE), text.index(line), "the UI line is redone on top of the new text")
        self.assertIsNone(sf.TEST_BEFORE_REPLACE, "the hook ran")
        self.no_lock_left(self.answers)

    def test_a_manager_append_between_read_and_replace_survives_an_edit(self):
        old = sf.inbox_add(self.inbox, "an idea")
        sf.TEST_BEFORE_REPLACE = manager_append("- 2026-10-25 03:31 | the manager's own idea | status: new")
        new = sf.inbox_edit(self.inbox, old, "the idea, changed")
        lines = sf.read_lines(self.inbox)
        self.assertIn(new, lines)
        self.assertNotIn(old, lines)
        self.assertIn("- 2026-10-25 03:31 | the manager's own idea | status: new", lines)

    def test_a_manager_move_between_read_and_replace_survives_a_projects_move(self):
        def manager_edit(path):  # the manager adds a row meanwhile (a full rewrite, a new inode)
            text = read(path).replace("## Parked by the owner\n", "## Parked by the owner\n\n- manager row | g | s |\n")
            tmp = path + ".mgr"
            write(tmp, text)
            os.replace(tmp, path)
        sf.TEST_BEFORE_REPLACE = manager_edit
        sf.projects_move(self.projects, "active", "- running task | a worker runs it | s | #repo overwatch-ui", "parked")
        p = sf.parse_projects(sf.read_lines(self.projects))
        self.assertIn("- manager row | g | s |", p["parked"]["rows"])
        self.assertIn("- running task | a worker runs it | s | #repo overwatch-ui", p["parked"]["rows"])
        self.assertNotIn("- running task | a worker runs it | s | #repo overwatch-ui", p["active"]["rows"])

    def test_a_manager_append_between_read_and_replace_survives_a_decision(self):
        sf.TEST_BEFORE_REPLACE = manager_append("- 2026-10-25 | ALL | the manager's decision")
        entry = sf.decisions_append(self.decisions, "ALL", "the UI's decision")
        lines = sf.read_lines(self.decisions)
        self.assertIn(entry, lines)
        self.assertIn("- 2026-10-25 | ALL | the manager's decision", lines)

    def test_an_edit_whose_line_the_manager_took_meanwhile_is_refused_not_overwritten(self):
        old = sf.answers_add(self.answers, "answer", "ALL", "pending one", "-")

        def manager_takes(path):
            write(path, read(path).replace(old, old + " | status: taken 03:32"))
        sf.TEST_BEFORE_REPLACE = manager_takes
        with self.assertRaises(sf.StateError):
            sf.answers_edit(self.answers, old, "answer", "ALL", "changed", "-")
        self.assertIn(old + " | status: taken 03:32", read(self.answers))

    def test_a_file_that_keeps_changing_is_refused_and_the_other_writes_are_kept(self):
        sf.inbox_add(self.inbox, "an idea")
        n = []

        def keeps_changing(path):
            n.append(1)
            with open(path, "a", encoding="utf-8") as f:
                f.write("- manager line {}\n".format(len(n)))
            sf.TEST_BEFORE_REPLACE = keeps_changing  # arm it again for the next attempt
        sf.TEST_BEFORE_REPLACE = keeps_changing
        with self.assertRaises(sf.StateBusy) as cm:
            sf.inbox_add(self.inbox, "never written")
        self.assertIn("kept changing", str(cm.exception))
        self.assertEqual(len(n), sf.ATTEMPTS)
        text = read(self.inbox)
        self.assertNotIn("never written", text)
        for i in range(1, sf.ATTEMPTS + 1):
            self.assertIn("- manager line {}".format(i), text)
        self.no_lock_left(self.inbox)

    def test_a_held_lock_refuses_with_a_clear_error_and_writes_nothing(self):
        sf.inbox_add(self.inbox, "an idea")
        before = read(self.inbox)
        hold(self.inbox)  # the manager's state-append.sh holds it
        t0 = time.time()
        with self.assertRaises(sf.StateBusy) as cm:
            sf.inbox_add(self.inbox, "while locked")
        self.assertLess(time.time() - t0, 2)
        self.assertIn("inbox.md is being written by the manager", str(cm.exception))
        self.assertIn("your text is still here", str(cm.exception))
        self.assertEqual(read(self.inbox), before)
        self.assertTrue(os.path.isdir(sf.lock_path(self.inbox)), "never removes a lock it did not take")

    def test_every_writer_takes_the_lock(self):
        line = sf.answers_add(self.answers, "answer", "ALL", "pending one", "-")
        idea = sf.inbox_add(self.inbox, "an idea")
        row = "- running task | a worker runs it | s | #repo overwatch-ui"
        writers = [
            (self.answers, lambda: sf.answers_add(self.answers, "answer", "ALL", "x", "-")),
            (self.answers, lambda: sf.answers_edit(self.answers, line, "answer", "ALL", "y", "-")),
            (self.answers, lambda: sf.answers_withdraw(self.answers, line)),
            (self.inbox, lambda: sf.inbox_add(self.inbox, "x")),
            (self.inbox, lambda: sf.inbox_edit(self.inbox, idea, "y")),
            (self.inbox, lambda: sf.inbox_withdraw(self.inbox, idea)),
            (self.decisions, lambda: sf.decisions_append(self.decisions, "ALL", "x")),
            (self.projects, lambda: sf.projects_add(self.projects, "active", "- new | g | s |")),
            (self.projects, lambda: sf.projects_move(self.projects, "active", row, "parked")),
            (self.projects, lambda: sf.projects_flag(self.projects, "active", row, "note")),
            (self.projects, lambda: sf.projects_delete(self.projects, "active", row)),
        ]
        for path, fn in writers:
            before = read(path)
            hold(path)
            try:
                with self.assertRaises(sf.StateBusy):
                    fn()
            finally:
                os.rmdir(sf.lock_path(path))
            self.assertEqual(read(path), before)

    def test_a_stale_lock_is_taken_over(self):
        sf.inbox_add(self.inbox, "an idea")
        lock = hold(self.inbox)
        old = time.time() - sf.LOCK_STALE - 5
        os.utime(lock, (old, old))  # a writer that crashed holding it
        line = sf.inbox_add(self.inbox, "after the crash")
        self.assertIn(line, sf.read_lines(self.inbox))
        self.no_lock_left(self.inbox)

    def test_a_lock_released_meanwhile_lets_the_write_through(self):
        sf.inbox_add(self.inbox, "an idea")
        lock = hold(self.inbox)
        threading.Timer(0.1, os.rmdir, (lock,)).start()
        line = sf.inbox_add(self.inbox, "after the wait")
        self.assertIn(line, sf.read_lines(self.inbox))

    def test_the_settle_waits_after_the_lock_and_before_the_change_check(self):
        """In the container a Mac write shows 5 to 16 ms late (virtiofs): the write waits SETTLE before its read and
        again before its (mtime, size, inode) check."""
        sf.inbox_add(self.inbox, "an idea")
        settle, sf.SETTLE = sf.SETTLE, 0.15
        try:
            t0 = time.time()
            sf.inbox_add(self.inbox, "settled")
            self.assertGreaterEqual(time.time() - t0, 0.3)
        finally:
            sf.SETTLE = settle

    def test_the_container_sets_the_settle(self):
        with open(os.path.join(HERE, "..", "Dockerfile")) as f:
            self.assertIn("ENV OW_STATE_SETTLE=0.1\n", f.read())

    def test_a_missing_file_is_created_from_its_header_under_the_lock(self):
        line = sf.answers_add(self.answers, "answer", "ALL", "first", "-")
        text = read(self.answers)
        self.assertTrue(text.startswith("# Answers"))
        self.assertTrue(text.endswith(line + "\n"))
        self.assertEqual(os.stat(self.answers).st_mode & 0o777, 0o644)


class RefusedPostKeepsTextTest(unittest.TestCase):
    """A post refused by the lock comes back to its page with the reason inline and the typed text in its form."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        for name, text in {"projects.md": PROJECTS, "ledger.md": LEDGER, "decisions.md": DECISIONS}.items():
            write(os.path.join(self.dir, name), text)
        os.environ["OW_STATE"] = self.dir
        self.wait = sf.LOCK_WAIT
        sf.LOCK_WAIT = 0.2
        import server
        self.server = importlib.reload(server)
        self.server.Handler.log_message = lambda *a: None

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": []}
            if path == "/repos":
                return {"repos": []}
            if path == "/capacity":
                return {"text": ""}
            if path.startswith("/facts"):
                return {"facts": {}}
            if path.startswith("/stream"):
                return {"events": []}
            if path == "/manager/status":
                return {"state": "not running", "tmux_session": "overwatch-manager", "strays": []}
            return {"ok": True}
        self.server.bridge = fake
        self.server.bridge_cached = lambda path, timeout=60: fake(path)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), self.server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        sf.LOCK_WAIT = self.wait
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def req(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        h = {"Host": "127.0.0.1", "Origin": "http://127.0.0.1:7316", "Content-Type": "application/x-www-form-urlencoded"}
        h.update(headers or {})
        conn.request(method, path, body=body, headers=h)
        res = conn.getresponse()
        out = res.status, res.read().decode(), res.getheader("Location", "")
        conn.close()
        return out

    def refused(self, path, fields, locked):
        """Post with the file's lock held: a 303 back with err= (never a 500); returns the page it lands on."""
        before = read(locked) if os.path.exists(locked) else None
        hold(locked)
        try:
            st, _, loc = self.req("POST", path, urlencode(fields))
        finally:
            os.rmdir(sf.lock_path(locked))
        self.assertEqual(st, 303)
        q = parse_qs(urlparse(loc).query)
        self.assertIn("is being written by the manager", q["err"][0])
        self.assertEqual(read(locked) if os.path.exists(locked) else None, before, "nothing written")
        st, body, _ = self.req("GET", loc)
        self.assertEqual(st, 200)
        self.assertIn('<div class="notice glass" role="alert">', body)
        self.assertIn("being written by the manager", body)
        self.landed = loc
        return body

    def test_an_inline_answer_keeps_its_text(self):
        # a blocked row is answered on its task page (the Dashboard lists only the manager's questions)
        body = self.refused("/answers/save", {"kind": "answer", "task": "stuck task", "ref": "blocked stuck task",
                                              "text": "use gateway ow-typed-answer", "back": "/task/stuck-task"},
                            os.path.join(self.dir, "answers.md"))
        self.assertIn('placeholder="Answer">use gateway ow-typed-answer</textarea>', body)

    def test_an_idea_edit_keeps_its_text_and_stays_open(self):
        inbox = os.path.join(self.dir, "inbox.md")
        old = sf.inbox_add(inbox, "the first words")
        body = self.refused("/inbox/save", {"old": old, "text": "the changed words", "back": "/"}, inbox)
        self.assertIn('<details class="reveal idea-edit" open>', body)
        self.assertIn('required>the changed words</textarea>', body)

    def test_a_new_idea_without_javascript_keeps_its_text(self):
        inbox = os.path.join(self.dir, "inbox.md")
        sf.inbox_add(inbox, "an older idea")
        body = self.refused("/inbox/save", {"text": "a brand new idea", "back": "/"}, inbox)
        self.assertIn("data-submit-enter>a brand new idea</textarea>", body)

    def test_the_write_dialog_reopens_with_its_text(self):
        slug = self.server.views.task_href("running task")
        body = self.refused("/answers/save", {"kind": "answer", "task": "running task", "ref": "-", "form": "compose",
                                              "text": "please rebase first", "back": slug},
                            os.path.join(self.dir, "answers.md"))
        self.assertIn('data-compose aria-labelledby="compose-h" open>', body)
        self.assertIn("data-autogrow>please rebase first </textarea>", body)
        # the page's notice sits behind the modal dialog: the reason shows inside it too
        dialog = body[body.index('id="compose"'):body.index("</dialog>", body.index('id="compose"'))]
        self.assertIn('<p class="attach-err" data-attach-err role="alert">', dialog)
        self.assertIn("is being written by the manager", dialog)

    def test_a_decision_keeps_its_text(self):
        body = self.refused("/decisions/add", {"kind": "answer", "task": "stuck task", "project": "stuck task",
                                               "ref": "blocked stuck task", "text": "decided: ow-typed",
                                               "back": "/task/stuck-task"},
                            os.path.join(self.dir, "decisions.md"))
        self.assertIn('placeholder="Answer">decided: ow-typed</textarea>', body)

    def address_after_load(self, loc):
        """The address app.js leaves after the page loads: ok= and err= dropped, keep= and keepk= kept."""
        u = urlparse(loc)
        q = [(k, v) for k, vs in parse_qs(u.query).items() for v in vs if k not in ("ok", "err")]
        return u.path + ("?" + urlencode(q) if q else "")

    def refreshed_regions(self, addr, have):
        st, body, _ = self.req("GET", addr, headers={"X-Requested-With": "refresh", "X-OW-Have": have})
        self.assertIn(st, (200, 304))
        return body

    def test_the_live_refresh_does_not_swap_a_kept_answer_empty(self):
        """The refresh re-fetches the page's own address every 10 s and swaps any region whose hash changed; the
        refilled answer is not "busy" (its text is the textarea's default), so the address must keep keep=/keepk=
        for the refresh to render the same region."""
        self.refused("/answers/save", {"kind": "answer", "task": "stuck task", "ref": "blocked stuck task",
                                       "text": "use gateway ow-typed-answer", "back": "/task/stuck-task"},
                     os.path.join(self.dir, "answers.md"))
        addr = self.address_after_load(self.landed)
        self.assertIn("keepk=", addr)
        _, page, _ = self.req("GET", addr)
        have = re.search(r'data-regions="([^"]*)"', page).group(1)
        self.assertIn("ow-typed-answer", page)
        self.assertNotIn('data-live="callout"', self.refreshed_regions(addr, have), "the needs region must be unchanged")
        # control: the address without keep= renders the region anew (what would wipe the text)
        self.assertIn('data-live="callout"', self.refreshed_regions("/task/stuck-task", have))
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            js = f.read()
        self.assertNotRegex(js, r'delete\(\s*"keep', "app.js must leave keep= and keepk= in the address")
        self.assertNotIn('"keep", "keepk"', js)

    def test_a_later_post_from_that_page_does_not_carry_the_kept_text(self):
        back = self.server.referer_back("http://127.0.0.1:7316/?keep=typed&keepk=idea&f=1&err=x")
        self.assertEqual(back, "/?f=1")

    def test_a_saved_answer_does_not_bring_text_back(self):
        st, _, loc = self.req("POST", "/answers/save", urlencode({"kind": "answer", "task": "stuck task",
                                                                  "ref": "blocked stuck task", "text": "fine", "back": "/"}))
        self.assertEqual(st, 303)
        self.assertNotIn("keep=", loc)


if __name__ == "__main__":
    unittest.main()
