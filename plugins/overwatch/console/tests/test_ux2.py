"""The 2026-10-28 UX overhaul (the owner's list): Need you items with framed text and live links, the manager's info,
run and secret items, secrets written 0600 and never shown again, a manager-written answer closing its item at once,
running rows with the worker's name and its plan progress x/y, only the row's own ticket, chips that fold into
"+N", and the Dashboard pills opening exactly their set on the Tasks page. Every queue line here is hand-made in a
temp copy of the state (never the live ledger).
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import hashlib
import importlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, HERE)
import data  # noqa: E402
import views  # noqa: E402

RUN = "- 16:10 | side task | run: trust the folder so the worker can start | command: cd ~/code/x && claude | options: Ran it; Skip"
SECRET = "- 16:11 | side task | secret: the dev API key for the probe | fields: user,password | name: dev-api"
INFO = "- 16:12 | side task | info: PR #12 merged, see APP-234 and https://example.com/a?b=1 | details: shop-jobs #77 too"
ASK = "- 16:13 | side task | Ship it? | options: yes; no"
LEDGER = """# Ledger
## Manager
- session: overwatch, id e420e1b0

## Decision queue

{}

## Notify log
"""
PROJECTS = """# Projects

## Active

- side task | the side goal, see APP-999 | inbox 09:00 | #repo shop-ui #tracker APP-7 (worker side-run, added from the UI 09:00)
- other task | waits | inbox 09:00 | #repo shop-api

## Parked by the owner

## Done (move rows here, newest first)
"""


NOSPELL = 'spellcheck="false" autocorrect="off" autocapitalize="off"'


def h6(project, text):
    return hashlib.sha1("{}|{}".format(project, text).encode()).hexdigest()[:6]


class QueueKinds(unittest.TestCase):
    def test_run_secret_info_parse_and_hash_their_text_only(self):
        q = data.decision_queue("\n".join((RUN, SECRET, INFO, ASK)))
        run, sec, info, ask = q
        self.assertEqual((run["item"], run["command"], run["options"]), ("run", "cd ~/code/x && claude", ["Ran it", "Skip"]))
        self.assertEqual(run["say"], "trust the folder so the worker can start")
        # the same hash the skill's pass.sh prints (tests/bin/test_pass.sh: printf 'p|run: ...' | shasum)
        self.assertEqual(run["key"], "16:10 #" + h6("side task", "run: trust the folder so the worker can start"))
        self.assertEqual((sec["item"], sec["fields"], sec["name"]), ("secret", ["user", "password"], "dev-api"))
        self.assertEqual(sec["key"], "16:11 #" + h6("side task", "secret: the dev API key for the probe"))
        self.assertEqual((info["item"], info["details"]), ("info", "shop-jobs #77 too"))
        self.assertEqual(ask["item"], "")

    def test_a_secret_without_a_slug_or_fields_and_a_run_without_command_are_plain_questions(self):
        for line in ("- 10:00 | p | secret: x | fields: user", "- 10:00 | p | secret: x | name: ok",
                     "- 10:00 | p | secret: x | fields: user | name: ../etc", "- 10:00 | p | run: x"):
            self.assertEqual(data.decision_queue(line)[0]["item"], "", line)
        self.assertEqual(data.decision_queue("- 10:00 | p | secret: x | fields: User, pass word, token | name: k")[0]["fields"],
                         ["user", "token"])  # field names are slugs; anything else is dropped

    def test_a_manager_written_answer_counts_without_pending(self):
        a = data.answers("- 2026-10-27 17:48 | answer | t | A refuse | re: queue 17:47 #99cb7b | status: taken 17:49")
        self.assertEqual((len(a), a[0]["pending"], a[0]["status"]), (1, False, "taken 17:49"))
        a = data.answers("- 2026-10-27 17:48 | answer | t | x | re: - | status: pending")
        self.assertTrue(a[0]["pending"])
        a = data.answers("- 2026-10-27 17:48 | answer | t | x | re: - | status: pending | status: taken 17:49")
        self.assertEqual((a[0]["pending"], a[0]["status"]), (False, "taken 17:49"))


class Age(unittest.TestCase):
    """"asked by the manager 15:45 (23 h 59 min ago)": a stamp a minute ahead of the clock wrapped to
    yesterday. The container runs in the laptop's zone; the age is computed in local time."""

    def test_a_line_stamped_now_or_slightly_ahead_is_just_now(self):
        import datetime as dt
        now = dt.datetime.now()
        self.assertEqual(data.minutes_since(now.strftime("%H:%M"), now), 0)
        self.assertEqual(data.ago_words(data.minutes_since(now.strftime("%H:%M"))), "just now")
        ahead = (now + dt.timedelta(minutes=1)).strftime("%H:%M")
        self.assertEqual(data.minutes_since(ahead, now), 0)
        self.assertEqual(data.minutes_since("15:45", dt.datetime(2026, 10, 28, 15, 44)), 0)
        self.assertEqual(data.minutes_since("15:45", dt.datetime(2026, 10, 28, 16, 0)), 15)
        self.assertEqual(data.minutes_since("23:50", dt.datetime(2026, 10, 29, 0, 10)), 20)  # across midnight
        self.assertEqual(data.minutes_since("16:30", dt.datetime(2026, 10, 28, 16, 0)), 1410)  # far ahead: yesterday's

    def test_the_container_runs_in_the_laptops_zone(self):
        with open(os.path.join(HERE, "..", "compose.yaml")) as f:
            self.assertIn('TZ: "${TZ:-UTC}"', f.read())


class Links(unittest.TestCase):
    def test_urls_tracker_keys_and_pr_refs_link_in_a_new_tab(self):
        out = views.item_text("see https://example.com/a?b=1&c=2. and APP-234, job #12, shop-ui PR #5", "")
        self.assertIn('<a href="https://example.com/a?b=1&amp;c=2" target="_blank" rel="noopener">https://example.com/a?b=1&amp;c=2</a>.', out)
        self.assertIn('<a class="tracker" href="https://tracker.example.com/browse/APP-234" target="_blank" rel="noopener">APP-234</a>', out)
        self.assertIn('<a class="prc prc-unknown" href="https://github.com/example/shop-jobs/pull/12" target="_blank" rel="noopener">job #12</a>', out)
        self.assertIn('<a class="prc prc-unknown" href="https://github.com/example/shop-ui/pull/5" target="_blank" rel="noopener">shop-ui PR #5</a>', out)

    def test_a_bare_number_links_only_with_the_tasks_repo(self):
        self.assertNotIn("<a ", views.item_text("merge #1234 now", ""))
        out = views.item_text("merge #1234 now", "shop-api")
        self.assertIn('merge <a class="prc prc-unknown" href="https://github.com/example/shop-api/pull/1234" target="_blank" rel="noopener">#1234</a> now', out)

    def test_code_and_existing_links_are_left_alone_and_nothing_injects(self):
        out = views.item_text("run `gh pr view #12` or [doc](https://x.dev/APP-1)", "shop-ui")
        self.assertIn("<code>gh pr view #12</code>", out)
        self.assertEqual(out.count("<a "), 1)
        out = views.item_text('<script>alert(1)</script> https://e.com/"onmouseover=x', "")
        self.assertNotIn("<script>", out)
        self.assertIn('<a href="https://e.com/" target="_blank"', out)  # a quote ends the URL: it never reaches the href
        self.assertNotIn("onmouseover=x\"", out)


class RepoRule(unittest.TestCase):
    """"live on dev since deploy #30001" linked shop-ui (GitHub then showed /issues/30001).
    A "#N" takes its repo from the word right before it; a bare one the row's repo only when the text names none."""

    def href(self, text, repo=""):
        return re.findall(r'href="(https://github.com/[^"]+)"', views.item_text(text, repo))

    def test_the_word_before_names_the_repo(self):
        for text, want in (("live on dev since deploy #30001", "example/shop-deploy/pull/30001"),
                           ("job #2008", "example/shop-jobs/pull/2008"),
                           ("ui #2002 merged", "example/shop-ui/pull/2002"),
                           ("api PR #4172", "example/shop-api/pull/4172"),
                           ("shop-charts #31", "example/shop-charts/pull/31")):
            self.assertEqual(self.href(text, "shop-ui"), ["https://github.com/" + want], text)
        self.assertNotIn("/issues/", views.item_text("deploy #30001", "shop-ui"))

    def test_a_bare_number_only_with_the_row_repo_and_no_other_repo_word(self):
        self.assertEqual(self.href("fixed in #12", "shop-jobs"), ["https://github.com/example/shop-jobs/pull/12"])
        self.assertEqual(self.href("fixed in #12", ""), [])
        self.assertEqual(self.href("ui #5 and #12", "shop-jobs"), ["https://github.com/example/shop-ui/pull/5"])
        self.assertEqual(self.href("APP-464 fixed in #12", "shop-jobs"), ["https://github.com/example/shop-jobs/pull/12"])

    def test_pr_chips_take_their_state(self):
        views.use_pr_states({("shop-jobs", 2008): {"state": "merged", "draft": False, "title": "t", "url": ""},
                             ("shop-ui", 2002): {"state": "open", "draft": False, "title": "t", "url": ""},
                             ("shop-deploy", 7): {"state": "closed", "draft": False, "title": "t", "url": ""}})
        self.addCleanup(views.use_pr_states, {})
        out = views.item_text("job #2008; ui #2002; deploy #7; api #9")
        self.assertIn('class="prc prc-merged"', out)
        self.assertIn('class="prc prc-open"', out)
        self.assertIn('class="prc prc-closed"', out)
        self.assertIn('class="prc prc-unknown"', out)  # /prs has not reported it: neutral, still a link


class DoneCard(unittest.TestCase):
    def test_paragraphs_bold_facts_chips_and_the_question_last(self):
        n = {"text": "Done? APP-464 merged ui #2002 as aaaa1111, live on dev since deploy #30001; PROVED on dev: 404 page "
                     "renders; gates green: lint, unit, e2e", "details": "", "task": "ui unknown routes", "done": True}
        body = views.done_body(n, "shop-ui")
        paras = re.findall(r'<p class="dec-p">(.*?)</p>', body)
        self.assertEqual(len(paras), 3)
        self.assertIn("<strong>aaaa1111</strong>", paras[0])
        self.assertIn("<strong>live on dev</strong>", paras[0])
        self.assertIn('href="https://github.com/example/shop-ui/pull/2002"', paras[0])
        self.assertIn('href="https://github.com/example/shop-deploy/pull/30001"', paras[0])
        self.assertIn("<strong>PROVED</strong>", paras[1])
        self.assertTrue(paras[2].startswith("gates green"))
        self.assertTrue(body.endswith('<p class="dec-ask">Close <a class="tracker" href="https://tracker.example.com/browse/APP-464" '
                                      'target="_blank" rel="noopener">APP-464</a>?</p></div>'))
        self.assertNotIn("Done?", body)
        self.assertLess(body.index("gates green"), body.index("dec-ask"))


class Page(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        self.state_host = "/srv/r/state"
        os.environ["OW_STATE"] = self.dir
        os.environ["OW_STATE_HOST"] = self.state_host
        self.write("projects.md", PROJECTS)
        self.write("ledger.md", LEDGER.format("\n".join((RUN, SECRET, INFO, ASK))))
        import server
        self.server = importlib.reload(server)
        self.sent, self.live = [], []
        self.prs = {}

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": self.live}
            if path == "/capacity":
                return {"text": ""}
            if path == "/repos":
                return {"repos": []}
            if path.startswith("/prs"):
                return {"prs": self.prs}
            if path.startswith("/stream"):
                return {"events": []}
            if path == "/send":
                self.sent.append(body)
            return {}
        self.server.bridge = fake

    def tearDown(self):
        for t in threading.enumerate():
            if t.name == "relay-to-manager":
                t.join(5)
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)
        os.environ.pop("OW_STATE_HOST", None)

    def write(self, name, text):
        with open(os.path.join(self.dir, name), "w") as f:
            f.write(text)

    def read(self, name):
        with open(os.path.join(self.dir, name)) as f:
            return f.read()

    def block(self, q=None):
        html = self.server.dashboard_page(q or {})
        return html.split('data-live="needyou"')[1].split('data-live="running"')[0]  # Need you, Info and the digest

    def page(self, block, kind):
        return re.search(r'<li class="dec dec-{}(?: is-sent)?" data-dec="[0-9a-f]{{6}}"[^>]*>(.*?)</li>'.format(kind), block, re.S).group(1)

    def ref(self, line):
        item = data.decision_queue(line)[0]
        return "queue " + item["key"]

    # ---- run

    def test_run_shows_the_command_with_copy_ran_it_skip_and_other_answer_for_the_output(self):
        p = self.page(self.block(), "run")
        self.assertIn('<span class="need-kind k-run">run this</span>', p)
        self.assertIn('<p class="dec-q">trust the folder so the worker can start</p>', p)
        self.assertIn('<div class="dec-cmd"><pre class="mono"><code>cd ~/code/x &amp;&amp; claude</code></pre>'
                      '<button type="button" class="btn btn-glass btn-sm" data-copy="cd ~/code/x &amp;&amp; claude"', p)
        self.assertEqual(re.findall(r'name="option" value="([^"]+)"', p), ["Ran it", "Skip"])
        self.assertIn('placeholder="Paste the output, or say what happened"', p)
        self.server.act_answer_save({"kind": ["answer"], "task": ["side task"], "ref": [self.ref(RUN)], "option": ["Ran it"],
                                     "back": ["/"]})
        self.assertIn("| answer | side task | Ran it | re: {} | status: pending".format(self.ref(RUN)), self.read("answers.md"))

    # ---- info

    def test_info_has_one_close_that_hides_it_at_once_without_waking_the_manager(self):
        p = self.page(self.block(), "info")
        self.assertIn('<span class="need-kind k-info">{}info</span>'.format(views.ICON["info"]), p)
        self.assertEqual(re.findall(r'name="option" value="([^"]+)"', p), ["Close"])
        self.assertIn('<input type="hidden" name="item" value="info">', p)
        self.assertNotIn("<textarea", p)
        # links inside the framed text and its details
        self.assertIn('href="https://tracker.example.com/browse/APP-234" target="_blank"', p)
        self.assertIn('href="https://github.com/example/shop-ui/pull/12" target="_blank"', p)  # the task's repo
        self.assertIn('href="https://github.com/example/shop-jobs/pull/77" target="_blank"', p)
        self.assertIn('href="https://example.com/a?b=1" target="_blank"', p)
        loc = self.server.act_answer_save({"kind": ["answer"], "task": ["side task"], "ref": [self.ref(INFO)],
                                           "option": ["Close"], "item": ["info"], "back": ["/"]})
        self.assertEqual(loc, "/?ok=Closed")
        self.assertEqual(self.sent, [])  # no relay: the manager drops the line at its next pass
        self.assertNotIn("dec-info", self.block())  # no sent state for an info item

    # ---- secret

    def test_secret_form_masks_keys_and_passwords(self):
        p = self.page(self.block(), "secret")
        self.assertIn('<form method="post" action="/secret/save" class="dec-form sec-form" autocomplete="off">', p)
        self.assertIn('<input name="v_user" type="text" autocomplete="off" {} required>'.format(NOSPELL), p)
        self.assertIn('<input name="v_password" type="password" autocomplete="off" {} required>'.format(NOSPELL), p)
        self.assertIn("secrets/dev-api.json", p)

    def test_secret_values_go_to_a_0600_file_and_only_the_path_anywhere_else(self):
        self.live = [{"name": "overwatch", "id": "e420e1b0", "sessionId": "e420e1b0-0000", "kind": "interactive",
                      "status": "idle", "startedAt": 1}]  # a live manager, so the push really goes out
        loc = self.server.act_secret_save({"task": ["side task"], "ref": [self.ref(SECRET)], "back": ["/"],
                                           "v_user": ["owner"], "v_password": ["hunter2-XYZ"], "name": ["../evil"]})
        self.assertIn("ok=Stored+in+secrets%2Fdev-api.json", loc)
        path = os.path.join(self.dir, "secrets", "dev-api.json")
        with open(path) as f:
            self.assertEqual(json.load(f), {"user": "owner", "password": "hunter2-XYZ"})
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(path)).st_mode), 0o700)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "evil.json")))  # the name comes from the queue line
        answers = self.read("answers.md")
        self.assertIn("| answer | side task | stored in {}/secrets/dev-api.json | re: {} | status: pending".format(
            self.state_host, self.ref(SECRET)), answers)
        for t in threading.enumerate():
            if t.name == "relay-to-manager":
                t.join(5)
        everything = answers + self.read("ledger.md") + json.dumps(self.sent) + self.server.dashboard_page({})
        self.assertNotIn("hunter2", everything)
        self.assertIn("stored in {}/secrets/dev-api.json".format(self.state_host), json.dumps(self.sent))
        self.assertTrue(self.sent[-1]["text"].startswith("EVENT secret "))  # the manager's pass trigger
        # sent: the item now shows as sent with the path, never a form with the values
        p = self.page(self.block(), "secret")
        self.assertNotIn("v_password", p)
        self.assertIn("waiting for the manager", p)

    def test_a_refused_secret_never_echoes_a_value(self):
        self.assertNotIn("/secret/save", self.server.KEEP_PATHS)
        self.assertEqual(self.server.kept_text("/secret/save", {"v_password": ["hunter2"], "text": ["hunter2"]}), {})
        with self.assertRaises(self.server.UserError) as err:
            self.server.act_secret_save({"task": ["side task"], "ref": [self.ref(SECRET)], "v_user": ["owner"],
                                         "v_password": [""], "back": ["/"]})
        self.assertNotIn("owner", str(err.exception))
        with self.assertRaises(self.server.UserError):  # a ref that is no secret line is refused
            self.server.act_secret_save({"task": ["side task"], "ref": [self.ref(ASK)], "v_user": ["a"], "back": ["/"]})
        self.assertFalse(os.path.exists(os.path.join(self.dir, "secrets", "dev-api.json")))

    # ---- the item a manager answered itself, and the pill

    def test_a_manager_written_answer_closes_its_item_without_waiting_for_the_queue_line_to_go(self):
        self.write("answers.md", "# Answers\n\n## Lines\n- 2026-10-28 16:14 | answer | side task | yes | re: {} | status: taken 16:15\n".format(
            self.ref(ASK)))
        self.assertNotIn("Ship it?", self.block())

    def test_the_need_you_pill_counts_every_open_item_and_links_to_the_block(self):
        html = self.server.dashboard_page({})
        # the info line is not "need you": the pills count need you (run, secret, the question) and info apart
        self.assertIn('<a class="pill is-hot" href="/#need-you-h"><span class="dot dot-waiting" aria-hidden="true"></span>'
                      '<b class="num">3</b>need you</a>', html)
        self.assertIn('<a class="pill is-info" href="/#info-h"><span class="dot dot-info" aria-hidden="true"></span>'
                      '<b class="num">1</b>info</a>', html)
        self.assertNotIn("Your actions", html)
        self.assertNotIn('data-live="actions"', html)
        self.assertFalse(hasattr(self.server, "actions"))

    # ---- running rows

    def worker(self):
        self.live = [{"name": "side-run", "id": "abcd1234", "sessionId": "abcd1234-0000", "kind": "background",
                      "status": "busy", "startedAt": 1, "cwd": "/x"}]

    def running(self):
        return self.server.dashboard_page({}).split('data-live="running"')[1].split('<div class="live"')[0]

    def test_a_running_row_shows_plan_progress_with_the_step_in_the_title_and_no_worker_chip(self):
        self.worker()
        self.write("journals/side-run.md", "# side task\n## Plan\n- [x] read the code\n- [x] write the parser\n"
                                           "- [ ] wire the **page**\n- [ ] tests\n## State\n- busy\n")
        row = self.running()
        self.assertNotIn("tl-worker", row)  # no worker chip on the Dashboard row
        self.assertNotIn(">side-run<", row)
        self.assertIn('<span class="tl-prog num" title="step 3/4: wire the **page**"><progress max="4" value="2"></progress>2/4</span>', row)

    def test_a_long_named_task_finds_its_journal_by_the_spawn_slug_and_shows_progress(self):
        # the worker's journal is journals/<whole task name as a slug>.md (bin/spawn.sh); the page slug cuts the name
        # at 60 characters, which must not hide the plan of a task with a longer name
        task = "api audit logs retention prunes per the 30 day setting APP-446"
        self.assertGreater(len(task), 60)
        self.write("projects.md", PROJECTS.replace("- other task | waits | inbox 09:00 | #repo shop-api",
                                                   "- {} | the goal | inbox 09:00 | #repo shop-api".format(task)))
        self.live = [{"name": data.worker_name(task), "id": "e42c1a4f", "sessionId": "e42c1a4f-0000", "kind": "background",
                      "status": "busy", "startedAt": 1, "cwd": "/x"}]
        self.write("journals/" + data.journal_slug(task) + ".md",
                   "# " + task + "\n## Plan\n- [x] 17:36 read card\n- [x] 17:38 worktree\n- [ ] review\n- [ ] PR\n## State\n- busy\n")
        row = self.running()
        self.assertIn(task, row)
        self.assertIn('<progress max="4" value="2"></progress>2/4</span>', row)
        self.assertNotIn('title="working">working', row)

    def test_the_redeploy_worker_is_listed_on_the_tasks_page_only_and_takes_no_slot(self):
        # Ow-redeploy-* is the pool's infrastructure: off the Dashboard entirely (no Running row, no
        # strip under the pills), out of the running and slots counts; the Tasks page lists it under Running with
        # "Deploying dev · pins · platform #pr · age" and links to its page
        self.live = [{"name": "ow-redeploy-0942", "id": "e47d3192", "sessionId": "e47d3192-0000", "kind": "background",
                      "status": "busy", "startedAt": 1, "cwd": "/x/shop-deploy"}]
        self.write("ledger.md", LEDGER.format("") + "- 2026-10-29 09:42 spawned ow-redeploy-0942 on dev redeploy "
                                                     "shop-jobs=e4a787db,shop-api=e4ca96a7 (claude-opus-5-6, repo platform)\n")
        self.write("journals/ow-redeploy-0942.md", "# dev redeploy journal\n## Plan\n- [x] 09:45 draft PR #10536 to main\n")
        html = self.server.dashboard_page({})
        self.assertNotIn("ow-redeploy-0942", html)
        self.assertNotIn('data-live="deploy"', html)
        ctx = self.server.gather()
        self.assertEqual((ctx["stats"]["running"], ctx["stats"]["slots"], ctx["counts"]["running"]), (0, 0, 0))
        self.assertEqual([w["name"] for w in ctx["deploys"]], ["ow-redeploy-0942"])
        self.assertEqual(ctx["orphans"], [])
        rows = self.server.tasks_page({"f": ["running"]}).split('data-live="tasks"')[1]
        self.assertIn('<a class="tl-main" href="/task/ow-redeploy-0942">', rows)
        self.assertIn("Deploying dev · job e4a787d, api e4ca96a · deploy #10536 · ", rows)
        self.assertIn('<span class="tl-state">running</span>', rows)
        self.assertNotIn("ow-redeploy-0942", self.server.tasks_page({"f": ["done"]}).split('data-live="tasks"')[1])
        self.assertEqual(data.deploy_facts("ow-redeploy-0942", "", ""), {"pins": "", "pr": ""})

    def test_without_a_plan_the_row_shows_the_state_word(self):
        self.worker()
        row = self.running()
        self.assertIn('<span class="tl-sub tl-run"><span class="tl-prog" title="working">working</span>', row)
        with open(os.path.join(HERE, "..", "app", "static", "style.css")) as f:
            css = f.read()
        self.assertIn(".tl-main:has(> .tl-run) .tl-name { max-width: none; }", css)  # the title gets the space

    def test_a_row_shows_no_card_chip_and_the_task_title_links_its_key(self):
        # no ticket chip on a row: the key sits in the task name; on the task
        # page the key in the title is the link to the card
        self.worker()
        row = self.running()
        self.assertNotIn('class="tracker"', row)
        self.assertNotIn("APP-999", row)  # mentioned in the goal, not in the name
        page = self.server.task_page({}, "side-task")
        head = page.split('<header class="task-head">', 1)[1].split("</header>", 1)[0]
        self.assertNotIn('class="tracker"', head)
        self.assertEqual(views.title_html("job rotated sale rows APP-466"),
                         'job rotated sale rows <a class="key" href="https://tracker.example.com/browse/APP-466" target="_blank" rel="noopener">APP-466</a>')
        self.assertEqual(views.title_html("plain <name>"), "plain &lt;name&gt;")
        self.assertIn('<nav class="crumbs"><a class="back" href="/tasks">', page)
        self.assertIn("Back to tasks</a></nav>", page)

    def test_several_prs_fold_into_one_prs_chip_with_every_pr_a_link_in_its_popover(self):
        # One "N PRs" chip per row, hover shows all of them, each its own link; open PRs first
        prs = [{"repo": "shop-jobs", "n": 1470, "url": "https://x/1470", "state": "merged", "title": "a"},
               {"repo": "shop-jobs", "n": 1472, "url": "https://x/1472", "state": "open", "title": "b"},
               {"repo": "shop-jobs", "n": 1477, "url": "https://x/1477", "state": "open", "draft": True}]
        out = views.pr_chips(prs)
        self.assertTrue(out.startswith('<span class="pr-stack" tabindex="0" data-pr-stack><span class="chip chips-n pr-stack-n" '
                                       'title="1 open, 1 draft, 1 merged" aria-label="3 PRs: 1 open, 1 draft, 1 merged">'), out)
        self.assertIn('<span class="pr-dots"><i class="pr-dot prc-open" aria-hidden="true"></i><i class="pr-dot prc-draft" '
                      'aria-hidden="true"></i><i class="pr-dot prc-merged" aria-hidden="true"></i></span>3 PRs</span>', out)
        pop = out.split('<span class="chips-pop glass-float">', 1)[1]
        self.assertEqual(pop.count("<a class=\"prc "), 3)
        self.assertLess(pop.index("#1472"), pop.index("#1477"))  # open before draft before merged
        self.assertLess(pop.index("#1477"), pop.index("#1470"))
        self.assertEqual(views.pr_chips(prs[:1]), views.pr_chip(prs[0]))  # one PR: the plain chip
        self.assertEqual(views.pr_chips([]), "")
        with open(os.path.join(HERE, "..", "app", "static", "style.css")) as f:
            css = f.read()
        self.assertIn(".pr-stack:hover > .chips-pop, .pr-stack:focus-within > .chips-pop, .pr-stack.is-open > .chips-pop { display: flex; }", css)
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            self.assertIn('ev.target.closest("[data-pr-stack]")', f.read())

    def test_many_chips_fold_into_plus_n_and_wrap(self):
        chips = ["<a>c{}</a>".format(i) for i in range(5)]
        out = views.chips(chips)
        self.assertTrue(out.startswith("<a>c0</a> <a>c1</a> <details class=\"chips-more\">"))
        self.assertIn('<summary class="chip chips-n" aria-label="3 more links" title="3 more">+3</summary>', out)
        self.assertIn('<span class="chips-pop glass-float"><a>c2</a> <a>c3</a> <a>c4</a></span>', out)
        self.assertEqual(views.chips(chips[:3]), "<a>c0</a> <a>c1</a> <a>c2</a>")
        with open(os.path.join(HERE, "..", "app", "static", "style.css")) as f:
            css = f.read()
        self.assertIn("flex-wrap: wrap", css.split(".tl-links {", 1)[1].split("}", 1)[0])
        self.assertIn("flex-wrap: wrap", css.split(".chips-pop {", 1)[1].split("}", 1)[0])

    # ---- the pills open exactly their set

    def test_done_and_prs_pills_open_exactly_their_set(self):
        self.write("projects.md", PROJECTS.replace("## Done (move rows here, newest first)\n",
                                                   "## Done (move rows here, newest first)\n\n- {} 00:00 done today | g | s | done\n"
                                                   "- 2026-01-02 old done | g | s | done\n".format(__import__("datetime").date.today().isoformat())))
        html = self.server.dashboard_page({})
        self.assertIn('href="/tasks?f=done24"', html)
        self.assertIn('href="/tasks?f=prs"', html)
        self.assertIn('href="/tasks?f=queued"', html)
        done = self.server.tasks_page({"f": ["done24"]})
        self.assertIn("done today", done)
        self.assertNotIn("old done", done)
        self.assertIn('aria-current="true">Done in the last 24 h <span class="num">1</span>', done)
        self.write("ledger.md", LEDGER.format("") + "- 2026-10-28 10:00 side task PR #55 open\n")
        self.prs = {"shop-ui:55": {"state": "OPEN", "title": "t", "url": "https://github.com/example/shop-ui/pull/55"}}
        prs = self.server.tasks_page({"f": ["prs"]})
        rows = re.findall(r'<span class="tl-name">([^<]+)</span>', prs)
        ctx = self.server.gather()
        want = sorted({t for p in ctx["stats"]["open_prs"] for t in p["tasks"]})
        self.assertEqual(sorted(rows), want)  # exactly the tasks the pill counts
        self.assertNotIn("old done", prs)


class Kinds(Page):
    """Three kinds, one colour each everywhere: Need you yellow, Info green, Daily digest grey; info
    is never under the Need you heading nor in its count; red is never an item colour."""

    def regions(self):
        html = self.server.dashboard_page({})
        cut = lambda k: html.split('data-live="{}"'.format(k))[1].split('<div class="live"')[0]
        return html, cut("needyou"), cut("info"), cut("digest")

    def test_info_has_its_own_green_block_and_never_sits_under_need_you(self):
        html, need, info, digest = self.regions()
        self.assertIn('<h2 id="need-you-h">Need you<span class="count num">3</span></h2>', need)
        self.assertIn('class="plain decisions-wash"', need)
        self.assertNotIn("merged, see", need)
        self.assertNotIn("dec-info", need)
        self.assertIn('<h2 id="info-h"><span class="sec-icon" aria-hidden="true">{}</span>Info<span class="count num">1</span></h2>'.format(
            views.ICON["info"]), info)
        self.assertIn('class="plain info-wash"', info)
        self.assertIn("merged, see", info)
        self.assertNotIn("Ship it?", info)
        self.assertLess(html.index('data-live="needyou"'), html.index('data-live="info"'))
        self.assertLess(html.index('data-live="info"'), html.index('data-live="digest"'))
        ctx = self.server.gather()
        self.assertEqual((ctx["stats"]["needs"], ctx["stats"]["info"]), (3, 1))
        self.assertEqual(ctx["task_info"]["side task"]["state"], "waiting")  # because of the questions, not the info

    def test_an_info_alone_is_no_need_you(self):
        self.write("ledger.md", LEDGER.format(INFO))
        html, need, info, _ = self.regions()
        self.assertEqual(need, '></div>')
        self.assertIn("dec-info", info)
        self.assertNotIn("is-hot", html.split('data-live="pills"')[1].split("</nav>")[0])
        ctx = self.server.gather()
        self.assertEqual(ctx["stats"]["needs"], 0)
        self.assertNotEqual(ctx["task_info"]["side task"]["state"], "waiting")
        self.assertEqual(data.notify_snapshot(ctx)["needs"], {})  # no notification, no tone for an info

    def test_colour_classes_per_kind(self):
        with open(os.path.join(HERE, "..", "app", "static", "style.css")) as f:
            css = f.read()
        rule = lambda sel: css.split(sel + " {", 1)[1].split("}", 1)[0]
        self.assertIn("var(--orange-dot)", rule(".decisions-wash"))
        self.assertIn("var(--green-dot)", rule(".info-wash"))
        self.assertIn("var(--grey-dot)", rule(".digest-wash"))
        self.assertIn("var(--green)", rule(".k-info, .sec-info .sec-icon"))
        self.assertIn("var(--muted)", rule(".k-digest, .sec-daily-digest .sec-icon"))
        self.assertIn("var(--orange)", rule(".k-run, .k-secret, .k-approval"))
        self.assertIn("var(--green-dot)", rule(".dot-info"))
        self.assertIn("var(--green)", rule(".pill.is-info, .pill.is-info b"))
        for sel in (".k-blocked", ".k-run, .k-secret, .k-approval", ".k-info, .sec-info .sec-icon", ".decisions-wash", ".info-wash"):
            self.assertNotIn("--red", rule(sel), sel)  # red is for system states only
        # sent: the same yellow card faded, Withdraw at full strength
        self.assertIn("opacity: 0.5", rule(".dec.is-sent > .need-head, .dec.is-sent > .dec-frame, .dec.is-sent .dec-options"))
        self.assertIn("opacity: 1", rule(".dec.is-sent .dec-status"))

    def test_sent_item_is_the_same_card_faded_with_withdraw(self):
        self.server.act_answer_save({"kind": ["answer"], "task": ["side task"], "ref": [self.ref(ASK)], "option": ["yes"], "back": ["/"]})
        need = self.regions()[1]
        li = re.search(r'<li class="dec dec-queue is-sent" data-dec="[0-9a-f]{6}"[^>]*>(.*?)</li>', need, re.S)
        self.assertIsNotNone(li)
        self.assertIn('formaction="/answers/withdraw" formnovalidate>Withdraw</button>', li.group(1))
        self.assertIn('class="plain decisions-wash"', need)  # still inside the yellow block

    # ---- the Daily digest

    def digest(self, date=None):
        import datetime as dt
        date = date or dt.date.today().isoformat()
        os.makedirs(os.path.join(self.dir, "digest"), exist_ok=True)
        self.write("digest/{}.md".format(date), "# Overwatch digest {}\n\n## What moved\n\nFive cards closed, two PRs merged.\n".format(date))
        return date

    def test_the_digest_card_is_one_grey_line_that_opens_the_view_and_an_x_that_hides_it(self):
        date = self.digest()
        card = self.regions()[3]
        self.assertTrue(card.startswith('><div class="digest-card digest-wash"><a class="digest-open" href="/digest?d={0}" '
                                        'data-digest-open data-digest-date="{0}">{1}'.format(date, views.ICON["digest"])))
        self.assertIn('<span class="digest-sep" aria-hidden="true">·</span><span>Daily digest</span></a>', card)
        self.assertIn('action="/digest/close"', card)
        self.assertIn('aria-label="Hide the daily digest from the Dashboard"', card)
        for gone in (">Open<", ">Close<", "<h2", "Five cards", 'name="option"'):
            self.assertNotIn(gone, card)  # one line: no buttons, no heading, no summary
        self.assertNotIn("digest", self.regions()[1])  # never under Need you
        with open(os.path.join(HERE, "..", "app", "static", "style.css")) as f:
            css = f.read()
        self.assertIn("white-space: nowrap", css.split(".digest-open {", 1)[1].split("}", 1)[0])

    def test_the_view_x_closes_the_view_only_and_the_digest_reopens_from_tasks_after_hiding(self):
        date = self.digest()
        page = self.server.digest_page({"d": [date]})
        self.assertIn('<span class="need-kind k-digest">{}Daily digest</span>'.format(views.ICON["digest"]), page)
        self.assertIn("<h2>What moved</h2>", page)
        self.assertIn('<a class="icon-btn digest-x" href="/" aria-label="Close the digest" title="Close" data-close-item>', page)
        self.assertNotIn('action="/digest/close"', page.split("<main")[1])  # the view's x never hides the card
        self.assertNotIn("<textarea", page.split('<main')[1])
        self.assertEqual(self.server.act_digest_close({"date": [date], "back": ["/"]}), "/?ok=Digest+closed")
        self.assertEqual(self.regions()[3], '></div>')
        tasks = self.server.tasks_page({})
        row = re.search(r'<li class="tl-row s-digest"><a class="tl-main" href="/digest\?d={0}" data-digest-open data-digest-date="{0}">'
                        r'.*?</li>'.format(date), tasks, re.S)
        self.assertIsNotNone(row)  # closed, still listed and reopenable
        self.assertIn('<span class="tl-name">Daily digest</span>', row.group(0))
        self.assertIn("Five cards", self.server.digest_page({"d": [date]}))
        with self.assertRaises(self.server.UserError):
            self.server.act_digest_close({"date": ["../x"], "back": ["/"]})
        with self.assertRaises(self.server.Redirect) as r:  # a digest opened as a journal is labelled as a digest
            self.server.journal_page({"f": ["digest/{}.md".format(date)]})
        self.assertEqual(r.exception.location, "/digest?d=" + date)

    def test_digests_on_tasks_are_their_own_rows_and_filter_never_task_counts(self):
        self.digest("2026-10-27")
        self.digest("2026-10-28")
        tasks = self.server.tasks_page({})
        dates = re.findall(r'<li class="tl-row s-digest"><a class="tl-main" href="/digest\?d=([0-9-]+)"', tasks)
        self.assertEqual(dates, ["2026-10-28", "2026-10-27"])  # newest first
        self.assertIn('Digests <span class="num">2</span>', tasks)
        total = re.search(r'All <span class="num">(\d+)</span>', tasks).group(1)
        self.assertEqual(int(total), len(self.server.gather()["tasks"]))  # not counted as tasks
        only = self.server.tasks_page({"f": ["digests"]})
        self.assertEqual(len(re.findall(r's-digest', only)), 2)
        self.assertNotIn("s-running", only)
        self.assertNotIn("s-digest", self.server.tasks_page({"f": ["queued"]}))

    def test_only_todays_digest_shows(self):
        self.digest("2020-01-02")
        self.assertEqual(self.regions()[3], '></div>')

    # ---- keyboard and typing

    def test_keyboard_enter_sends_esc_closes_arrows_page(self):
        with open(os.path.join(HERE, "..", "app", "static", "app.js")) as f:
            js = f.read()
        esc = js.split('if (ev.key !== "Escape"', 1)[1].split("\n  });", 1)[0]
        self.assertIn('root.querySelector("details.dec-other[open]")', esc)  # an open Other answer folds back first
        self.assertIn('root.querySelector("[data-close-item]")', esc)  # then the item's Close
        self.assertIn("close.click();", esc)
        self.assertIn('if (a && a.id === "idea") return;', esc)  # never in the prompt
        self.assertIn('a.closest("[data-decisions]")', js)  # the keys act on the focused block (Need you or Info)
        self.assertIn("var list = decList();", js.split('(ev.key !== "ArrowLeft" && ev.key !== "ArrowRight")', 1)[1])
        enter = js.split('ta.matches("textarea[data-submit-enter]")', 1)[1].split("});", 1)[0]
        self.assertIn('ev.key === "Enter" && !ev.shiftKey', enter)
        self.assertIn("ta.form.requestSubmit()", enter)
        p = self.page(self.block(), "queue")
        self.assertRegex(p, r'<textarea id="d[0-9a-f]{6}" name="text"[^>]* data-submit-enter>')  # Other answer: Enter sends
        self.assertEqual(self.block().count("data-close-item"), 1)  # the info's Close (no digest file here)

    def test_no_spellcheck_where_he_writes_to_the_manager(self):
        html = self.server.dashboard_page({})
        prompt = re.search(r'<textarea id="idea"[^>]*>', html).group(0)
        for attr in ('spellcheck="false"', 'autocorrect="off"', 'autocapitalize="off"'):
            self.assertIn(attr, prompt)
        for field in re.findall(r'<textarea id="d[0-9a-f]{6}"[^>]*>|<input name="v_[a-z_]+"[^>]*>', html):
            self.assertIn(NOSPELL, field)
        settings_page = self.server.settings_page({})
        self.assertIn(NOSPELL, re.search(r'<input type="text" class="set-text-in"[^>]*>', settings_page).group(0))


class Preview(Page):
    """GET /preview: one inert sample of every kind, from in-code fixtures, no state read or written."""

    def test_every_kind_once_and_nothing_posts(self):
        before = sorted(os.listdir(self.dir))
        html = self.server.preview_page({})
        self.assertEqual(sorted(os.listdir(self.dir)), before)  # nothing written
        kinds = re.findall(r'<section class="preview-sample" data-kind="([^"]+)"', html)
        self.assertEqual(kinds, ["question", "done", "sent", "run", "secret", "info", "digest", "digest-view", "running"])
        for needle in ('class="dec-opt is-recommended"', "dec-rec", 'class="dec-ask">Close', "prc prc-merged", "prc prc-open",
                       'class="tracker"', "dec dec-queue is-sent", ">Withdraw</button>", 'class="dec-cmd"', "data-copy=",
                       'value="Ran it"', 'value="Skip"', 'type="password"', 'class="plain info-wash"', "digest-card digest-wash",
                       "k-digest", "tl-prog num", "3/5"):
            self.assertIn(needle.replace('class="dec-opt is-recommended"', "is-recommended"), html, needle)
        main = html.split("<main")[1]
        self.assertNotIn('method="post"', main)
        self.assertNotIn('type="submit"', main)
        self.assertNotIn("formaction", main)
        self.assertEqual(views.PR_STATES, {})  # the sample's PR states never leak into the shared map

    def test_served_over_get_and_linked_from_the_settings_footer(self):
        self.assertIs(self.server.GET_ROUTES["/preview"], self.server.preview_page)
        self.assertNotIn("/preview", self.server.POST_ROUTES)
        self.assertIn('the manager reads them on its next pass. <a href="/preview">Preview item kinds</a>.</p>',
                      self.server.settings_page({}))


class SecretsMode(unittest.TestCase):
    def test_an_existing_wider_file_is_narrowed_and_a_symlink_is_refused(self):
        import statefiles as sf
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        os.makedirs(os.path.join(d, "secrets"), mode=0o755)
        with open(os.path.join(d, "secrets", "k.json"), "w") as f:
            f.write("{}")
        os.chmod(os.path.join(d, "secrets", "k.json"), 0o644)
        self.assertEqual(sf.secret_save(d, "k", {"token": "t"}), "secrets/k.json")
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(d, "secrets", "k.json")).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(d, "secrets")).st_mode), 0o700)
        os.symlink("/etc/hosts", os.path.join(d, "secrets", "link.json"))
        with self.assertRaises(sf.StateError):
            sf.secret_save(d, "link", {"token": "t"})
        with self.assertRaises(sf.StateError):
            sf.secret_save(d, "../x", {"token": "t"})


if __name__ == "__main__":
    unittest.main()
