"""A task that waits for the owner reads "needs you" everywhere, whatever its row section or worker: a Done row with an open Decision-queue line is waiting on the Tasks list, in the state filter counts, in the
task page header and on the Dashboard (under Running, not Done); once the line is answered it is done again.
Fixture follows the case: "overwatch credentials lock", Done 14:52, worker removed, queue line 14:52; the
stamps are relative to now (Done and queue line 10 minutes ago), as a Done stamp in the future is not "done, 24 h".
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, HERE)
import data  # noqa: E402
import test_task_page  # noqa: E402

TASK = "overwatch credentials lock"
QUEUE = "\n## Decision queue\n- {done} | overwatch credentials lock | Upstream /bug report for claude 2.1.309: file it? " \
        "Recommendation: yes; only the owner can send it.\n"
ANSWERS = "# Answers\n\n## Lines\n- {day} {at} | answer | overwatch credentials lock | yes, file it | re: queue {done} | " \
          "status: pending | status: taken {taken}\n"


def ago(minutes):
    """The local time some minutes back, as the state files write it: (YYYY-MM-DD, HH:MM)."""
    t = datetime.datetime.now() - datetime.timedelta(minutes=minutes)
    return t.strftime("%Y-%m-%d"), t.strftime("%H:%M")


class StateRuleTest(unittest.TestCase):
    def test_an_open_need_wins_over_every_section_and_worker(self):
        p = data.parse_row("- t | g | s | #repo x")
        for section in ("done", "parked", "active"):
            for worker in (True, False):
                self.assertEqual(data.task_state(section, p, worker, [{"open": True}]), "waiting", (section, worker))
        self.assertEqual(data.task_state("done", p, False, []), "done")
        self.assertEqual(data.task_state("done", p, False, None), "done")
        self.assertEqual(data.task_state("parked", p, False, []), "parked")

    def test_a_blocked_flag_alone_never_makes_the_task_wait_for_owner(self):
        # A #blocked row is the manager's to chase; it shows on the task page only
        blocked = data.parse_row("- t | g | s | #repo x #blocked waits for Dana")
        self.assertEqual(data.task_state("active", blocked, False, []), "queued")
        self.assertEqual(data.task_state("active", blocked, True, []), "running")
        self.assertEqual(data.task_state("done", blocked, False, []), "done")


class DoneRowNeedsYouTest(unittest.TestCase):
    """The whole case end to end through gather(): projects.md, ledger.md Decision queue, answers.md. The state dir
    and fake bridge are the task page tests' (borrowed, not inherited, so their tests do not run twice)."""

    def setUp(self):
        test_task_page.TaskPageTest.setUp(self)
        # Done and queued 10 minutes ago, the other row done 50 minutes ago, answered 5 and taken 4 minutes ago
        (day, self.done), (oday, other), self.answered, self.taken = ago(10), ago(50), ago(5), ago(4)[1]
        path = os.path.join(self.dir, "projects.md")
        with open(path) as f:
            text = f.read()
        text = text.replace(
            "## Done (move rows here, newest first)\n",
            "## Done (move rows here, newest first)\n\n- {d} {t} {task} | fix the orphaned lock | inbox | done {d} {t} "
            "| #repo overwatch-ui\n- {od} {ot} other done | finished | s | #repo x\n".format(
                d=day, t=self.done, task=TASK, od=oday, ot=other))
        with open(path, "w") as f:
            f.write(text)
        with open(os.path.join(self.dir, "ledger.md"), "a") as f:
            f.write(QUEUE.format(done=self.done))

    def tearDown(self):
        test_task_page.TaskPageTest.tearDown(self)

    def answer(self):
        with open(os.path.join(self.dir, "answers.md"), "w") as f:
            f.write(ANSWERS.format(day=self.answered[0], at=self.answered[1], done=self.done, taken=self.taken))

    def tasks(self, **q):
        return self.server.tasks_page({k: [v] for k, v in q.items()})

    def row(self, html, name):
        m = re.search(r'<li class="tl-row s-([a-z]+)"><a class="tl-main" href="[^"]*">(?:(?!</li>).)*?'
                      r'<span class="tl-name">{}</span>(?:(?!</li>).)*</li>'.format(re.escape(name)), html, re.S)
        self.assertIsNotNone(m, name)
        return m

    def test_gather_state_is_waiting_while_the_queue_line_is_open(self):
        ctx = self.server.gather()
        self.assertEqual(ctx["task_info"][TASK]["state"], "waiting")
        self.assertEqual(ctx["task_info"]["other done"]["state"], "done")
        self.assertNotIn(TASK, ctx["done_recent"])
        self.assertEqual(ctx["stats"]["done_24h"], 1)

    def test_tasks_list_row_reads_needs_you_and_the_filter_counts_it(self):
        html = self.tasks()
        row = self.row(html, TASK)
        self.assertEqual(row.group(1), "waiting")
        self.assertIn('<span class="tl-state">needs you</span>', row.group(0))
        self.assertIn("dot-waiting", row.group(0))
        self.assertIn('href="/tasks?f=waiting">Needs you <span class="num">1</span>', html)
        self.assertIn('href="/tasks?f=done">Done <span class="num">1</span>', html)
        waiting = self.tasks(f="waiting")
        names = re.findall(r'<span class="tl-name">([^<]+)</span>', waiting.split('data-live="tasks"')[1])
        self.assertEqual(names, [TASK])
        done = self.tasks(f="done")
        self.assertNotIn(">{}<".format(TASK), done.split('data-live="tasks"')[1])

    def test_task_page_header_word_is_needs_you(self):
        html = self.server.task_page({}, data.slug(TASK))
        head = html.split("<main")[1]
        self.assertIn('<span class="state s-waiting"><span class="dot dot-waiting" aria-hidden="true"></span>needs you</span>',
                      head)
        self.assertNotIn('<span class="state s-done">', head)

    def test_dashboard_lists_it_under_running_not_done(self):
        html = self.server.dashboard_page({})
        running = html.split('data-live="running"')[1]
        self.assertEqual(self.row(running, TASK).group(1), "waiting")
        self.assertNotIn('data-live="done"', html)  # the Dashboard lists no finished work; Tasks does
        self.assertNotIn(">other done<", html)
        self.assertIn(">other done<", self.tasks(f="done").split('data-live="tasks"')[1])

    def test_answered_line_returns_it_to_done_everywhere(self):
        self.answer()
        ctx = self.server.gather()
        self.assertEqual(ctx["task_info"][TASK]["state"], "done")
        self.assertIn(TASK, ctx["done_recent"])
        html = self.tasks()
        self.assertEqual(self.row(html, TASK).group(1), "done")
        self.assertIn('href="/tasks?f=waiting">Needs you <span class="num">0</span>', html)
        self.assertIn('href="/tasks?f=done">Done <span class="num">2</span>', html)
        page = self.server.task_page({}, data.slug(TASK)).split("<main")[1]
        self.assertIn('<span class="state s-done">', page)

    def test_removed_queue_line_returns_it_to_done(self):
        path = os.path.join(self.dir, "ledger.md")
        with open(path) as f:
            text = f.read()
        queue = QUEUE.format(done=self.done)
        self.assertIn(queue, text)
        with open(path, "w") as f:
            f.write(text.replace(queue, "\n## Decision queue\n"))
        self.assertEqual(self.server.gather()["task_info"][TASK]["state"], "done")


if __name__ == "__main__":
    unittest.main()
