"""Format-preservation tests for app/statefiles.py. Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import statefiles as sf  # noqa: E402

PROJECTS = """# Projects (the owner's master list)

Row format:
`- <project> | <goal> | <source> | <tags>`

Tags:
- `#blocked <why>`: no slot until the owner clears it

## Active

- job catalog seed | seed the catalog | the owner 2026-10-22 | #repo shop-jobs

## Parked by the owner

## Done (move rows here, newest first)

- 2026-10-21 old row | old goal | src | #repo x (flag: exhausted)
"""

DECISIONS = """# Decisions (append-only)

Format: `- YYYY-MM-DD | <project or ALL> | <decision>`

## Standing rules

- 2026-10-21 | ALL | rule one

## Answers
- 2026-10-21 | ALL | answer one
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.projects = os.path.join(self.dir, "projects.md")
        self.decisions = os.path.join(self.dir, "decisions.md")
        with open(self.projects, "w") as f:
            f.write(PROJECTS)
        with open(self.decisions, "w") as f:
            f.write(DECISIONS)

    def text(self, path):
        with open(path) as f:
            return f.read()


class ProjectsTest(Base):
    ROW = "- ui test row | prove the UI | journal | #repo overwatch-ui #model sonnet"

    def test_add_then_delete_restores_the_exact_bytes(self):
        for section in ("active", "parked", "done"):
            sf.projects_add(self.projects, section, self.ROW)
            rows = sf.parse_projects(sf.read_lines(self.projects))[section]["rows"]
            added = [r for r in rows if "ui test row" in r]
            self.assertEqual(len(added), 1, section)
            sf.projects_delete(self.projects, section, added[0])
            self.assertEqual(self.text(self.projects), PROJECTS, section)

    def test_add_to_active_appends_after_last_row(self):
        sf.projects_add(self.projects, "active", self.ROW)
        lines = self.text(self.projects).split("\n")
        i = lines.index(self.ROW)
        self.assertTrue(lines[i - 1].startswith("- job catalog seed"))
        self.assertEqual(lines[i + 1], "")
        self.assertEqual(lines[i + 2], "## Parked by the owner")

    def test_add_to_empty_parked_keeps_blank_lines_around(self):
        sf.projects_add(self.projects, "parked", self.ROW)
        self.assertIn("## Parked by the owner\n\n" + self.ROW + "\n\n## Done", self.text(self.projects))

    def test_move_to_done_dates_it_and_puts_it_first(self):
        row = "- job catalog seed | seed the catalog | the owner 2026-10-22 | #repo shop-jobs"
        sf.projects_move(self.projects, "active", row, "done")
        done = sf.parse_projects(sf.read_lines(self.projects))["done"]["rows"]
        self.assertEqual(done[0], "- {} job catalog seed | seed the catalog | the owner 2026-10-22 | #repo shop-jobs".format(sf.today()))
        self.assertIn("## Active\n\n## Parked by the owner", self.text(self.projects))

    def test_move_out_of_done_and_back_round_trips(self):
        row = "- 2026-10-21 old row | old goal | src | #repo x (flag: exhausted)"
        sf.projects_move(self.projects, "done", row, "parked")
        parked = sf.parse_projects(sf.read_lines(self.projects))["parked"]["rows"]
        self.assertEqual(parked, ["- old row | old goal | src | #repo x (flag: exhausted)"])
        self.assertIn("## Done (move rows here, newest first)\n", self.text(self.projects))

    def test_move_out_of_done_strips_the_managers_date_and_time(self):
        row = "- 2026-10-24 10:18 timed row | goal | src | #repo x"
        with open(self.projects, "a") as f:
            f.write(row + "\n")
        self.assertEqual(sf.projects_move(self.projects, "done", row, "active"), "- timed row | goal | src | #repo x")
        self.assertIn("- timed row | goal | src | #repo x", sf.parse_projects(sf.read_lines(self.projects))["active"]["rows"])
        moved = sf.projects_move(self.projects, "active", "- timed row | goal | src | #repo x", "done")
        self.assertEqual(moved, "- {} timed row | goal | src | #repo x".format(sf.today()))

    def test_flag_appends_note(self):
        row = "- job catalog seed | seed the catalog | the owner 2026-10-22 | #repo shop-jobs"
        sf.projects_flag(self.projects, "active", row, "premise wrong")
        self.assertIn(row + " (flag: premise wrong)\n", self.text(self.projects))

    def test_stale_row_is_refused_and_file_untouched(self):
        with self.assertRaises(sf.StateError):
            sf.projects_delete(self.projects, "active", "- not there | x | y | z")
        self.assertEqual(self.text(self.projects), PROJECTS)

    def test_row_fields_reject_pipes_and_join_lines(self):
        with self.assertRaises(sf.StateError):
            sf.build_row("a|b", "goal", "src", "")
        self.assertEqual(sf.build_row("p", "line one\nline two", "s", "#repo r"), "- p | line one line two | s | #repo r")

    def test_build_tags(self):
        tags = sf.build_tags(repo="shop-jobs", grants=["merge-dev", "staging"], model="fable",
                             blocked="waits on PR 1", todo="2026-11-01", extra="#shared-ok")
        self.assertEqual(tags, "#repo shop-jobs #grant merge-dev #grant staging #model fable "
                               "#blocked waits on PR 1 #todo @2026-11-01 #shared-ok")
        with self.assertRaises(sf.StateError):
            sf.build_tags(grants=["deploy-prod"])


class DecisionsTest(Base):
    def test_append_goes_at_end_of_answers(self):
        entry = sf.decisions_append(self.decisions, "overwatch-ui", "test decision")
        self.assertEqual(entry, "- {} | overwatch-ui | test decision".format(sf.today()))
        self.assertEqual(self.text(self.decisions), DECISIONS.rstrip("\n") + "\n" + entry + "\n")

    def test_append_without_answers_section_creates_it(self):
        with open(self.decisions, "w") as f:
            f.write("# Decisions\n\n## Standing rules\n- 2026-10-21 | ALL | r\n")
        sf.decisions_append(self.decisions, "", "x")
        self.assertTrue(self.text(self.decisions).endswith("## Answers\n- {} | ALL | x\n".format(sf.today())))


class BrowseTest(Base):
    def test_path_traversal_refused(self):
        os.mkdir(os.path.join(self.dir, "journals"))
        for bad in ("../projects.md", ".hidden", "a/b"):
            with self.assertRaises(sf.StateError):
                sf.read_browse(self.dir, "journals", bad)
        with self.assertRaises(sf.StateError):
            sf.list_dir(self.dir, "..")


if __name__ == "__main__":
    unittest.main()
