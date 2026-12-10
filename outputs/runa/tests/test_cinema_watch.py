import sys
import unittest
from unittest.mock import Mock
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cinema_watch import CinemaWatch, Focus, MediaProbe, Player, WatchState, matches_video, visible_video, uncovered


class CinemaSignals(unittest.TestCase):
    def setUp(self):
        self.vlc = Focus(61, 321, 'vlc', 'Ursa — VLC', (0, 0, 1920, 1080), (960, 525))
        self.browser = replace(self.vlc, family='chromium', title='Ursa - YouTube - Google Chrome')
        self.player = Player('org.mpris.MediaPlayer2.vlc', 321, 'Playing', False,
                             {'xesam:url': 'file:///video/Ursa.mkv', 'xesam:title': 'Ursa'})

    def test_native_video_belongs_to_the_focused_process(self):
        self.assertTrue(matches_video(self.vlc, self.player, False))
        self.assertFalse(matches_video(self.vlc, replace(self.player, pid=999), False))
        self.assertFalse(matches_video(replace(self.vlc, family=''), self.player, False))
        self.assertFalse(matches_video(self.browser, self.player, True))

    def test_audio_is_excluded_even_in_a_fullscreen_video_player(self):
        for source in ('file:///music/song.flac', 'https://radio/sound.mp3?ts=1'):
            player = replace(self.player, fullscreen=True, metadata={'xesam:url': source})
            self.assertFalse(matches_video(self.vlc, player, False))
        player = replace(self.player, metadata={'xesam:mimeType': 'video/mp4'})
        self.assertTrue(matches_video(self.vlc, player, False))

    def test_browser_correlates_playback_to_the_foreground_tab_and_video(self):
        source = replace(self.player, bus='org.mpris.MediaPlayer2.chromium.instance321',
                         metadata={'xesam:title': 'Ursa'})
        self.assertTrue(matches_video(self.browser, source, True))
        self.assertFalse(matches_video(self.browser, source, False))
        self.assertFalse(matches_video(self.browser, replace(source, metadata={'xesam:title':'Radio news'}), True))
        self.assertFalse(matches_video(self.browser, replace(source, pid=999), True))
        self.assertTrue(matches_video(self.browser, replace(source, fullscreen=True), False))

    def test_unknown_geometry_uses_video_lock_but_hidden_player_is_excluded(self):
        probe = MediaProbe(None)
        probe.visible_element = Mock(return_value=None)
        probe.video_wake_lock = Mock(return_value=True)
        player = replace(self.player, bus='org.mpris.MediaPlayer2.chromium.instance321')
        self.assertTrue(probe.video_evidence(self.browser, player))
        probe.visible_element.return_value = False
        self.assertFalse(probe.video_evidence(self.browser, player))
        probe.visible_element.return_value = None
        probe.video_wake_lock.return_value = False
        self.assertFalse(probe.video_evidence(self.browser, player))
        self.assertTrue(probe.video_evidence(self.browser, replace(player, status='Paused')))
        probe.video_wake_lock.return_value = True
        self.assertFalse(probe.video_evidence(self.browser, replace(player, metadata={'xesam:title':'Other'})))

    def test_only_a_video_inhibitor_from_the_matching_browser_counts(self):
        probe = MediaProbe(None)
        props = {'GetInhibitors':['/lock'], 'GetReason':'Video Wake Lock', 'GetFlags':8,
                 'GetAppId':'/usr/bin/google-chrome-stable', 'GetToplevelXid':0}
        probe.call = lambda _bus, _name, _path, _iface, method: props[method]
        self.assertTrue(probe.video_wake_lock(self.browser.family,self.browser.xid))
        for key, value in [('GetReason','Playing audio'), ('GetAppId','firefox'),
                           ('GetToplevelXid',900), ('GetFlags',4)]:
            old, props[key] = props[key], value
            self.assertFalse(probe.video_wake_lock(self.browser.family,self.browser.xid))
            props[key] = old

    def test_visible_windowed_film_survives_focus_on_another_monitor(self):
        movie, chat = Mock(), Mock()
        watch = CinemaWatch.__new__(CinemaWatch)
        watch.wm = Mock()
        watch.wm.get_windows_stacked.return_value = [movie, chat]
        watch.wm.get_active_window.return_value = chat
        movie.is_minimized.return_value = chat.is_minimized.return_value = False
        movie.get_class_group_name.return_value = "Google-chrome"
        movie.get_name.return_value = self.browser.title
        chat.get_class_group_name.return_value = "Codex"
        movie.is_fullscreen.return_value = False
        chat.is_fullscreen.return_value = False
        movie.get_geometry.return_value = (1200, 600, 480, 320)
        chat.get_geometry.return_value = (0, 643, 1080, 1277)
        watch.screen = Mock()
        watch.screen.get_root_window.return_value.get_scale_factor.return_value = 1
        monitor = watch.screen.get_display.return_value.get_monitor_at_point.return_value
        monitor.get_workarea.return_value = Mock(x=1080,y=525,width=1920,height=1080)
        self.assertEqual([w.rect for w in watch.candidates()], [(1200,600,480,320)])
        chat.get_geometry.return_value = movie.get_geometry.return_value
        self.assertEqual(watch.candidates(), ())
        chat.is_minimized.return_value = True
        self.assertEqual([w.rect for w in watch.candidates()], [(1200,600,480,320)])
        movie.is_visible_on_workspace.return_value = False
        self.assertEqual(watch.candidates(), ())

    def test_background_browser_music_and_video_are_distinct(self):
        p=MediaProbe(None)
        track=replace(self.player,bus='org.mpris.MediaPlayer2.chromium.instance321',
                      metadata={'xesam:title':'Ursa','xesam:artist':['Lyra'],'xesam:album':'Sky'})
        p.players=Mock(return_value=[track])
        p.video_wake_lock=Mock(return_value=False)
        self.assertEqual(p.read_visible(()),(None,None,True))
        p.video_wake_lock.return_value=True
        self.assertEqual(p.read_visible(()),(None,None,False))
        p.players.return_value=[replace(track,status='Paused')]
        self.assertEqual(p.read_visible(()),(None,None,False))
        p.players.return_value=[replace(track,metadata={'xesam:title':'Browser tab'})]
        self.assertEqual(p.read_visible(()),(None,None,False))

    def test_playing_window_wins_over_paused_window_on_other_monitor(self):
        probe = MediaProbe(None)
        probe.players = Mock(return_value=[replace(self.player, status='Paused'), self.player])
        self.assertEqual(probe.read_visible((self.browser, self.vlc)), (self.vlc, self.player, False))

    def test_embedded_player_is_visible_only_in_exposed_part_of_window(self):
        window = (-950,100,800,540)
        inset = (-900,180,240,135)
        self.assertTrue(visible_video((window,),inset))
        self.assertTrue(visible_video(uncovered(window,[(-500,100,350,540)]),inset))
        self.assertFalse(visible_video(uncovered(window,[inset]),inset))
        self.assertFalse(visible_video(uncovered(window,[(-900,180,120,135),(-780,180,120,135)]),inset))
        self.assertFalse(visible_video((window,),(-900,950,240,135)))
        self.assertFalse(visible_video((window,),(-900,180,1,1)))

    def test_pause_resume_focus_loss_and_monitor_changes_notify_once(self):
        events = []
        state = WatchState(events.append)
        state.sample(0, self.vlc, self.player)
        state.sample(1, self.vlc, self.player)
        paused = replace(self.player, status='Paused')
        state.sample(3, self.vlc, paused)
        state.sample(5, self.vlc, self.player)
        second = replace(self.vlc, point=(-960, 525))
        state.sample(6, second, self.player)
        state.sample(7, second, self.player)
        state.sample(8, None, None)
        state.sample(9, None, None)
        state.sample(10, None, None)
        self.assertEqual(events, [(960, 525), (-960, 525), None])

    def test_pause_cannot_start_a_scene_and_expires_after_playback(self):
        events = []
        state = WatchState(events.append)
        paused = replace(self.player, status='Paused')
        for t in (0, 2):
            state.sample(t, self.vlc, paused)
        for t in (3, 5):
            state.sample(t, self.vlc, self.player)
        for t in (6, 8, 24, 26):
            state.sample(t, self.vlc, paused)
        self.assertEqual(events, [(960, 525), None])

    def test_disappearing_player_and_stopped_track_release_the_scene(self):
        for ending in (None, replace(self.player, status='Stopped'),
                       replace(self.player, status='Paused', metadata={'mpris:trackid':'/other'})):
            events = []
            state = WatchState(events.append)
            for t, source in ((0,self.player),(1,self.player),(2,ending),(3,ending)):
                state.sample(t, self.vlc, source)
            self.assertEqual(events, [(960, 525), None])

    def test_seek_without_player_holds_same_visible_tab_until_resume_or_timeout(self):
        events=[]
        state=WatchState(events.append)
        for t in (0,1):state.sample(t,self.browser,self.player)
        for t in (2,4,12):state.sample(t,None,None,(self.browser,))
        state.sample(13,self.browser,self.player)
        self.assertEqual(events,[self.browser.point])
        for t in (14,20,29,30):state.sample(t,None,None,(self.browser,))
        self.assertEqual(events,[self.browser.point,None])

    def test_seek_can_temporarily_change_track_or_clear_metadata(self):
        state = WatchState(Mock())
        for t in (0, 1):
            state.sample(t, self.browser, self.player)
        for t, status in ((2, 'Paused'), (4, 'Stopped'), (6, 'Paused')):
            state.sample(t, self.browser, replace(self.player, status=status, metadata={}), (self.browser,))
        state.sample(8, self.browser, self.player)
        state.notify.assert_called_once_with(self.browser.point)

    def test_switching_tabs_releases_cinema_during_buffering(self):
        events=[]
        state=WatchState(events.append)
        for t in (0,1):state.sample(t,self.browser,self.player)
        for t in (2,3):state.sample(t,None,None,(replace(self.browser,title="Other page"),))
        self.assertEqual(events,[self.browser.point,None])

    def test_teardown_releases_only_the_private_accessibility_connection(self):
        probe = MediaProbe(None)
        private = probe.accessibility = Mock()
        private.is_closed.return_value = False
        session = probe.session = Mock()
        probe.close()
        probe.close()
        private.close_sync.assert_called_once_with(None)
        session.close_sync.assert_not_called()
