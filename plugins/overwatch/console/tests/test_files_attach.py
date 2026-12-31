"""Any file goes to the manager from the Dashboard prompt: stored as is under attachments/
with a cleaned copy of its name, its host path in the inbox line, shown as a named chip, never opened by the UI, pruned
with the images.
Run: python3 -m unittest discover -s tests"""

import example_env  # noqa: F401  before app/ and bridge/
import datetime
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import statefiles as sf  # noqa: E402
import views  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
NOW = datetime.datetime(2026, 10, 24, 14, 57, 28)


class SaveFileTest(unittest.TestCase):
    def setUp(self):
        self.state = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.state)

    def test_a_file_is_stored_as_is_with_its_cleaned_name(self):
        name = sf.save_attachment(self.state, b"line 1\nline 2\n", NOW, file_name="build output (1).log")
        self.assertEqual(name, "2026-10-24/145728-1-build-output-1-.log")
        with open(os.path.join(self.state, "attachments", name), "rb") as f:
            self.assertEqual(f.read(), b"line 1\nline 2\n")
        self.assertEqual(sf.check_attachments(self.state, [name], "/host/state"),
                         ["/host/state/attachments/" + name])

    def test_an_image_keeps_the_image_name_even_when_sent_as_a_file(self):
        self.assertEqual(sf.save_attachment(self.state, PNG, NOW, file_name="x.png"), "2026-10-24/145728-1.png")

    def test_refusals(self):
        with self.assertRaisesRegex(sf.StateError, "only PNG"):
            sf.save_attachment(self.state, b"text", NOW)  # a non-image without a name: the old image-only path
        with self.assertRaisesRegex(sf.StateError, "25 MB"):
            sf.save_attachment(self.state, b"x" * (sf.MAX_FILE + 1), NOW, file_name="big.bin")
        with self.assertRaisesRegex(sf.StateError, "empty"):
            sf.save_attachment(self.state, b"", NOW, file_name="a.txt")

    def test_names_are_cleaned(self):
        for raw, want in (("../../etc/passwd", "passwd"), (".env", "env"), ("a|b,c.txt", "a-b-c.txt"), ("---", "file"),
                          ("C:\\x\\y.log", "y.log"), ("_hidden", "hidden"), ("é.txt", "txt"), ("x" * 200, "x" * 80)):
            self.assertEqual(sf.safe_file_name(raw), want)
            self.assertRegex("2026-10-24/145728-1-" + want, sf.FILE_NAME)

    def test_check_refuses_a_missing_file_a_link_and_a_foreign_name(self):
        with self.assertRaisesRegex(sf.StateError, "missing"):
            sf.check_attachments(self.state, ["2026-10-24/145728-1-gone.txt"], "/h")
        d = os.path.join(self.state, "attachments", "2026-10-24")
        os.makedirs(d)
        os.symlink("/etc/hosts", os.path.join(d, "145728-1-hosts"))
        with self.assertRaisesRegex(sf.StateError, "missing"):
            sf.check_attachments(self.state, ["2026-10-24/145728-1-hosts"], "/h")
        for bad in ("../x.txt", "2026-10-24/../../x", "2026-10-24/notes.txt", "2026-10-24/145728-1-a|b"):
            with self.assertRaisesRegex(sf.StateError, "bad attachment name"):
                sf.check_attachments(self.state, [bad], "/h")


class PruneFileTest(unittest.TestCase):
    def test_old_sent_files_go_with_the_images_and_other_files_stay(self):
        import server  # noqa: E402
        state = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, state)
        d = os.path.join(state, "attachments", "2026-08-01")
        os.makedirs(d)
        for n in ("101010-1.png", "101010-1-report.pdf", "README"):
            with open(os.path.join(d, n), "wb") as f:
                f.write(b"x")
        gone = server.prune_attachments(state, days=30, now=NOW)
        self.assertEqual(gone, 2)
        self.assertEqual(os.listdir(d), ["README"])  # not ours: never deleted


class FileChipTest(unittest.TestCase):
    def test_a_sent_file_is_a_named_chip_and_never_a_link(self):
        html = views.attach_list(["/s/attachments/2026-10-24/145728-1.png", "/s/attachments/2026-10-24/145728-1-spec-v2.pdf"], "/s")
        self.assertEqual(html.count("data-img-open"), 1)  # only the image opens over the page
        chip = html.split('<span class="attach-file"')[1]
        self.assertIn("<span>spec-v2.pdf</span>", chip)
        self.assertNotIn("href", chip)

    def test_only_the_dashboard_prompt_takes_any_file_and_says_nothing_about_it(self):
        dash = views.attach_controls(any_file=True)
        self.assertIn("data-attach-any", dash)
        self.assertNotIn("accept=", dash)
        other = views.attach_controls()
        self.assertIn('accept="image/png,image/jpeg,image/webp"', other)
        self.assertNotIn("data-attach-any", other)
        for word in ("drag", "drop here", "Drop"):
            self.assertNotIn(word, views.attach_tray())


if __name__ == "__main__":
    unittest.main()
