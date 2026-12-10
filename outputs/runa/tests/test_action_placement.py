import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from desktop_geometry import place_action


class ActionPlacement(unittest.TestCase):
    def test_right_screen_edge_selects_left_hand_without_moving(self):
        self.assertEqual(place_action((820,380),200,(60,10,250,180),(0,0,1020,760),(0,820),()),(-1,820,False))

    def test_obstruction_can_be_cleared_by_sliding_along_same_ledge(self):
        # Both hands overlap the blocker at the initial position.
        side,x,compact=place_action((200,100),100,(20,0,120,90),(0,0,900,700),(60,340),((215,110,24,80),))
        self.assertFalse(compact)
        self.assertNotEqual(x,200)
        self.assertLessEqual(abs(x-200),55)

    def test_tall_gesture_in_shallow_space_uses_compact_variant(self):
        side,x,compact=place_action((10,0),100,(-20,-24,145,120),(0,0,600,700),(0,100),())
        self.assertTrue(compact)
