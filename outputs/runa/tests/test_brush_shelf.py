import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


class BrushShelf(unittest.TestCase):
    def shelf(self,visible,origin=(180,201)):
        from desktop_geometry import brush_shelf
        return brush_shelf(visible,5,origin,(200,300),(0,0,1000,800))

    def test_support_owns_contact_and_blockers_split_visible_intervals(self):
        shelf=self.shelf([(4,(180,411,200,100)),(5,(80,500,700,200)),(6,(278,437,36,33))])
        self.assertEqual(shelf,{'id':5,'origin':-100,'row':299,'spans':[[0,98],[134,200]]})

    def test_point_on_moving_window_keeps_window_relative_coordinate(self):
        before=self.shelf([(5,(80,500,700,200))])
        after=self.shelf([(5,(101,490,700,200))])
        self.assertEqual(after['origin']-before['origin'],21)
        self.assertEqual(after['row']-before['row'],-10)

    def test_removed_covered_and_offscreen_edges_cannot_hold_a_brush(self):
        for windows in ([],[(5,(80,500,700,200)),(6,(70,490,720,20))],[(5,(80,-12,700,200))]):
            self.assertIsNone(self.shelf(windows))
