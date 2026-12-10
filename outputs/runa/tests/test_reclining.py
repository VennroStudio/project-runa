import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from roaming import Walk, preferred_seat


class Reclining(unittest.TestCase):
    def setUp(self):
        self.pos=(170,301)
        window=Mock()
        window.get_position.side_effect=lambda:self.pos
        window.move.side_effect=lambda x,y:setattr(self,"pos",(x,y))
        monitor=window.get_display.return_value.get_monitor_at_point.return_value
        monitor.get_workarea.return_value=SimpleNamespace(x=0,y=0,width=1000,height=1000)
        self.app=SimpleNamespace(window=window,js=Mock(),set_ledge_canvas=Mock(),layout=[(0,0,1000,1000)],
                                 avatar_size=(200,300),ledge_canvas=True,ledge_extra=.44,prefs={})
        self.walk=Walk(self.app)
        self.stack=SimpleNamespace(visible=[(54,(100,600,700,400))])
        self.walk.window_stack=self.stack
        self.walk.support=self.walk.ledges(*self.pos,200,300)[0]
        self.walk.phase="sit"
        self.walk.animate("sit",1)

    def move_edge(self,y,*above):
        self.stack.visible=[(54,(100,y,700,400)),*above]
        self.walk.next_scan=0
        self.walk.step(self.walk.last+.31)

    def test_slide_up_reclines_toward_longer_span_then_returns_to_same_seat(self):
        self.move_edge(120)
        self.assertEqual(self.walk.pose,("recline",1))
        self.assertEqual(self.walk.support[1:3],(54,-1))
        self.assertGreaterEqual(self.pos[1],0)
        self.move_edge(610)
        self.assertEqual(self.walk.pose[0],"sit")
        self.assertEqual(self.pos,(170,311))

    def test_seated_yield_uses_visible_silhouette_for_both_sides(self):
        for local_x,wanted in [(111,1),(144,-1)]:
            with self.subTest(local_x=local_x):
                self.setUp()
                x,y=self.pos
                self.app.avatar_bounds={"pose":"sit","regions":[(105,100,150,230)],
                                        "left":105,"top":100,"right":150,"bottom":230}
                self.walk.avoid(self.walk.last,x+local_x,y+140,x,y,200,300)
                self.assertEqual(self.walk.phase,"ledge_slide")
                self.assertGreater((self.walk.support[4]-x)*wanted,0)
                self.assertLess(abs(self.walk.support[4]-x),30)

    def test_prefers_rightmost_free_place_on_the_selected_window(self):
        left,right=self.walk.ledges(*self.pos,200,300)
        other=(999,75,1,600,900,301,left[6])
        self.assertEqual(preferred_seat([left,other,right]),right)
        self.assertEqual(preferred_seat([left,other]),left)

    def test_right_seat_extends_legs_left(self):
        self.walk.support=self.walk.ledges(*self.pos,200,300)[1]
        self.move_edge(120)
        self.assertEqual(self.walk.pose,("recline",-1))

    def test_only_translation_of_the_current_seat_drives_legs(self):
        def place(left,width=700):
            self.stack.visible=[(54,(left,600,width,400))]
            self.walk.step(self.walk.last+.03)

        place(100)
        place(130)
        place(130)
        place(112)
        place(95,720)  # resizing from the left
        self.walk.ledge_shift=20
        self.walk.next_scan=0
        place(95,720)  # Runa slides along the same window
        impulses=[call.args[1] for call in self.app.js.call_args_list if call.args[0]=="seatShift"]
        self.assertEqual(len(impulses),2)
        self.assertAlmostEqual(impulses[0],30/300)
        self.assertAlmostEqual(impulses[1],-18/300)

    def test_wide_canvas_keeps_hip_and_both_feet_on_monitor(self):
        from roaming import perch_width, perch_hip
        for side in (-1,1):
            self.move_edge(600)
            self.walk.support=next(s for s in self.walk.ledges(*self.pos,200,300) if s[2]==side)
            hip=perch_hip(self.walk.support,200,300)
            self.move_edge(120)
            width=perch_width(self.walk.support,200,300)
            self.assertGreaterEqual(width,300)
            self.assertAlmostEqual(perch_hip(self.walk.support,200,300),hip)
            self.assertGreaterEqual(self.pos[0],0)
            self.assertLessEqual(self.pos[0]+width,1000)

    def test_prefers_opposite_stretch_if_window_above_covers_the_feet(self):
        self.walk.ledge_shift=100
        self.move_edge(120,(75,(545,106,38,30)))
        self.assertEqual(self.walk.pose,("recline",-1))

    def test_requests_requiring_props_dismount_before_work(self):
        for kind in ("research","code","computer"):
            with self.subTest(kind=kind):
                self.setUp()
                self.move_edge(120)
                self.walk.set_work(kind)
                self.walk.step(self.walk.last+.03)
                self.assertEqual((self.walk.phase,self.walk.pose[0]),("drop","dismount"))
                self.assertIsNone(self.walk.support)

    def test_disappearing_window_drops_from_reclined_position(self):
        self.move_edge(120)
        self.assertEqual(self.walk.pose[0],"recline")
        self.stack.visible=[]
        self.walk.step(self.walk.last+.31)
        self.assertIsNone(self.walk.support)
        self.assertEqual(self.walk.pose[0],"dismount")

    def test_body_requires_clear_space_above_and_along_edge(self):
        for y,above in [(0,[]),(120,[(70,(170,50,201,65))])]:
            self.stack.visible=[(54,(100,y,700,400)),*above]
            self.assertFalse(self.walk.ledges(*self.pos,200,300))

    def test_low_window_is_never_chosen_for_a_new_perch(self):
        self.walk.support=None
        self.move_edge(120)
        self.assertFalse(self.walk.ledges(*self.pos,200,300))
