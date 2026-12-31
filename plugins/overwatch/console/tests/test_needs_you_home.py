"""The Dashboard's Needs you lists only what the manager puts to the owner: Decision queue lines and PR approvals; a
worker's question, a blocked row and a waiting worker show on their task page only, and the "need you" counter under
the prompt counts the same as the Dashboard list. No approve row at all while the manager merges a PR itself:
Settings > Merge to dev on, or the task row's #grant merge-dev.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import importlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, HERE)
import data  # noqa: E402

SIDE, BLOCKED, GRANTED = "side task", "blocked task", "granted task"
LEDGER = """# Ledger
## Manager
- session: overwatch, id e420e1b0
## Roster

| project | goal | priority | source | status | grants | model | journal |
| --- | --- | --- | --- | --- | --- | --- | --- |
| side task | g | 1 | inbox | active, PR #34 open | none | opus | journals/side-run.md |
| granted task | g | 1 | inbox | active, PR #35 open | merge-dev | opus | journals/granted-run.md |

## Live sessions

| title | name | id | project | model | mode | started | last journal | last check | goal |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| t | wait-run | dcba4321 | blocked task | opus | auto | 09:00 | - | {wait} waiting, needs a call on the footer | g |

## Decision queue
- {queue} | side task | Rotate the shared key now or at the release? Recommendation: now.

## Notify log
- 2026-10-26 09:01 worker side-run (abcd1234) launched for side task
"""
PROJECTS = """# Projects

## Active

- side task | the side goal | inbox 09:00 | #repo shop-ui (worker side-run, added from the UI 09:00)
- blocked task | the blocked goal | inbox 09:00 | #repo shop-ui #blocked waits for the vendor licence (worker wait-run)
- granted task | the granted goal | inbox 09:00 | #repo shop-ui #grant merge-dev

## Parked by the owner

## Done (move rows here, newest first)
"""
WORKER_Q = "keep the footer link?"
QUEUE_Q = "Rotate the shared key now or at the release?"


def pr(n, repo="shop-ui"):
    return {"state": "OPEN", "title": "PR {}".format(n), "url": "https://github.com/example/{}/pull/{}".format(repo, n),
            "draft": False}


class NeedsYouHomeTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "journals"))
        base = datetime.datetime.now() - datetime.timedelta(hours=1)
        self.at = lambda minutes: (base + datetime.timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S")
        self.queue_time = (base + datetime.timedelta(minutes=20)).strftime("%H:%M")
        self.write("projects.md", PROJECTS)
        self.write("ledger.md", LEDGER.format(queue=self.queue_time,
                                              wait=(base + datetime.timedelta(minutes=40)).strftime("%H:%M")))
        os.environ["OW_STATE"] = self.dir
        import server
        self.server = importlib.reload(server)
        worker = {"name": "side-run", "id": "abcd1234", "sessionId": "abcd1234-0000", "kind": "background",
                  "status": "busy", "startedAt": 1, "cwd": "/x"}
        waiter = {"name": "wait-run", "id": "dcba4321", "sessionId": "dcba4321-0000", "kind": "background",
                  "status": "waiting", "startedAt": 1, "cwd": "/x"}
        manager = {"name": "overwatch", "id": "e420e1b0", "sessionId": "e420e1b0-0000", "kind": "interactive",
                   "status": "idle", "startedAt": 1}

        def fake(path, body=None, timeout=60):
            if path.startswith("/agents"):
                return {"sessions": [worker, waiter, manager]}
            if path == "/capacity":
                return {"text": ""}
            if path == "/repos":
                return {"repos": []}
            if path.startswith("/prs"):
                return {"prs": {"shop-ui:34": pr(34), "shop-ui:35": pr(35)}}
            if path.startswith("/stream"):
                return {"events": [], "last_activity": ""}
            if path.startswith("/facts"):
                return {"facts": {
                    "side-run": {"first": self.at(0), "msgs_in": [], "journal_writes": [], "msgs_out": [
                        {"ts": self.at(30), "to": "overwatch",
                         "text": "QUESTION side task: {} (recommendation: yes)".format(WORKER_Q)}]},
                    "e420e1b0": {"msgs_out": []}}}
            return {}
        self.server.bridge = fake

    def tearDown(self):
        for t in threading.enumerate():
            if t.name == "relay-to-manager":
                t.join(5)
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def write(self, name, text):
        with open(os.path.join(self.dir, name), "w") as f:
            f.write(text)

    def merge_to_dev(self, on):
        self.write("settings.json", json.dumps({"version": 1, "merge_dev_default": on}))

    def home(self):
        html = self.server.dashboard_page({})
        # one Need you block holds the queue items and the PR approvals
        needs = html.split('data-live="needyou"')[1].split('data-live="info"')[0]
        self.decisions = needs
        count = re.search(r'<b class="num">(\d+)</b>need you</a>', html)
        self.assertIsNotNone(count)
        return needs, int(count.group(1))

    def callout(self, task):
        html = self.server.task_page({}, data.slug(task))
        return html.split('data-live="callout"')[1].split("</section>")[0]

    # ---- the rule itself

    def test_only_queue_lines_and_approvals_reach_owner(self):
        need = lambda kind, ref, **kw: dict({"kind": kind, "ref": ref}, **kw)
        self.assertTrue(data.reaches_owner(need("question", "queue 10:49")))
        self.assertTrue(data.reaches_owner(need("approval", "shop-ui PR #34")))
        self.assertFalse(data.reaches_owner(need("question", "worker side-run", worker="side-run")))
        self.assertFalse(data.reaches_owner(need("blocked", "blocked t")))
        self.assertFalse(data.reaches_owner(need("waiting", "worker side-run", worker="side-run")))

    # ---- item 1: the Dashboard lists the manager's items only, the task page all of them

    def test_dashboard_needs_you_holds_the_queue_line_and_the_approval_only(self):
        # the queue line and the approval are two pages of the one Need you block; the counter counts both
        needs, count = self.home()
        self.assertIn(QUEUE_Q, needs)
        self.assertIn('<span class="need-by">asked by the manager <span class="num">{}</span></span>'.format(self.queue_time),
                      self.decisions)
        self.assertIn('<input type="hidden" name="ref" value="shop-ui PR #34">', needs)
        self.assertIn('value="approve">Approve</button>', needs)
        self.assertNotIn(WORKER_Q, needs)
        self.assertNotIn("from side-run", needs)
        self.assertNotIn("vendor licence", needs)
        self.assertNotIn("needs a call on the footer", needs)
        self.assertNotIn("wait-run", needs)
        self.assertEqual(len(re.findall(r'<li class="dec dec-approval"', needs)), 1)
        self.assertEqual(len(re.findall(r'<li class="dec dec-queue"', needs)), 1)
        self.assertEqual(count, 2)
        self.assertIn('<span class="count num">2</span>', needs)

    def test_task_page_still_lists_every_need_with_its_label(self):
        side = self.callout(SIDE)
        self.assertIn(WORKER_Q, side)
        self.assertIn('<span class="need-by">from side-run', side)
        self.assertIn(QUEUE_Q, side)
        self.assertIn("asked by the manager", side)
        self.assertIn('value="approve">Approve</button>', side)
        blocked = self.callout(BLOCKED)
        self.assertIn("vendor licence", blocked)
        self.assertIn("needs a call on the footer", blocked)
        self.assertIn('<span class="need-by">wait-run since', blocked)

    def test_dashboard_section_is_left_out_when_only_worker_items_wait(self):
        with open(os.path.join(self.dir, "ledger.md")) as f:
            self.write("ledger.md", re.sub(r"## Decision queue\n- [^\n]*\n", "## Decision queue\n", f.read()))
        self.merge_to_dev(True)
        needs, count = self.home()
        self.assertEqual(count, 0)
        self.assertNotIn("Need you", needs)
        self.assertEqual(needs, '></div><div class="live" ')
        self.assertIn(WORKER_Q, self.callout(SIDE))  # still on its task page

    def test_the_state_word_and_notifications_follow_the_same_rule(self):
        # Only the manager's questions and approvals make a task "needs
        # you" and notify; a worker question, a blocked row and a waiting worker do neither
        ctx = self.server.gather()
        self.assertEqual(ctx["task_info"][SIDE]["state"], "waiting")  # its queue line and PR #34
        self.assertEqual(ctx["task_info"][BLOCKED]["state"], "running")  # blocked + waiting worker: the manager's
        self.assertEqual(ctx["counts"]["waiting"], 1)
        snap = data.notify_snapshot(ctx)
        self.assertEqual(sorted(n["kind"] for n in snap["needs"].values()), ["approval", "question"])
        self.assertEqual(data.pool_state(ctx), "needs")
        self.merge_to_dev(True)
        with open(os.path.join(self.dir, "ledger.md")) as f:
            self.write("ledger.md", re.sub(r"## Decision queue\n- [^\n]*\n", "## Decision queue\n", f.read()))
        ctx = self.server.gather()
        self.assertEqual(ctx["task_info"][SIDE]["state"], "running")  # only its worker's question is left
        self.assertEqual(ctx["counts"]["waiting"], 0)
        self.assertEqual(data.notify_snapshot(ctx)["needs"], {})
        self.assertEqual(data.pool_state(ctx), "running")  # the tab icon is not red for the manager's work
        tasks = self.server.tasks_page({})
        self.assertIn('href="/tasks?f=waiting">Needs you <span class="num">0</span>', tasks)

    # ---- item 2: no approve row while the manager merges the PR itself

    def test_a_row_with_the_merge_dev_grant_never_asks_for_approval(self):
        ctx = self.server.gather()
        refs = [n["ref"] for n in ctx["needs"] if n["kind"] == "approval"]
        self.assertEqual(refs, ["shop-ui PR #34"])
        self.assertNotIn("PR #35", self.home()[0])
        self.assertNotIn('<li class="need', self.callout(GRANTED))

    def test_merge_to_dev_on_drops_every_approval(self):
        self.merge_to_dev(True)
        ctx = self.server.gather()
        self.assertEqual([n for n in ctx["needs"] if n["kind"] == "approval"], [])
        needs, count = self.home()
        self.assertNotIn("Approve", needs)
        self.assertNotIn("dec-approval", needs)
        self.assertIn(QUEUE_Q, needs)
        self.assertEqual(count, 1)
        side = self.callout(SIDE)
        self.assertNotIn("Approve", side)
        self.assertIn(WORKER_Q, side)

    def test_merge_to_dev_off_keeps_the_approval_as_before(self):
        self.merge_to_dev(False)
        needs, count = self.home()
        self.assertIn('<span class="need-kind k-approval">', needs)
        self.assertIn('value="shop-ui PR #34"', needs)
        self.assertEqual(count, 2)
        self.assertIn('value="approve">Approve</button>', self.callout(SIDE))


class RepoNamesTest(unittest.TestCase):
    """The chip "JOB#2001" opened github.com/example/JOB/pull/2001. The manager writes short
    names (ledger title "JOB - ...", ref "JOB PR #2001"): every PR link and ref uses the full repo name."""
    REPOS = ["shop-jobs", "shop-api", "shop-ui", "shop-core", "overwatch-ui"]

    def test_short_names_in_any_case_resolve(self):
        for name, full in (("JOB", "shop-jobs"), ("job", "shop-jobs"), ("Job-Svc", "shop-jobs"),
                           ("SHOP-JOBS", "shop-jobs"), ("API", "shop-api"),
                           ("api-svc", "shop-api"), ("UI", "shop-ui"), ("ui", "shop-ui"),
                           ("WEB-UI", "shop-ui"), ("shop-ui", "shop-ui")):
            self.assertEqual(data.repo_name(name), full, name)
        self.assertEqual(data.repo_name("overwatch-ui"), "overwatch-ui")
        self.assertEqual(data.repo_name(""), "")
        self.assertEqual(data.pr_url("JOB", 2001), "https://github.com/example/shop-jobs/pull/2001")

    def test_mentions_take_the_full_name(self):
        m = lambda text, default="": [(x["repo"], x["n"]) for x in data.pr_mentions(text, self.REPOS, default)]
        self.assertEqual(m("JOB PR #2001 merged"), [("shop-jobs", 2001)])
        self.assertEqual(m("ui PR #55 open"), [("shop-ui", 55)])
        self.assertEqual(m("https://github.com/example/JOB/pull/2001"), [("shop-jobs", 2001)])
        # in prose a short name is no repo: only right before a PR number
        self.assertEqual(m("the UI reads it, PR #12 open", "shop-core"), [("shop-core", 12)])
        self.assertEqual(m("APP-194 and JOB_NODE_TESTS.md, PR #12", "shop-core"), [("shop-core", 12)])
        self.assertEqual(data.first_repo("see JOB PR #1", self.REPOS), "shop-jobs")

    def test_a_ledger_title_names_the_repo_only_when_it_is_one(self):
        ledger = {"Live sessions": "| title | name | project | last check |\n| --- | --- | --- | --- |\n"
                                   "| JOB - export skips empty orders | w1 | a | 11:20 PR #2001 open |\n"
                                   "| Overwatch UI - homepage | w2 | b | 11:21 PR #77 open |\n"}
        rows = {"a": ("", "shop-ui"), "b": ("", "shop-core")}
        got = data.task_pr_mentions(ledger, rows, [], self.REPOS, lambda n: n if n in rows else "")
        self.assertEqual([(x["repo"], x["n"], x["task"]) for x in got],
                         [("shop-jobs", 2001, "a"), ("shop-core", 77, "b")])
        reg = data.pr_registry(data.pr_mentions("PR #99", self.REPOS, "JOB", "a", strict=True))
        self.assertEqual((reg[0]["repo"], reg[0]["url"]), ("shop-jobs", "https://github.com/example/shop-jobs/pull/99"))

    def test_a_row_without_a_real_repo_never_builds_a_url_without_one(self):
        # "dev redeploy drill" carries "#repo ." and linked github.com/example/pull/10357
        repos = self.REPOS + ["deploy", "shop-deploy"]
        m = lambda text, default: [(x["repo"], x["n"]) for x in data.pr_mentions(text, repos, default)]
        self.assertEqual(m("11:46 started: reads PR #10357, compares GHCR", "."), [("", 10357)])
        self.assertEqual(m("exactly as the owner's deploy PR #10357 did", "."), [("shop-deploy", 10357)])
        self.assertEqual(m("job-svc PR #12 and shop-ui PR #55", "."), [("shop-jobs", 12), ("shop-ui", 55)])
        self.assertEqual(data.pr_url(".", 10357), "")
        self.assertEqual(data.pr_url("", 10357), "")
        self.assertEqual(data.pr_url("shop-deploy", 10357), "https://github.com/example/shop-deploy/pull/10357")
        ledger = {"Live sessions": "| title | name | project | now |\n| --- | --- | --- | --- |\n"
                                   "| Dev redeploy drill - platform PR path | w | drill | 11:46 started: reads PR #10357 |\n"}
        rows = {"drill": ("- dev redeploy drill | g | s | #repo .", ".")}
        bare = data.pr_registry(data.task_pr_mentions(ledger, rows, [], repos, lambda n: n if n in rows else ""))
        self.assertEqual([(p["repo"], p["n"], p["url"]) for p in bare], [("", 10357, "")])
        import views
        chip = views.pr_chip(dict(bare[0], state="open"))
        self.assertNotIn("href", chip)  # plain text, never a broken link
        self.assertIn("#10357", chip)
        # named with its repo elsewhere in the task's sources: the bare mention takes that repo
        both = data.pr_registry(data.task_pr_mentions(ledger, rows, [("drill", "## State\n- reading deploy PR #10357")],
                                                      repos, lambda n: n if n in rows else ""))
        self.assertEqual([(p["repo"], p["url"]) for p in both], [("shop-deploy", "https://github.com/example/shop-deploy/pull/10357")])

    def test_the_old_short_answers_ref_still_answers_the_approval(self):
        line = "- 2026-10-26 11:22 | approval | t | approve | re: JOB PR #2001 | status: pending | status: taken 11:22"
        a = data.answers(line)[0]
        self.assertEqual(a["re"], "shop-jobs PR #2001")
        self.assertIs(data.latest_answer([a], "shop-jobs PR #2001"), a)
        self.assertEqual(data.pr_ref("UI PR #5"), "shop-ui PR #5")
        self.assertEqual(data.pr_ref("queue 10:49"), "queue 10:49")


class ShortRepoPageTest(unittest.TestCase):
    """The whole case end to end: a ledger title "JOB - side" with PR #2001 on a task whose row says another repo."""

    def setUp(self):
        NeedsYouHomeTest.setUp(self)
        with open(os.path.join(self.dir, "ledger.md")) as f:
            text = f.read()
        text = text.replace("| side task | g | 1 | inbox | active, PR #34 open |", "| side task | g | 1 | inbox | active |")
        text = text.replace("| t | wait-run |", "| JOB - side | side-run | abcd1234 | side task | opus | auto | 09:00 | - | "
                                               "11:20 PR #2001 open | g |\n| t | wait-run |")
        self.write("ledger.md", text)
        fake = self.server.bridge
        self.server.bridge = lambda path, body=None, timeout=60: {"prs": {"shop-jobs:2001": pr(2001, "shop-jobs")}} \
            if path.startswith("/prs") else fake(path, body, timeout)

    def tearDown(self):
        NeedsYouHomeTest.tearDown(self)

    write = NeedsYouHomeTest.write
    home = NeedsYouHomeTest.home

    def test_the_chip_links_to_the_full_repo_and_the_form_writes_the_full_ref(self):
        needs, _ = self.home()
        self.assertIn('href="https://github.com/example/shop-jobs/pull/2001"', needs)
        self.assertNotIn("example/JOB", needs)
        self.assertIn('<input type="hidden" name="ref" value="shop-jobs PR #2001">', needs)
        self.server.act_answer_save({"kind": ["approval"], "task": [SIDE], "ref": ["shop-jobs PR #2001"],
                                     "verdict": ["approve"], "note": [""], "back": ["/"]})
        with open(os.path.join(self.dir, "answers.md")) as f:
            self.assertIn("| re: shop-jobs PR #2001 |", f.read())

    def test_an_old_job_answer_line_closes_the_approval(self):
        self.write("answers.md", "# Answers\n\n## Lines\n- 2026-10-26 11:22 | approval | side task | approve | "
                                 "re: JOB PR #2001 | status: pending | status: taken 11:22\n")
        ctx = self.server.gather()
        n = next(x for x in ctx["needs"] if x["kind"] == "approval")
        self.assertEqual(n["ref"], "shop-jobs PR #2001")
        self.assertFalse(n["open"])
        self.assertNotIn("PR #2001", self.home()[0])


if __name__ == "__main__":
    unittest.main()
