import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from desktop_geometry import CursorGesture, EwmhDesktop, GLib, WindowStack, X, error


class Input(unittest.TestCase):
    def test_only_three_separate_recent_contacts_earn_a_clap(self):
        g=CursorGesture()
        def greet(t):
            g.sample(t,150,40,200,300,(80,12,120,54))
            self.assertTrue(g.sample(t+.3,150,40,200,300,(80,12,120,54)))
            palms=[[150,40,8],None]
            self.assertFalse(g.touch_palm(t+.3,150,40,100,palms))
            self.assertTrue(g.touch_palm(t+.65,150,40,100,palms))
            self.assertFalse(g.touch_palm(t+.76,150,40,100,palms))
            clap=g.clap
            self.assertFalse(g.sample(t+.9,150,220,200,300,(80,12,120,54)))
            return clap
        self.assertEqual([greet(t) for t in (0,20,22,24,26,28,30)],[False,False,False,True,False,False,True])
        self.assertFalse(greet(32))
        g.reset(clear_series=True)
        self.assertFalse(greet(34))
        self.assertFalse(greet(36))

    def test_palm_contact_fires_once_for_the_raised_hand_and_rearms_after_exit(self):
        gesture=CursorGesture()
        face=(80,12,120,54)
        palms=((145,39,9),(56,43,9))
        def update(t,x,y):
            active=gesture.sample(t,x,y,200,300,face)
            if active:
                return gesture.touch_palm(t,x,y,100,palms)
            return False
        self.assertFalse(update(0,170,35))
        self.assertFalse(update(.30,170,35))
        self.assertFalse(update(.66,56,43))
        self.assertTrue(update(.72,144,40))
        self.assertFalse(update(.90,151,42))
        self.assertFalse(update(2,144,39))
        self.assertFalse(update(2.1,140,200))
        self.assertFalse(update(2.2,45,38))
        self.assertFalse(update(2.5,50,43))
        self.assertTrue(update(2.85,56,42))

    def test_hover_on_either_edge_or_on_face_reaches(self):
        gesture=CursorGesture()
        def sample(t,x,y=35):
            return gesture.sample(t,x,y,200,300,(80,12,120,54))
        self.assertFalse(sample(0,125))
        self.assertTrue(sample(.32,125))
        self.assertFalse(sample(.34,125,240))
        self.assertFalse(sample(1.0,98))
        self.assertIsNotNone(gesture.near_since)
        self.assertTrue(sample(1.8,98))
        self.assertIsNotNone(gesture.near_since)

    def test_seated_wave_can_cross_the_cheek_without_first_dodging(self):
        gesture=CursorGesture()
        face=(110,200,155,251)
        for t,x in [(0,150),(.10,158),(.20,177)]:
            self.assertFalse(gesture.sample(t,x,220,269,364,face))
            self.assertIsNotNone(gesture.near_since)
        self.assertTrue(gesture.sample(.35,153,220,269,364,face))
        self.assertTrue(gesture.sample(.55,145,220,269,364,face))

    def test_wave_starts_beside_cheek_inside_full_body_rectangle(self):
        gesture=CursorGesture()
        face=(81,14,119,53)
        def sample(t,x):
            return gesture.sample(t,x,35,200,300,face)
        self.assertFalse(sample(0,125))
        self.assertFalse(sample(.14,150))
        self.assertTrue(sample(.32,126))

    def test_reach_from_a_distance_and_hold_when_pointer_moves_onto_cheek(self):
        gesture=CursorGesture()
        def hover(time,x,y=223):
            return gesture.sample(time,x,y,269,364,(109,195,160,251))
        self.assertFalse(hover(0,272))
        self.assertIsNotNone(gesture.near_since)
        self.assertTrue(hover(.35,272))
        for time in (.45,.75,1,1.4,1.8):
            self.assertTrue(hover(time,156))
        self.assertFalse(hover(1.9,134,355))
        self.assertIsNone(gesture.near_since)

    @patch("desktop_geometry.GLib")
    def test_stack_reuses_geometry_then_refreshes_on_window_events(self,loop):
        backend=Mock()
        backend.drain.return_value=False
        backend.snapshot.side_effect=[
            (0,0,((14,(60,200,400,300)),)),(1,1,()),(0,0,())]
        changed=Mock()
        stack=WindowStack(backend,15,changed)
        for _ in range(10):self.assertEqual(stack.visible,((14,(60,200,400,300)),))
        for _ in range(8):stack.invalidate()
        self.assertEqual(loop.timeout_add.call_count,1)
        self.assertEqual(backend.snapshot.call_count,1)
        stack.apply_pending()
        self.assertFalse(stack.visible)
        changed.assert_called_once_with(1,1)
        stack.refresh()
        changed.assert_called_with(0,-1)
        stack.close()
        backend.close.assert_called_once()

    def test_stack_removes_sources_if_x11_disconnects_between_events(self):
        backend=Mock()
        backend.snapshot.return_value=(0,0,((14,(60,200,400,300)),))
        backend.drain.return_value=False
        with patch.object(GLib,"io_add_watch",return_value=1), \
                patch.object(GLib,"timeout_add_seconds",return_value=2), \
                patch.object(GLib,"timeout_add",return_value=3), \
                patch.object(GLib,"source_remove") as remove:
            stack=WindowStack(backend,15,Mock())
            stack.invalidate()
            backend.drain.side_effect=error.ConnectionClosedError("server")
            self.assertFalse(stack.readable(None,GLib.IO_IN))
            stack.close()
            self.assertEqual([call.args for call in remove.call_args_list],[(2,),(3,)])
        self.assertTrue(stack.closed)
        self.assertFalse(stack.visible)
        backend.close.assert_called_once()

    def test_stacking_fallback_uses_frame_order_from_the_x_server(self):
        backend=EwmhDesktop.__new__(EwmhDesktop)
        backend.root=Mock()
        backend.root.query_tree.return_value.children=[SimpleNamespace(id=12),SimpleNamespace(id=11)]
        backend.scale=lambda:1
        backend.desktop=None
        backend.cache={}
        backend.watched={1,2,11,12}
        first,second=(60,200,400,300),(80,210,400,300)
        backend.read_window=Mock(side_effect=[(11,first),(12,second)])
        props={"CLIENT_LIST":(1,2)}
        backend.values=lambda _,name,kind:props.get(name,())
        self.assertEqual(backend.snapshot(15)[-1],((2,second),(1,first)))
        props["CLIENT_LIST_STACKING"]=(1,2)
        backend.root.query_tree.reset_mock()
        self.assertEqual(backend.snapshot(15)[-1],((1,first),(2,second)))
        backend.root.query_tree.assert_not_called()
        self.assertEqual(backend.read_window.call_count,2)

    def test_shared_frame_events_invalidate_each_managed_window(self):
        backend=EwmhDesktop.__new__(EwmhDesktop)
        backend.root=SimpleNamespace(id=42)
        backend.display=Mock()
        backend.display.pending_events.side_effect=[1,0]
        backend.display.next_event.return_value=SimpleNamespace(
            type=X.ConfigureNotify,window=SimpleNamespace(id=11))
        backend.owners={11:{1,2}}
        backend.cache={1:None,2:None,3:None}
        self.assertTrue(backend.drain())
        self.assertEqual(backend.cache,{3:None})
