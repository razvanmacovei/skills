"""dream.sh: a whole run on a made-up memory, and the one memory that worktrees and subfolders share."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DREAM = os.path.join(ROOT, "skills", "dream", "dream.sh")


class Dream(unittest.TestCase):
    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.repo = os.path.join(self.dir, "shop")
        self.git("init", "-q", "-b", "main", self.repo, cwd=self.dir)
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "x")
        self.memory = os.path.join(self.dir, "home", ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", self.repo), "memory")
        os.makedirs(self.memory)
        for name, text in (("MEMORY.md", "- [A](a_note.md)\n"), ("a_note.md", "old\n"), ("b_note.md", "alone\n")):
            with open(os.path.join(self.memory, name), "w") as f:
                f.write(text)

    def git(self, *args, cwd=None):
        subprocess.run(["git", *args], cwd=cwd or self.repo, check=True, capture_output=True)

    def dream(self, *args, cwd=None, **more):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "DREAM", "GIT_"))}
        env.update(HOME=os.path.join(self.dir, "home"), **more)
        p = subprocess.run(["bash", DREAM, *args], cwd=cwd or self.repo, env=env, capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stderr), (0, ""), p.stdout)
        return p.stdout

    def test_worktrees_and_subfolders_share_the_memory_of_the_repository(self):
        sub, tree = os.path.join(self.repo, "a b"), os.path.join(self.repo, ".claude", "worktrees", "w")
        os.makedirs(sub)
        self.git("worktree", "add", "-q", "-b", "w", tree)
        for cwd in (self.repo, sub, tree):
            self.assertIn("memory:  " + self.memory + "\n", self.dream("paths", cwd=cwd))
        odd = os.path.join(self.dir, "film \u0103")
        os.makedirs(odd)
        for locale in ("C", "C.UTF-8"):
            self.assertIn("-film--/memory\n", self.dream("paths", cwd=odd, LC_ALL=locale))
        self.assertIn("memory:  /elsewhere\n", self.dream("paths", DREAM_MEM="/elsewhere"))
        self.assertIn("memory:  " + self.dir + "/conf/projects/", self.dream("paths", CLAUDE_CONFIG_DIR=self.dir + "/conf"))

    def test_a_run_and_the_scan_after_it(self):
        first = self.dream("scan")
        self.assertIn("last run: never", first)
        self.assertRegex(first, r"orphans, in no index \(1\):\n  b_note\.md")
        self.dream("snapshot")
        state = os.path.join(os.path.dirname(self.memory), "dream")
        with open(os.path.join(state, "staging", "a_note.md"), "w") as f:
            f.write("new\n")
        with open(os.path.join(state, "verified.new"), "w") as f:
            f.write("a_note.md\n")
        self.assertIn("applied 1, already in place 0, conflicts 0", self.dream("apply"))
        self.dream("finish")
        again = self.dream("scan")
        self.assertRegex(again, r"last run: \d{4}-\d\d-\d\d \(0 days ago\)")
        self.assertRegex(again, r"scope rotation[^\n]*\n  b_note\.md\n  a_note\.md")
        with open(os.path.join(self.memory, "a_note.md")) as f:
            self.assertEqual(f.read(), "new\n")


if __name__ == "__main__":
    unittest.main()
