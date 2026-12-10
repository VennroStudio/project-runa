import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from companion import Companion
from leisure import Leisure
from work_scenes import WorkScenes


class LeisureModes(unittest.TestCase):
    def setUp(self):
        self.app=Mock(ready=True,workspace_entry=None,prefs={},floor_target=None)
        self.app.layout=[(0,0,1080,1920),(1080,553,1920,1052)]
        self.app.window.get_position.return_value=(1450,650)
        self.app.avatar_size=(296,400)
        self.app.activities=WorkScenes(self.app)
        self.app.leisure=self.scene=Leisure(self.app)
        self.app.avatar_aspect=.74
        self.app.prefs["avatar_scale"]=400/520
        self.app.size_for_layout.side_effect=lambda areas: Companion.size_for_layout(self.app,areas)
        self.app.walk.direction=1
        self.app.walk.support=self.app.walk.flight=self.app.walk.warp_target=None
        self.app.walk.phase="rest"
        self.app.frame_dance.return_value=0

    def test_pause_resume_and_stop_do_not_reenter_the_same_film(self):
        with patch("leisure.time.monotonic",return_value=0):
            self.scene.film_changed((140,900))
            self.scene.tick(0)
            self.scene.arrive(.4)
            self.assertEqual(self.scene.mode,"cinema")
            self.app.land_on_floor.assert_called_once_with(768,1520)
            self.app.walk.animate.assert_called_with("cinema",-1)
            self.scene.tick(.8)
            self.assertEqual(self.app.land_on_floor.call_count,1)
            self.assertTrue(self.app.activities.suspended)
            self.scene.stop()
            self.scene.tick(2)
            self.assertFalse(self.scene.busy)
            self.assertFalse(self.app.activities.suspended)
            self.assertEqual(self.app.avatar_size,(296,400))
            self.scene.tick(6)
            self.assertFalse(self.scene.busy)
            self.scene.film_changed(None)
            self.scene.film_changed((1800,680))
            self.scene.tick(8)
            self.assertEqual(self.scene.mode,"cinema")

    def test_movie_can_take_over_a_dance_and_returns_to_full_size(self):
        self.scene.request("dance")
        self.scene.arrive(1)
        self.assertEqual(self.scene.mode,"dance")
        self.app.js.assert_any_call("danceClip","dance",0)
        self.app.prefs["rest_corner"]="top-left"
        self.scene.film_changed((1550,700))
        self.scene.tick(2)
        self.scene.arrive(3)
        self.app.land_on_floor.assert_called_with(2688,1205)
        self.app.walk.animate.assert_called_with("cinema",-1)
        self.app.prefs["auto_cinema"]=False
        self.scene.tick(4)
        self.scene.arrive(5)
        self.assertFalse(self.scene.busy)
        self.assertEqual(self.app.avatar_size,(296,400))

    def test_cinema_yields_at_either_corner_and_waits_until_return_is_clear(self):
        for direction in (1,-1):
            with self.subTest(direction=direction):
                home, y = (0 if direction==1 else 704),600
                bounds = (3,153) if direction==1 else (143,293)
                l,r = bounds
                app = self.app
                self.scene.chair_home = (home,704-home)
                self.scene.chair_slide = self.scene.clear_since = None
                app.window.get_position.return_value=(home,y)
                app.avatar_bounds={"pose":"cinema","left":l,"right":r,
                                   "regions":[(l,80,r,300)]}
                px,py=home+(l+r)//2,y+180
                self.scene.notice_pointer(0,px,y+20)
                self.assertIsNone(self.scene.chair_slide)
                self.scene.notice_pointer(1,px,py)
                self.scene.move_chair(1.31)
                moved,_=app.window.move.call_args.args
                self.assertGreater((moved-home)*direction,0)
                self.assertLess(abs(moved-home),r-l)
                app.window.get_position.return_value=(moved,y)
                self.scene.notice_pointer(10,px,py)
                self.assertIsNone(self.scene.chair_slide)
                self.scene.notice_pointer(11,px,y+20)
                self.scene.notice_pointer(13,px,y+20)
                self.scene.move_chair(13.31)
                app.window.move.assert_called_with(home,y)

    def test_chair_uses_the_cursor_side_after_leaving_either_corner(self):
        for home,limit in [(0,704),(704,0)]:
            for px,wanted in [(380,1),(470,-1)]:
                with self.subTest(home=home,px=px):
                    self.scene.chair_home=(home,limit)
                    self.scene.chair_slide=None
                    self.app.window.get_position.return_value=(350,600)
                    self.app.avatar_bounds={"pose":"cinema","left":20,"right":130,
                                            "regions":[(20,80,130,300)]}
                    self.scene.notice_pointer(0,px,750)
                    _,x,target,_=self.scene.chair_slide
                    self.assertGreater((target-x)*wanted,0)
                    self.assertLess(abs(target-x),45)

    def test_chair_turns_inward_on_each_half_of_its_monitor(self):
        self.scene.chair_home=(1080,2704)
        self.scene.facing=1
        self.scene.chair_slide=(0,1600,2200,800)
        self.app.avatar_bounds={"pose":"cinema","left":2,"right":142}
        for x in (1600,2100,2000,1950,1800):
            self.app.window.get_position.return_value=(x,800)
            self.scene.notice_pointer(0,0,0)
        self.assertEqual([c.args for c in self.app.js.call_args_list if c.args[0]=="cinemaFacing"],
                         [("cinemaFacing",-1),("cinemaFacing",1)])

    def test_music_keeps_the_same_sway_past_thirty_seconds(self):
        self.scene.music_changed(True)
        for t in (0, 29, 30, 60, 300):
            self.scene.tick(t)
            self.assertTrue(self.scene.swaying)
            self.assertFalse(self.scene.busy)
        self.app.js.assert_called_once_with("musicSway", True)

    def test_sway_survives_track_gap_then_stops_after_silence(self):
        self.scene.music_changed(True)
        self.scene.tick(0)
        with patch("leisure.time.monotonic",return_value=50):
            self.scene.music_changed(False)
            self.scene.tick(54)
            self.scene.music_changed(True)
            self.scene.tick(55)
        self.app.js.assert_called_once_with("musicSway", True)
        with patch("leisure.time.monotonic",return_value=81):
            self.scene.music_changed(False)
        self.scene.tick(86.9)
        self.assertTrue(self.scene.swaying)
        self.scene.tick(87)
        self.app.js.assert_called_with("musicSway", False)

    def test_manual_stop_suppresses_sway_for_current_track(self):
        self.scene.music_changed(True)
        self.scene.tick(30)
        self.scene.stop()
        self.scene.tick(100)
        self.assertFalse(self.scene.swaying)

    def test_code_and_thought_pause_a_full_dance_once_until_props_are_stowed(self):
        work=self.app.activities
        with patch("leisure.time.monotonic",return_value=10):
            self.scene.request("dance_swing")
            work.event("code_turn","room/turn/typing",True,"Editing")
            work.event("think","room/reason",True)
            work.operating("code")
            self.assertEqual(work.showing,"code")
            self.assertEqual(work.layers,(True,False))
            for now in (10,12,15):
                self.scene.tick(now)
                self.assertFalse(self.scene.busy)
                self.assertTrue(self.scene.swaying)
            work.event("think","room/reason",False)
            work.event("code_turn","room/turn/typing",False)
            work.update(15)
            self.scene.tick(15)
            self.assertEqual(work.stage,"returning")
            self.assertIsNone(self.scene.mode)
            work.stowed()
            self.scene.tick(16)
            self.scene.tick(20)
            clips=[c.args[1] for c in self.app.js.call_args_list if c.args[0]=="danceClip"]
            self.assertEqual(clips,["dance_swing",None,"dance_swing"])
            self.assertFalse(self.scene.swaying)

    def test_standalone_thought_and_stopping_music_leave_work_in_control(self):
        work=self.app.activities
        with patch("leisure.time.monotonic",return_value=4):
            self.scene.music_changed(True)
            self.scene.request("dance")
            work.event("think","room/reason",True)
            self.scene.tick(4)
            self.assertEqual(work.showing,"think")
            self.assertTrue(self.scene.swaying)
            self.scene.music_changed(False)
            self.scene.tick(10)
            self.assertFalse(self.scene.swaying)
            self.assertEqual(work.showing,"think")
            self.scene.stop()
            work.event("think","room/reason",False)
            work.update(20)
            work.stowed()
            self.scene.tick(21)
            self.assertFalse(self.scene.busy)
            self.assertIsNone(self.scene.paused_dance)

    def test_dance_requested_during_typing_waits_and_film_takes_priority(self):
        work=self.app.activities
        work.event("code_turn","room/turn/typing",True,"Editing")
        self.scene.request("dance")
        self.assertEqual(work.showing,"code")
        self.assertFalse(work.suspended)
        self.assertEqual(self.scene.paused_dance,"dance")
        self.scene.request("cinema",(1500,800))
        self.scene.arrive(1)
        work.event("think","room/reason",True)
        self.assertIsNone(self.scene.paused_dance)
        self.assertEqual(self.scene.mode,"cinema")
        self.assertTrue(work.suspended)

    def test_video_takes_over_and_manual_dance_survives_music_pause(self):
        self.scene.music_changed(True)
        self.scene.tick(32)
        self.scene.arrive(33)
        self.scene.film_changed((1500,800))
        self.scene.tick(34)
        self.assertEqual(self.scene.next_mode,"cinema")
        self.scene.film_changed(None)
        self.scene.request("dance_swing")
        self.scene.arrive(35)
        self.scene.music_changed(False)
        self.scene.tick(38)
        self.assertFalse(self.scene.departing)
        self.assertEqual(self.scene.mode,"dance_swing")

    def test_seated_and_standing_dances_skip_travel_and_remain_visible(self):
        for support in (None, (0,54,-1,600,170,301)):
            self.app.walk.support=support
            self.app.walk.phase="sit" if support else "rest"
            for clip in ("dance","dance_swing"):
                self.app.reset_mock()
                self.scene.request(clip)
                self.assertEqual(self.scene.mode,clip)
                self.assertFalse(self.scene.departing)
                self.app.js.assert_any_call("danceClip",clip,0)
                self.app.walk.animate.assert_not_called()
                self.app.walk.leave_ledge.assert_not_called()
                self.app.window.set_opacity.assert_called_once_with(1)
                if support:self.app.frame_dance.assert_not_called()
                self.scene.stop()
                self.assertIsNone(self.scene.mode)
                self.assertIs(self.app.walk.support,support)

    def test_wide_dance_frame_keeps_feet_at_current_position(self):
        self.app.avatar_size=(296,400)
        self.app.window.get_position.return_value=(1100,700)
        self.scene.mode="dance"
        offset=Companion.frame_dance(self.app)
        x,y=self.app.land_on_floor.call_args.args
        width,height=self.app.avatar_size
        self.assertEqual(x+width/2-offset,1100+296/2)
        self.assertEqual(y+height,1100)

    def test_work_ends_while_movie_owns_the_pose(self):
        work=self.app.activities
        work.event("code_turn","chat/t/typing",True,"Editing")
        self.scene.request("cinema",(1500,800))
        self.scene.arrive(1)
        self.app.js.reset_mock()
        work.event("code_turn","chat/t/typing",False)
        work.event("test_result","chat/t/tests",False,"success")
        self.scene.stop()
        self.scene.arrive(2)
        self.assertFalse(work.suspended)
        self.assertIsNone(work.showing)
        self.assertFalse(work.outcomes)
        self.assertFalse(any(c.args[:2]==("work","code") for c in self.app.js.call_args_list))
