import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playful_exit import PlayfulExit
from roaming import Walk
from work_events import _wrapped_activity, _Lifetimes, _MAX_LINE
from work_scenes import WorkScenes


class Displays(unittest.TestCase):
    def test_existing_image_survives_keyboard_and_search_arrival(self):
        app = Mock(ready=True)
        s = WorkScenes(app)
        with patch("work_scenes.time.monotonic", return_value=3):
            s.event("paint", "room/gen", True)
            s.operating("paint")
            s.event("side_detail", "room/gen", True, {"path": "/tmp/fox.png"})
            image = ("paint", {"path": "/tmp/fox.png"})
            self.assertEqual(s.side_screens(3), (image,))
            s.event("code_turn", "room/turn/typing", True, "Editing")
            self.assertEqual(s.showing, "code")
            self.assertEqual(s.side_screens(3), (image,))
            s.event("research", "room/search", True)
            self.assertEqual(s.side_screens(3), (("research", {}), image))
            s.operating("code")
            s.event("research", "room/search", False)
            s.event("code_turn", "room/turn/typing", False)
            self.assertEqual(s.showing, "paint")
            self.assertEqual(s.side_screens(7), (image,))
            self.assertFalse(any(c.args[:2] == ("work", None) for c in app.js.call_args_list))

    def test_keyboard_with_simultaneous_search_image_thought_and_abort(self):
        app = Mock(ready=True)
        s = WorkScenes(app)
        with patch("work_scenes.time.monotonic", return_value=3):
            s.event("code_turn","room/turn/typing",True,"Editing")
            s.operating("code")
            s.event("research","room/search/research",True)
            s.event("side_detail","room/search/research",True,{"query":"движение","titles":["Походка"]})
            s.event("paint","room/image/paint",True)
            s.event("think","room/r/think",True)
            self.assertEqual(s.layers,(True,True))
            self.assertEqual(s.side_screens(3),(("research",{"query":"движение","titles":["Походка"]}),("paint",{})))
            self.assertEqual(s.showing,"code")
            self.assertFalse(any(c.args[:2]==("work",None) for c in app.js.call_args_list))
            s.event("paint","room/image/paint",False)
            self.assertEqual(len(s.side_screens(4)),2)
            self.assertEqual(len(s.side_screens(8)),1)
            s.event("research","room/search/research",False)
            s.event("think","room/r/think",False)
            s.event("code_turn","room/turn/typing",False)
            s.event("work_interrupted","room/turn",False)
            self.assertFalse(s.side_screens(8))

    def test_search_selection_uses_exact_link_before_find(self):
        from work_events import _side_detail
        from work_scenes import SearchSequence
        q = SearchSequence()
        hits = [dict(type="text_result", url=f"https://example.org/article/{i}") for i in range(5)]
        q.add(_side_detail("research", {"action":{"type":"search","query":"Moon"}, "results":hits}), 0)
        source = hits[-1]["url"]
        q.add(_side_detail("research", {"action":{"type":"openPage","url":source}}), .05)
        q.add(_side_detail("research", {"action":{"type":"findInPage","pattern":"crater"},
              "results":[dict(hits[-1], snippet="Impact crater on the Moon")]}), .1)
        self.assertEqual(q.at(.3)["stage"], "results")
        selected = q.at(1)
        self.assertEqual(selected["rows"][selected["selected"]]["url"], source)
        self.assertTrue(q.at(3)["matched"])
        q.add(_side_detail("research", {"action":{"type":"openPage","url":source+"-different"}}), 4)
        self.assertNotIn("selected", q.at(4))
        self.assertEqual(_side_detail("research", {"action":{"type":"other"}}), {})

    def test_info_from_wrappers_and_independent_chats(self):
        kinds,_,details = _wrapped_activity(
            'await tools.web__run({search_query:[{q:"Runa"}]}); await tools.view_image({path:"/tmp/portrait.png"})',False)
        self.assertEqual(kinds,{"research","inspect_image"})
        self.assertEqual(details,{"research":{"query":"Runa"},"inspect_image":{"path":"/tmp/portrait.png"}})
        s = WorkScenes(Mock(ready=True))
        s.event("code_turn","user/turn/typing",True)
        s.operating("code")
        s.event("research","elsewhere/search/research",True)
        self.assertFalse(s.side_screens(0))  # Other chat must not decorate user's terminal.

    def test_saved_image_path_after_large_encoded_image(self):
        events=[]
        watcher=_Lifetimes(lambda *args: events.append(args))
        item=dict(type="Extension",kind="image_gen.generation",id="g",status="completed",
                  result="a"*_MAX_LINE,savedPath="/tmp/результат.png")
        payload=dict(type="item_completed",turn_id="t",item=item)
        line=json.dumps(dict(timestamp="2026-12-10T00:00:00Z",type="event_msg",payload=payload),
                        separators=(",",":")).encode()
        watcher.record(Path("room"),line[:_MAX_LINE],line[-32768:])
        self.assertIn(("side_detail","room/item:g/paint",False,{"path":item["savedPath"]}),events)

    def test_standalone_result_is_kept_long_enough_to_read(self):
        s = WorkScenes(Mock(ready=True))
        with patch("work_scenes.time.monotonic", return_value=3):
            s.event("research_turn","a/t/read",True)
            s.event("research","a/item/research",True)
            s.event("side_detail","a/item/research",True,{"query":"Test"})
            s.operating("research")
            s.event("side_detail","a/item/research",False,{"titles":["Result"]})
            s.event("research","a/item/research",False)
            self.assertEqual(s.side_screens(5),(("research",{"query":"Test","titles":["Result"]}),))


class ScreenClearance(unittest.TestCase):
    def test_inset_is_measured_only_after_arrival_and_released_after_work(self):
        app = Mock(layout=[(1080,0,1920,1080)],avatar_size=(220,320),prefs={"rest_corner":"right"})
        app.window.get_position.return_value=(2780,760)
        walk=Walk(app)
        rig={"center":[(90,40),(190,40),(190,120),(90,120)],
             "research":[(-24,30),(72,45),(72,115),(-24,122)],
             "image":[(198,45),(295,30),(295,122),(198,115)]}
        walk.phase="follow"
        walk.fit_workstation(rig,("research","paint"))
        self.assertIsNone(walk.work_shift)
        walk.phase="rest"
        walk.fit_workstation(rig,("research","paint"))
        self.assertEqual(walk.work_shift,2698)
        self.assertEqual(walk.home(app.layout[0],220,320)[0],2698)
        walk.fit_workstation(None,())
        self.assertEqual(walk.home(app.layout[0],220,320)[0],2780)


class Escape(unittest.TestCase):
    def run_escape(self, position, area, direction):
        app = Mock(layout=[area],floor_target=None,workspace_entry=None,avatar_size=(220,320))
        app.leisure.busy = False
        app.walk.flight = app.walk.support = app.walk.warp_target = None
        app.walk.pose = ("still",1)
        pos = [position, area[1]+area[3]-320]
        app.window.get_position.side_effect=lambda: tuple(pos)
        app.window.move.side_effect=lambda x,y: pos.__setitem__(slice(None),[x,y])
        gesture = PlayfulExit(app)
        self.assertTrue(gesture.start(0)["ok"])
        for i in range(600):
            if not gesture.advance(i / 60):
                break
        self.assertIsNone(gesture.phase)
        self.assertLessEqual(abs(pos[0] - position),2)
        offsets=[c.args[1] for c in app.js.call_args_list if c.args[0]=="playfulOffset"]
        self.assertIn(100*direction,offsets)
        self.assertEqual(offsets[-1],0)
        self.assertIn(("peek",-direction),[c.args for c in app.walk.animate.call_args_list])
        self.assertEqual([c.args for c in app.activities.suspend.call_args_list],[(True,),(False,)])

    def test_returns_to_same_place_on_either_display(self):
        self.run_escape(-1450,(-1920,0,1920,1080),-1)
        self.run_escape(1450,(0,0,1920,1080),1)
