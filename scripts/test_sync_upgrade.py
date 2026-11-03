import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("sync_upgrade", Path(__file__).with_name("sync-mainnet-upgrade.py"))
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class UpgradeTests(unittest.TestCase):
    def test_upgrade_requires_exact_marker_and_boundary(self):
        height = 28366100
        marker = {"name": "3.21.0", "height": height}
        self.assertFalse(sync.upgrade_ready({}, height, True))
        self.assertFalse(sync.upgrade_ready(marker, height - 2, True))
        self.assertTrue(sync.upgrade_ready(marker, height - 1, True))
        self.assertTrue(sync.upgrade_ready(marker, 0, False))
        for wrong in [{"name": "3.22.0", "height": height},
                      {"name": "3.21.0", "height": 0},
                      {"name": "3.21.0", "height": "invalid"}]:
            self.assertFalse(sync.upgrade_ready(wrong, height, False))

    def test_ready_requires_recent_post_upgrade_state_and_finished_sync(self):
        height = 28366100
        status = {"catching_up": False, "latest_block_height": str(height),
                  "latest_block_time": datetime.now(timezone.utc).isoformat()}
        self.assertTrue(sync.node_is_current(status, height))
        self.assertFalse(sync.node_is_current(status | {"catching_up": True}, height))
        self.assertFalse(sync.node_is_current(status | {"latest_block_height": str(height - 1)}, height))
        stale = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
        self.assertFalse(sync.node_is_current(status | {"latest_block_time": stale}, height))
        self.assertFalse(sync.node_is_current(None, height))


if __name__ == "__main__":
    unittest.main()
