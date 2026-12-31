"""Tests for v4: a task and its worker are one thing (state, naming, last console line), PR attribution from
task sources only, Add as task, and escaping in the new views.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import data  # noqa: E402
import views  # noqa: E402

REPOS = ["shop-ui", "shop-api", "shop-jobs"]
PROJECTS = """# Projects

## Active

- create route | relax the create route after api-svc #3888 lands | the owner | #repo shop-ui

## Parked by the owner

## Done (move rows here, newest first)

- 2026-10-22 23:36 po list | list at warehouses:manage | the owner | #repo shop-api (done: shop-api PR #3888 merged)
"""


class TaskStateTest(unittest.TestCase):
    def test_states(self):
        p = data.parse_row("- t | g | s | #repo x")
        blocked = data.parse_row("- t | g | s | #repo x #blocked waits for Dana")
        self.assertEqual(data.task_state("done", p, True, []), "done")
        self.assertEqual(data.task_state("done", p, False, ["q"]), "waiting")  # an open need wins over the section
        self.assertEqual(data.task_state("parked", p, True, []), "parked")
        self.assertEqual(data.task_state("active", p, True, ["q"]), "waiting")
        self.assertEqual(data.task_state("active", blocked, False, []), "queued")  # the manager chases a block (2026-10-26)
        self.assertEqual(data.task_state("active", p, True, []), "running")
        self.assertEqual(data.task_state("active", p, False, []), "queued")

    def test_worker_names(self):
        self.assertEqual(data.worker_name("po list at warehouses:manage"), "po-list-at-warehouses-ma")
        self.assertEqual(data.worker_name("overwatch ui v4"), "overwatch-ui-v4")
        self.assertEqual(data.worker_name("a  -- b"), "a-b")
        self.assertNotIn(data.worker_name("x" * 23 + " y")[-1:], "-")
        names = ["overwatch ui v4", "po list"]
        self.assertEqual(data.worker_task("overwatch-ui-v4", names), "overwatch ui v4")
        self.assertEqual(data.worker_task("overwatch-ui-v4-2", names), "overwatch ui v4")
        self.assertEqual(data.worker_task("api-svc-po-list-gate", names), "")
        self.assertEqual(data.next_free_name("abc", set()), "abc")
        self.assertEqual(data.next_free_name("abc", {"abc", "abc-2"}), "abc-3")
        long = "a" * 24
        self.assertEqual(len(data.next_free_name(long, {long})), 24)

    def test_last_line_skips_results(self):
        evs = [{"kind": "said", "text": "**Done** with `x`"}, {"kind": "tool", "tool": "Bash", "desc": "Run tests", "text": "make"},
               {"kind": "result", "text": "ok"}]
        self.assertEqual(data.last_line(evs), "Run tests")
        self.assertEqual(data.last_line(evs[:1]), "Done with x")
        self.assertEqual(data.last_line([]), "")

    def test_strip_shas(self):
        self.assertEqual(data.strip_shas("PR #1436 merged to dev as e4f2f24e; CI run 39845667274"),
                         "PR #1436 merged to dev; CI run 39845667274")
        self.assertEqual(data.strip_shas("head e40f5df3) review"), "review")
        self.assertEqual(data.strip_shas("deadbeef and abcdefab stay"), "deadbeef and abcdefab stay")


class TaskPrAttributionTest(unittest.TestCase):
    def mentions(self, ledger, rows, journals):
        names = list(rows)
        match = lambda n: n if n in names else ""
        return data.pr_registry(data.task_pr_mentions(ledger, rows, journals, REPOS, match))

    def test_digest_notify_and_decisions_are_never_read(self):
        ledger = {"Since-last-visit digest": "- 2026-10-22: api-svc PR #3807 and web-ui #1400, job PR #1352 handoff, do not merge",
                  "Notify log": "- 2026-10-22 21:00 shop-ui PR #1400 open", "Roster": "", "Live sessions": ""}
        rows = {"po list": ("- po list | g | s | #repo shop-api (done: shop-api PR #3888 merged)", "shop-api")}
        reg = self.mentions(ledger, rows, [])
        self.assertEqual([(e["repo"], e["n"]) for e in reg], [("shop-api", 3888)])

    def test_goal_dependencies_and_bare_numbers_do_not_belong_to_the_task(self):
        rows = {"create route": ("- create route | relax after api-svc #3888 lands, see PR #3888 | the owner | #repo shop-ui",
                                 "shop-ui")}
        journal = ("# j\n## State\n- PR https://github.com/example/shop-ui/pull/2007 OPEN (merged dev after #2005 landed)\n"
                   "## Done\n- 21:00 follow-up for PR #1432\n- 21:05 PR-READY create route PR #2010\n")
        reg = self.mentions({}, rows, [("create route", journal)])
        self.assertEqual(sorted(e["n"] for e in reg), [2007, 2010])
        self.assertTrue(all(e["tasks"] == ["create route"] for e in reg))
        self.assertEqual({e["repo"] for e in reg}, {"shop-ui"})

    def test_ledger_rows_are_task_sources(self):
        ledger = {"Live sessions": "| title | name | project | last check |\n| --- | --- | --- | --- |\n"
                                   "| shop-api - x | w | po list | 23:32 PR #3888 PR-READY |",
                  "Roster": "| project | status |\n| --- | --- |\n| po list | active, PR #3890 open |"}
        rows = {"po list": ("- po list | g | s | #repo shop-api", "shop-api")}
        reg = self.mentions(ledger, rows, [])
        self.assertEqual(sorted(e["n"] for e in reg), [3888, 3890])


class NewTaskTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, "projects.md"), "w") as f:
            f.write(PROJECTS)
        os.environ["OW_STATE"] = self.dir
        import importlib
        import server
        self.server = importlib.reload(server)
        self.calls = []

        def fake_bridge(path, body=None, timeout=60):
            self.calls.append(path)
            if path == "/repos":
                return {"repos": [{"name": "shop-ui", "path": "/r/shop-ui"}]}
            if path == "/launch":
                raise self.server.UserError("a live session is already named " + body["name"])
            return {}
        self.server.bridge = fake_bridge
        self.server._repos_cache.update(at=0.0, repos=[])

    def tearDown(self):
        shutil.rmtree(self.dir)
        os.environ.pop("OW_STATE", None)

    def read(self):
        with open(os.path.join(self.dir, "projects.md")) as f:
            return f.read()

    def test_add_as_task_names_the_session_on_the_row(self):
        loc = self.server.act_task_new({"name": ["new thing"], "worker": ["new-thing-x"], "repo": ["shop-ui"]})
        self.assertTrue(loc.startswith("/task/new-thing"))
        row = next(l for l in self.read().split("\n") if l.startswith("- new thing"))
        self.assertTrue(row.startswith("- new thing | new thing |  | #repo shop-ui (worker new-thing-x, added from the UI "))
        self.assertEqual(data.row_workers(data.parse_row(row)), ["new-thing-x"])
        self.assertEqual(self.calls, [])  # nothing is launched

    def test_add_as_task_refuses_a_bad_session_name(self):
        with self.assertRaises(self.server.UserError):
            self.server.act_task_new({"name": ["x"], "worker": ["bad) | name"]})
        self.assertEqual(self.read(), PROJECTS)

    def test_duplicate_name_is_refused(self):
        with self.assertRaises(self.server.UserError):
            self.server.act_task_new({"name": ["Create Route"], "worker": ["create-route"]})
        self.assertEqual(self.read(), PROJECTS)


class ViewsTest(unittest.TestCase):
    def test_task_line_and_orphan_escape(self):
        bad = "<img src=x onerror=alert(1)>"
        p = data.parse_row("- {} | g | s | #repo x".format(bad))
        w = {"name": bad, "started": None, "last": bad, "status": "working", "prs": []}
        ctx = {"tasks": {p["project"]: {"p": p, "section": "active", "row": ""}},
               "task_info": {p["project"]: {"state": "running", "workers": [w], "needs": [], "prs": []}}}
        self.assertNotIn("<img", views.task_line(ctx, p["project"]))
        self.assertNotIn("<img", views.orphan_line(w))
        self.assertIn('class="tl-state">running', views.task_line(ctx, p["project"]))


if __name__ == "__main__":
    unittest.main()
