import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from render_commands import RenderCommands

class Commands(unittest.TestCase):
    def test_seat_motion_coalesces_until_a_pose_change(self):
        q=RenderCommands()
        for delta in (.25,-.125,.25):q.add("seatShift",(delta,))
        q.add("travel",("recline",1))
        q.add("seatShift",(-.25,))
        self.assertEqual(q.take(),[("seatShift",(.375,)),("travel",("recline",1)),("seatShift",(-.25,))])

    def test_slow_webview_combines_input_preserving_voice_and_motion_boundaries(self):
        q=RenderCommands()
        for op,args in [('gaze',(1,2)),('audio',(.2,)),('walkDistance',(.1,2)),
                        ('gaze',(3,4)),('walkDistance',(.3,1)),('travel',('sit',1)),
                        ('walkDistance',(.2,0)),('workPositioned',(True,))]:
            q.add(op,args)
        batch=q.take()
        self.assertEqual([x[0] for x in batch],['gaze','audio','walkDistance','travel','walkDistance','workPositioned'])
        self.assertEqual(batch[0][1],(3,4))
        self.assertAlmostEqual(batch[2][1][0],.4)
        self.assertEqual(batch[4][1],(.2,0))
        self.assertFalse(q.take())
