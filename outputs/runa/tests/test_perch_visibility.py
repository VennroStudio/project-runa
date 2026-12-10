import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from roaming import Walk


class PerchVisibility(unittest.TestCase):
    def setUp(self):
        self.app=SimpleNamespace(window=Mock(),js=lambda *_:None,ledge_extra=.44,
                                 avatar_bounds={"pose":"sit","face":[70,105,130,165]})
        display=self.app.window.get_display.return_value
        display.get_monitor_at_point.return_value.get_workarea.return_value=SimpleNamespace(
            x=0,y=0,width=1000,height=1000)
        self.walk=Walk(self.app)
        self.sill=(54,(100,600,700,200))
        self.cover=(55,(180,396,80,74))
        self.walk.window_stack=SimpleNamespace(visible=())

    def sides(self,windows):
        self.walk.window_stack.visible=windows
        return {c[2] for c in self.walk.ledges(70,301,200,300) if c[1]==54}

    def test_face_overlap_depends_on_actual_z_order(self):
        # Left seat centre is x=270, its face x=240..300, y=406..466.
        self.cover=(self.cover[0],(236,400,72,72))
        self.assertEqual(self.sides([self.cover,self.sill]),{-1,1})
        self.assertEqual(self.sides([self.sill,self.cover]),{1})

    def test_long_hem_requires_room_below_window_edge(self):
        self.sill=(self.sill[0],(100,820,700,150))
        self.assertEqual(self.sides([self.sill]),{-1,1})
        self.app.ledge_extra=.85
        self.assertEqual(self.sides([self.sill]),set())
