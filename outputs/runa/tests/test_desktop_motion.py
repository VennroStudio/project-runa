"""Regression cases for geometry acknowledgements and intentional cursor input."""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from companion import Companion
from playful_exit import PlayfulExit
from roaming import Walk


class Landing(unittest.TestCase):
    def settle(self, delta):
        target = (49, 1504, 308, 416)
        app = Mock()
        app.playful_exit = PlayfulExit(app)
        app.floor_target = target
        app.floor_retry = 0.15
        app.floor_deadline = 0.30
        app.window.get_size.return_value = target[2:]
        app.window.get_position.return_value = (target[0]+delta, target[1])
        app.workspace_entry = None
        app.leisure.busy = False
        app.layout = [(0, 0, 1080, 1920)]
        times = (.01,.16,.31,.4)
        with patch("companion.time.monotonic",side_effect=times):
            for _ in times:
                Companion.walk_frame(app,None,None)
        return app

    def test_rounding_does_not_block_walk(self):
        app=self.settle(1)
        self.assertIsNone(app.floor_target)
        app.window.get_window.return_value.move_resize.assert_not_called()
        self.assertEqual(app.walk.step.call_count,4)

    def test_clamped_geometry_releases_walk_and_only_retries_once(self):
        app=self.settle(8)
        self.assertIsNone(app.floor_target)
        self.assertEqual(app.window.get_window.return_value.move_resize.call_count,1)
        self.assertGreaterEqual(app.walk.step.call_count,2)


if __name__ == '__main__':unittest.main()
