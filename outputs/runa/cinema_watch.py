"""Observe desktop music playback and visible X11 video players."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import mimetypes
import os
from pathlib import PurePosixPath
import re
import time
from urllib.parse import unquote, urlsplit

import gi
from gi.repository import Gio, GLib


@dataclass(frozen=True)
class Focus:
    xid: int
    pid: int
    family: str
    title: str
    rect: tuple
    point: tuple
    exposed: tuple = ()


@dataclass(frozen=True)
class Player:
    bus: str
    pid: int
    status: str
    fullscreen: bool
    metadata: dict


VIDEO_GRACE_SECONDS = 15
BROWSERS = {'chromium', 'firefox'}
NATIVE = {'mpv', 'vlc', 'totem', 'celluloid', 'haruna', 'smplayer', 'parole',
          'dragonplayer', 'clapper', 'kaffeine', 'bomi'}
PREFIX = 'org.mpris.MediaPlayer2.'
MPRIS = '/org/mpris/MediaPlayer2'
ROOT_IFACE = 'org.mpris.MediaPlayer2'
DBUS = 'org.freedesktop.DBus'
DBUS_PATH = '/org/freedesktop/DBus'
AX = 'org.a11y.atspi.'
AX_ROOT = '/org/a11y/atspi/accessible/root'


def family(name):
    parts = re.findall(r'[a-z0-9]+', name.lower())
    if {'chromium', 'chrome', 'brave', 'vivaldi', 'msedge'}.intersection(parts) or 'microsoft-edge' in name.lower():
        return 'chromium'
    if {'firefox', 'librewolf', 'waterfox'}.intersection(parts):
        return 'firefox'
    return next((part for part in parts if part in NATIVE), '')


def media_kind(metadata):
    mime = metadata.get('xesam:mimeType') or metadata.get('mpris:mimeType')
    if not mime:
        try:
            path = unquote(urlsplit(str(metadata.get('xesam:url', ''))).path)
        except ValueError:
            return ''
        suffix = PurePosixPath(path).suffix.lower()
        if suffix in ('.mkv', '.m4v', '.ts', '.m2ts', '.ogv', '.vob'):
            return 'video'
        mime = mimetypes.guess_type(path)[0]
    return str(mime or '').lower().partition('/')[0]


def title_matches(window, media):
    window_words = ' '.join(re.findall(r'\w+', window.casefold()))
    media_words = ' '.join(re.findall(r'\w+', str(media or '').casefold()))
    return bool(media_words and f' {media_words} ' in f' {window_words} ')


def matches_video(focus, player, visible_video):
    source_family = family(player.bus.removeprefix(PREFIX))
    if not focus.pid or focus.pid != player.pid or not focus.family or focus.family != source_family:
        return False
    kind = media_kind(player.metadata)
    if kind == 'audio':
        return False
    if focus.family in BROWSERS:
        return title_matches(focus.title, player.metadata.get('xesam:title')) and (player.fullscreen or visible_video)
    return kind == 'video' or player.fullscreen


def intersection(first, second):
    x,y,w,h = first
    a,b,c,d = second
    left,top = max(x,a),max(y,b)
    width,height = min(x+w,a+c)-left,min(y+h,b+d)-top
    return (left,top,width,height) if width > 0 and height > 0 else None


def uncovered(rect, blockers):
    parts = [rect]
    for blocker in blockers:
        remaining = []
        for part in parts:
            cut = intersection(part, blocker)
            if cut is None:
                remaining.append(part)
                continue
            x,y,w,h = part
            a,b,c,d = cut
            strips = ((x,y,w,b-y), (x,b+d,w,y+h-b-d), (x,b,a-x,d), (a+c,b,x+w-a-c,d))
            remaining.extend(r for r in strips if r[2] and r[3])
        parts = remaining
        if not parts:
            break
    return tuple(parts)


def visible_video(regions, video):
    # Reject offscreen elements and tiny thumbnails, including a sliver of a
    # player behind another window. Coordinates are desktop-relative pixels.
    for rect in regions:
        visible = intersection(rect, video)
        if visible and min(visible[2:]) >= 24 and max(visible[2:]) >= 48:
            return True
    return False


class WatchState:
    def __init__(self, notify):
        self.notify = notify
        self.last_source = None
        self.window_title = None
        self.last_playing = 0
        self.target = self.pending = None
        self.since = 0

    def sample(self, now, focus, player, visible=()):
        point = None
        if player and focus:
            track = next((player.metadata[k] for k in ('mpris:trackid', 'xesam:url', 'xesam:title')
                          if player.metadata.get(k)), None)
            source = (focus.xid, player.bus, player.pid, track)
            if player.status == 'Playing':
                self.last_source, self.last_playing = source, now
                self.window_title = focus.title
                point = focus.point
            elif player.status == 'Paused' and source == self.last_source and now-self.last_playing <= VIDEO_GRACE_SECONDS:
                if self.target is not None:
                    point = focus.point
        if point is None and self.last_source and self.target is not None and now-self.last_playing <= VIDEO_GRACE_SECONDS:
            # Seeking can remove the player or its video wake lock altogether.
            # Only retain the film while its window and tab are still visible.
            xid,_,pid,_ = self.last_source
            owner = next((w for w in visible if w.xid == xid and w.pid == pid and w.title == self.window_title),None)
            if owner:
                point = owner.point
        if point is None:
            self.last_source = None
        if self.pending != point:
            self.pending, self.since = point, now
        elif self.target != point and now-self.since >= .6:
            self.target = point
            self.notify(point)


class MediaProbe:
    """All cross-process requests run serially on one worker, with cancellation."""
    def __init__(self, cancel):
        self.cancel = cancel
        self.session = self.accessibility = None

    def call(self, bus, dest, path, interface, method, signature=None, values=()):
        args = GLib.Variant(signature, values) if signature else None
        return bus.call_sync(dest, path, interface, method, args, None,
                             Gio.DBusCallFlags.NO_AUTO_START, 700, self.cancel).unpack()[0]

    def close(self):
        bus, self.accessibility = self.accessibility, None
        self.session = None
        if bus is not None and not bus.is_closed():
            try:
                bus.close_sync(None)
            except GLib.Error:
                pass

    def owner_pid(self, bus, owner):
        return self.call(bus, DBUS, DBUS_PATH, DBUS, 'GetConnectionUnixProcessID', '(s)', (owner,))

    def visible_element(self, focus):
        # Chromium exposes playback via MPRIS, but omits Fullscreen and the media
        # type. Ask the matching browser frame for video rectangles over AT-SPI.
        if self.accessibility is None or self.accessibility.is_closed():
            address = self.session.call_sync('org.a11y.Bus', '/org/a11y/bus', 'org.a11y.Bus', 'GetAddress',
                                             None, None, Gio.DBusCallFlags.NONE, 700, self.cancel).unpack()[0]
            flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
            self.accessibility = Gio.DBusConnection.new_for_address_sync(address, flags, None, self.cancel)
        bus = self.accessibility
        apps = self.call(bus, AX+'Registry', AX_ROOT, AX+'Accessible', 'GetChildren')
        # AT-SPI encodes roles as a bit set. VIDEO has role number 107.
        rule = ([0, 0], 1, {}, 1, [0, 0, 0, 1 << (107-96)], 2, [], 1, False)
        has_bounds = False
        for app, root in apps:
            try:
                if self.owner_pid(bus, app) != focus.pid:
                    continue
                frames = self.call(bus, app, root, AX+'Accessible', 'GetChildren')
                for owner, frame in frames:
                    name = self.call(bus, owner, frame, DBUS+'.Properties', 'Get', '(ss)', (AX+'Accessible', 'Name'))
                    if name != focus.title:
                        continue
                    # Reading frame semantics activates Chromium's lazily populated
                    # renderer accessibility tree, even on a fresh browser profile.
                    self.call(bus, owner, frame, AX+'Accessible', 'GetAttributes')
                    videos = self.call(bus, owner, frame, AX+'Collection', 'GetMatches',
                                       '((aiia{ss}iaiiasib)uib)', (rule, 1, 24, True))
                    for dest, path in videos:
                        bounds = self.call(bus, dest, path, AX+'Component', 'GetExtents', '(u)', (0,))
                        has_bounds |= min(bounds[2:]) > 0
                        if visible_video(focus.exposed or (focus.rect,), bounds):
                            return True
            except GLib.Error:
                continue
        return False if has_bounds else None

    def video_wake_lock(self, browser, xid=None):
        manager = 'org.gnome.SessionManager'
        def get(path, method):
            return self.call(self.session, manager, path, manager+'.Inhibitor', method)
        try:
            paths = self.call(self.session, manager, '/org/gnome/SessionManager', manager, 'GetInhibitors')
        except GLib.Error:
            return False
        for path in paths:
            try:
                if get(path, 'GetReason').casefold() != 'video wake lock':
                    continue
                if (get(path, 'GetFlags') & 8 and family(get(path, 'GetAppId')) == browser
                        and (xid is None or get(path, 'GetToplevelXid') in (0, xid))):
                    return True
            except GLib.Error:
                continue
        return False

    def video_evidence(self, focus, player):
        if matches_video(focus, player, False):
            return True
        if not matches_video(focus, player, True):
            return False
        try:
            bounds_match = self.visible_element(focus)
        except GLib.Error:
            bounds_match = None
        if bounds_match is not None:
            return bounds_match
        # A pause can retain a previously confirmed track in WatchState, but
        # cannot start cinema by itself. Browsers release their lock on pause.
        return player.status == 'Paused' or self.video_wake_lock(focus.family, focus.xid)

    def playing_music(self, player):
        md = player.metadata
        kind = media_kind(md)
        if player.status != 'Playing' or player.fullscreen or kind == 'video':
            return False
        if kind == 'audio':
            return bool(md.get('xesam:title') or md.get('xesam:url'))
        if not (md.get('xesam:title') and md.get('xesam:artist') and md.get('xesam:album')):
            return False
        browser = family(player.bus.removeprefix(PREFIX))
        return browser not in BROWSERS or not self.video_wake_lock(browser)

    def read_visible(self, windows):
        players = list(self.players())
        paused = (None, None)
        for window in windows:
            for player in players:
                if not self.video_evidence(window, player):
                    continue
                if player.status == 'Playing':
                    return window, player, False
                if paused[0] is None:
                    paused = (window, player)
        return (*paused, any(self.playing_music(p) for p in players))

    def players(self):
        if self.session is None or self.session.is_closed():
            self.session = Gio.bus_get_sync(Gio.BusType.SESSION, self.cancel)
        bus = self.session
        names = self.call(bus, DBUS, DBUS_PATH, DBUS, 'ListNames')
        for name in names:
            if not name.startswith(PREFIX):
                continue
            try:
                owner = self.call(bus, DBUS, DBUS_PATH, DBUS, 'GetNameOwner', '(s)', (name,))
                pid = self.owner_pid(bus, owner)
                props = self.call(bus, owner, MPRIS, DBUS+'.Properties', 'GetAll', '(s)', (ROOT_IFACE+'.Player',))
                if props.get('PlaybackStatus') not in ('Playing', 'Paused'):
                    continue
                root = self.call(bus, owner, MPRIS, DBUS+'.Properties', 'GetAll', '(s)', (ROOT_IFACE,))
                yield Player(name, pid, props['PlaybackStatus'], root.get('Fullscreen') is True, props.get('Metadata', {}))
            except GLib.Error:
                continue


class CinemaWatch:
    def __init__(self, screen, on_target, on_music):
        self.on_music = on_music
        self.screen = screen
        self.state = WatchState(on_target)
        self.pool = self.job = None
        self.timer = 0
        if not hasattr(screen, 'get_window_manager_name'):
            return
        try:
            gi.require_version('Wnck', '3.0')
            from gi.repository import Wnck
        except (ValueError, ImportError):
            return
        self.wm = Wnck.Screen.get(screen.get_number())
        if self.wm is None:
            return
        self.cancel = Gio.Cancellable()
        self.probe = MediaProbe(self.cancel)
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='runa-video')
        self.timer = GLib.timeout_add(650, self.tick)

    def candidates(self):
        workspace = self.wm.get_active_workspace()
        if workspace is None:
            return ()
        result = []
        covered = []
        active = self.wm.get_active_window()
        for window in reversed(self.wm.get_windows_stacked()):
            if (window.get_pid() == os.getpid() or window.is_minimized()
                    or not window.is_visible_on_workspace(workspace) or not window.is_in_viewport(workspace)):
                continue
            rect = tuple(window.get_geometry())
            x, y, w, h = rect
            if w > 0 and h > 0:
                item = self.window_focus(window, rect, covered)
                if item and window == active:
                    result.insert(0, item)
                elif item:
                    result.append(item)
                covered.append(rect)
        return tuple(result)

    def window_focus(self, window, rect, covered):
        app = family(window.get_class_group_name() or window.get_class_instance_name() or '')
        if not app:
            return None
        exposed = uncovered(rect, covered)
        if not visible_video(exposed, rect):
            return None
        x, y, w, h = rect
        scale = max(1, self.screen.get_root_window().get_scale_factor())
        monitor = self.screen.get_display().get_monitor_at_point((2*x+w)//(2*scale), (2*y+h)//(2*scale))
        if monitor is None:
            return None
        area = monitor.get_workarea()
        point = (area.x+area.width//2, area.y+area.height//2)
        return Focus(window.get_xid(), window.get_pid(), app, window.get_name() or '', rect, point, exposed)

    def tick(self):
        current = self.candidates()
        now = time.monotonic()
        if self.job is not None and self.job.done():
            try:
                seen, player, music = self.job.result()
            except GLib.Error:
                seen = player = None
                music = False
            if seen in current or (seen is None and self.request == current):
                self.state.sample(now, seen, player, current)
            self.on_music(music and self.state.target is None)
            self.job = None
        if not current:
            self.state.sample(now, None, None)
        if self.job is None:
            self.request = current
            self.job = self.pool.submit(self.probe.read_visible, current)
        return True

    def close(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.pool:
            self.cancel.cancel()
            self.pool.submit(self.probe.close)
            self.pool.shutdown(wait=False)
            self.pool = self.job = None
