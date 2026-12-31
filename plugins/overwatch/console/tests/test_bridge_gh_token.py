"""The bridge's gh calls carry a GitHub token even under launchd, where the shell's GH_TOKEN is absent: gh_env reads
the keychain's github.com password once through `git credential fill` and hands it to gh in its environment only
."""
import example_env  # noqa: F401  before app/ and bridge/
import importlib
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bridge"))


class GhTokenTest(unittest.TestCase):
    def setUp(self):
        import ow_bridge
        self.b = importlib.reload(ow_bridge)
        self.b.log = lambda msg: None
        self.b.ENV = {k: v for k, v in self.b.ENV.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")}
        self.b._GH_ENV = None
        self.b.PR_CACHE.clear()
        self.calls = []

    def runner(self, gh_answers):
        answers = list(gh_answers)

        def run(argv, timeout=60, env=None, stdin=None):
            self.calls.append((argv, env, stdin))
            if argv[:3] == [self.b.GIT, "credential", "fill"]:
                self.assertEqual(env.get("GIT_TERMINAL_PROMPT"), "0")  # never a prompt under launchd
                self.assertEqual(stdin, "protocol=https\nhost=github.com\n\n")
                return 0, "protocol=https\nhost=github.com\nusername=u\npassword=ghp_secret\n", ""
            return answers.pop(0)
        self.b.run = run

    def test_gh_gets_the_keychain_token_when_the_process_has_none(self):
        self.runner([(0, json.dumps({"number": 1472, "state": "MERGED", "title": "t", "url": "u"}), "")])
        res = self.b.pr_view("shop-jobs", 1472)
        self.assertEqual(res["state"], "MERGED")
        gh = [c for c in self.calls if c[0][0] == self.b.GH]
        self.assertEqual(len(gh), 1)
        self.assertEqual(gh[0][1].get("GH_TOKEN"), "ghp_secret")
        self.assertNotIn("ghp_secret", json.dumps(res))  # the token never leaves the environment
        self.b.pr_view("shop-jobs", 1472)
        self.assertEqual(len([c for c in self.calls if "credential" in c[0]]), 1)  # read once, cached

    def test_an_auth_failure_re_reads_the_token_and_retries_once(self):
        self.runner([(1, "", "gh: To get started with GitHub CLI, please run: gh auth login\nAlternatively, populate the "
                             "GH_TOKEN environment variable with a GitHub API authentication token."),
                     (0, json.dumps({"number": 7, "state": "OPEN", "title": "t", "url": "u"}), "")])
        res = self.b.pr_view("shop-jobs", 7)
        self.assertEqual(res["state"], "OPEN")
        self.assertEqual(len([c for c in self.calls if c[0][0] == self.b.GH]), 2)
        self.assertEqual(len([c for c in self.calls if "credential" in c[0]]), 2)  # refreshed after the failure

    def test_a_shell_token_is_kept_as_is(self):
        self.b.ENV = dict(self.b.ENV, GH_TOKEN="from-shell")
        self.runner([(0, json.dumps({"number": 2, "state": "OPEN", "title": "t", "url": "u"}), "")])
        self.b.pr_view("shop-jobs", 2)
        self.assertEqual([c for c in self.calls if "credential" in c[0]], [])
        self.assertEqual([c for c in self.calls if c[0][0] == self.b.GH][0][1].get("GH_TOKEN"), "from-shell")


if __name__ == "__main__":
    unittest.main()
