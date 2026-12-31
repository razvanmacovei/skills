"""ow link: the command for the terminal starts the plugin that is switched on."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

OW = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "ow")


class Link(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home)
        self.env = dict(os.environ, HOME=self.home)
        plugins = {}
        for market in ("old", "new"):
            folder = os.path.join(self.home, market)
            os.makedirs(os.path.join(folder, "bin"))
            with open(os.path.join(folder, "bin", "ow"), "w") as f:
                f.write("#!/bin/bash\necho {} \"$@\"\n".format(market))
            os.chmod(os.path.join(folder, "bin", "ow"), 0o755)
            plugins["overwatch@" + market] = [{"installPath": folder}]
        os.makedirs(os.path.join(self.home, ".claude", "plugins"))
        self.write("plugins/installed_plugins.json", {"plugins": plugins})
        subprocess.run(["bash", OW, "link"], env=self.env, check=True, capture_output=True)

    def write(self, name, what):
        with open(os.path.join(self.home, ".claude", name), "w") as f:
            json.dump(what, f)

    def ow(self):
        return subprocess.run([os.path.join(self.home, ".local", "bin", "ow"), "help"], env=self.env, capture_output=True, text=True).stdout

    def test_the_one_switched_on_wins(self):
        for on in ("old", "new"):
            self.write("settings.json", {"enabledPlugins": {"overwatch@old": on == "old", "overwatch@new": on == "new"}})
            self.assertEqual(self.ow(), on + " help\n")

    def test_without_settings_or_plugins(self):
        self.assertEqual(self.ow(), "old help\n")
        self.write("plugins/installed_plugins.json", {})
        self.assertIn("usage: ow", self.ow())


if __name__ == "__main__":
    unittest.main()
