"""The bridge's capacity verdict counts the pool's workers without the dev redeploy worker, as bin/capacity.sh does
."""
import example_env  # noqa: F401  before app/ and bridge/
import importlib
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bridge"))


class CapacityRedeployTest(unittest.TestCase):
    def setUp(self):
        import ow_bridge
        self.b = importlib.reload(ow_bridge)
        self.b.log = lambda msg: None
        self.b.run = lambda argv, timeout=60, env=None, stdin=None: (0, "Mach Virtual Memory Statistics: (page size of 16384 bytes)\nPages free: 65536.\n", "")
        self.b.agents = lambda all_=False: [{"name": "overwatch", "kind": "interactive", "status": "idle"}] + \
            [{"name": "w%d" % i, "kind": "background", "status": "busy"} for i in range(7)] + \
            [{"name": "ow-redeploy-0942", "kind": "background", "status": "busy"}]

    def test_seven_workers_and_a_redeploy_leave_a_slot_free(self):
        os.environ["OW_MAX_WORKERS"] = "8"
        try:
            text = self.b.capacity_text()
        finally:
            os.environ.pop("OW_MAX_WORKERS", None)
        self.assertIn("sessions=9 workers=7 max_workers=8", text)
        self.assertNotIn("workers 7 >= 8", text)


if __name__ == "__main__":
    unittest.main()
