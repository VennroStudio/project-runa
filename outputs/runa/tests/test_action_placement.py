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

    def test_occluded_area_is_independent_of_overlapping_window_count(self):
        args=((225,120),100,(12,10,145,192),(0,0,500,600),(190,260))
        first=(155,135,43,162)
        second=(236,126,124,204)
        expected=(-1,190,True)
        self.assertEqual(place_action(*args,(first,second)),expected)
        self.assertEqual(place_action(*args,(second,first,(170,140,26,30))),expected)

    def test_cost_matches_visible_pixels_at_the_monitor_edge(self):
        origin,width,sweep=(20,15),20,(-5,-4,25,11)
        screen=(0,0,60,30)
        obstacles=((0,10,38,12),(15,12,23,19),(30,14,19,16))
        expected=[]
        for side in (-1,1):
            l,t,r,b=sweep
            if side<0:l,r=width-r,width-l
            for x in range(13,28):
                free=sum(0<=px<60 and 0<=py<30 and not any(
                    ox<=px<ox+ow and oy<=py<oy+oh for ox,oy,ow,oh in obstacles)
                    for px in range(x+l,x+r) for py in range(origin[1]+t,origin[1]+b))
                loss=(r-l)*(b-t)-free
                expected.append(((loss,abs(x-origin[0]),side!=1,x),(side,x,loss>1)))
        self.assertEqual(place_action(origin,width,sweep,screen,(13,27),obstacles),min(expected)[1])
