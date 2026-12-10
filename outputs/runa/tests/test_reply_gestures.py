import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from avatar_control import AvatarControl

class ReplyGestureTests(unittest.TestCase):
    def setUp(self):
        self.now=100.
        clock=patch('avatar_control.time.monotonic',side_effect=lambda:self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.app=Mock(ready=True,prefs={'chat_gestures':True})
        self.app.walk.pose=('still',1)
        self.app.set_preference.side_effect=self.app.prefs.__setitem__
        self.ctrl=AvatarControl(self.app)
        self.cues=[dict(emotion='surprised',at_seconds=0),dict(emotion='relaxed',at_seconds=1.)]

    def arm(self):
        return self.ctrl.command({'op':'reply','cues':self.cues})

    def heard(self,t,level=1):
        self.now=t
        self.ctrl.audio(level)

    def shown(self):
        return [c.args[0] for c in self.app.voice_expression.call_args_list]

    def test_onset_then_change_only_during_playback(self):
        self.assertTrue(self.arm()['ok'])
        self.heard(104,0); self.assertEqual(self.shown(),[])
        self.heard(105); self.heard(105.4); self.heard(105.7,0)
        self.assertEqual(self.shown(),['surprised'])
        self.heard(106.05); self.heard(106.4)
        self.assertEqual(self.shown(),['surprised','relaxed'])

    def test_expiry_interrupt_mute_and_new_reply_supersede(self):
        self.arm(); self.heard(113); self.assertEqual(self.shown(),[])
        self.arm(); self.heard(114); self.ctrl.interrupt_reply(); self.heard(115.1)
        self.assertEqual(self.shown(),['surprised'])
        self.arm()
        self.ctrl.command({'op':'configure','enabled':False})
        self.heard(118); self.assertFalse(self.arm()['ok'])
        self.assertEqual(self.shown(),['surprised'])
        self.ctrl.command({'op':'configure','enabled':True})
        self.arm(); self.cues=[dict(emotion='sad',at_seconds=0)]; self.arm()
        self.heard(120); self.heard(121.1)
        self.assertEqual(self.shown(),['surprised'])
        self.app.js.assert_called_once_with('replyFace','sad')
        self.assertEqual(self.ctrl.reply_face,'sad')

    def test_face_is_selected_before_audio_and_lasts_to_the_message_boundary(self):
        self.ctrl.command(dict(op='reply_face',name='sad',thread_id='one'))
        self.app.js.assert_called_once_with('replyFace','sad')
        stamp=self.ctrl.armed_at
        self.ctrl.interrupt_reply('one',stamp+1,'assistant')  # previous reply
        self.heard(118); self.heard(132,0); self.heard(147)
        self.ctrl.interrupt_reply('two',stamp+3,'assistant')
        self.ctrl.interrupt_reply('one',stamp-1,'user')
        self.assertTrue(self.ctrl.has_voice_direction())
        self.assertEqual(self.ctrl.reply_face,'sad')
        self.assertEqual(self.app.js.call_count,1)
        self.ctrl.interrupt_reply('one',stamp+50,'assistant')
        self.app.js.assert_called_with('replyFace',None)
        self.assertFalse(self.ctrl.has_voice_direction())

    def test_face_replacement_interruption_and_mute(self):
        for role in ('user','closed'):
            self.ctrl.command(dict(op='reply_face',name='smile'))
            self.ctrl.interrupt_reply(role=role)
            self.assertIsNone(self.ctrl.reply_face)
        self.ctrl.command(dict(op='reply_face',name='sad'))
        self.ctrl.command(dict(op='reply_face',name='neutral'))
        self.assertEqual(self.ctrl.reply_face,'neutral')
        self.ctrl.command(dict(op='configure',enabled=False))
        self.assertIsNone(self.ctrl.reply_face)
        self.assertFalse(self.ctrl.command(dict(op='reply_face',name='sad'))['ok'])


    def test_next_speaker_does_not_inherit_the_end_after_a_long_silence(self):
        self.arm(); self.heard(101); self.heard(101.1); self.heard(104)
        self.assertEqual(self.shown(),['surprised'])

    def test_unrelated_chat_and_stale_boundaries_preserve_the_plan(self):
        self.ctrl.command({'op':'reply','cues':self.cues,'thread_id':'current'})
        self.ctrl.interrupt_reply('other',self.ctrl.armed_at+1)
        self.ctrl.interrupt_reply('current',self.ctrl.armed_at-1)
        self.heard(101)
        self.assertTrue(self.ctrl.has_voice_direction())
        self.ctrl.interrupt_reply('current',self.ctrl.armed_at+1)
        self.heard(102.2)
        self.assertEqual(self.shown(),['surprised'])

    def test_neutral_opening_can_have_a_later_reaction(self):
        self.cues=[dict(emotion='amused',at_seconds=1.)]
        self.arm()
        self.heard(100.2); self.heard(100.9)
        self.assertEqual(self.shown(),[])
        self.heard(101.3); self.assertEqual(self.shown(),['amused'])

    def test_pursed_vowel_then_admission(self):
        self.cues=[dict(emotion='ou',at_seconds=0),dict(emotion='oops',at_seconds=1.05)]
        self.assertTrue(self.arm()['ok'])
        self.heard(101); self.heard(101.9)
        self.assertEqual(self.shown(),['ou'])
        self.app.voice_expression.assert_called_once_with('ou','plugin',1.05)
        self.heard(102.06)
        self.assertEqual(self.shown(),['ou','oops'])

    def test_two_admissions_in_one_reply_and_a_new_turn(self):
        self.cues=[dict(emotion=emotion,at_seconds=t) for t,emotion in
                   [(0,'ou'),(.4,'oops'),(1.9,'ou'),(2.3,'oops')]]
        self.assertEqual(self.arm()['beats'],4)
        for t in (101,101.41,102,102.91,103.31):
            self.heard(t)
        self.assertEqual(self.shown(),['ou','oops']*2)
        calls=self.app.voice_expression.call_args_list
        self.assertAlmostEqual(calls[0].args[2],.4)
        self.assertAlmostEqual(calls[2].args[2],.39)
        self.cues=self.cues[:2]
        self.arm()
        self.heard(103.38)  # tail of the previous reply
        self.heard(104); self.heard(104.41)
        self.assertEqual(self.shown(),['ou','oops']*3)

    def test_invalid_reply_preserves_previous(self):
        self.arm()
        with self.assertRaises(ValueError):
            self.ctrl.command({'op':'reply','cues':[dict(emotion='sad',at_seconds=i) for i in range(5)]})
        for bad in ([], self.cues[::-1], [{'emotion':'unknown_emotion','at_seconds':0}], [{'emotion':'sad','at_seconds':float('nan')}], [{'emotion':'sad','at_seconds':True}]):
            with self.assertRaises(ValueError): self.ctrl.command({'op':'reply','cues':bad})
        self.heard(101)
        self.assertEqual(self.shown(),['surprised'])

    def test_discovery_and_own_mistake_are_different_gestures(self):
        self.cues[1]['emotion']='oops'
        self.assertTrue(self.arm()['ok'])
        self.heard(101); self.heard(102.1)
        self.assertEqual(self.shown(),['surprised','oops'])
