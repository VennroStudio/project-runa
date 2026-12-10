"""Own the floor and the avatar's hands during a dance or a movie."""
import time

from roaming import containing, clamp, seated_yield_targets

DANCES = ("dance", "dance_swing")
TRACK_GAP_SECONDS = 6


class Leisure:
    def __init__(self, app):
        self.app = app
        self.mode = None
        self.point = None
        self.next_mode = None
        self.next_point = None
        self.departing = False
        self.deadline = 0
        self.reveal_at = None
        self.movie_point = None
        self.movie_dismissed = False
        self.chair_home = None
        self.music_playing = False
        self.music_grace_until = 0
        self.music_dismissed = self.swaying = False
        self.paused_dance = None
        self.unaccompanied_sway = False
        self.facing = 1
        self.chair_slide = None
        self.clear_since = None

    @property
    def busy(self):
        return bool(self.mode or self.departing)

    def film_changed(self, point):
        if point != self.movie_point:
            self.movie_dismissed = False
        self.movie_point = point

    def music_changed(self, playing):
        enabled = self.app.prefs.get("auto_music",True)
        if playing and enabled:
            self.music_grace_until = 0
            self.unaccompanied_sway = False
        elif self.music_playing:
            self.music_grace_until = time.monotonic()+TRACK_GAP_SECONDS if enabled else 0
            self.music_dismissed = False
        self.music_playing = bool(playing and enabled)

    def pause_dance(self, clip):
        if self.paused_dance is None:
            self.unaccompanied_sway = not self.music_playing and time.monotonic() >= self.music_grace_until
        self.paused_dance = clip

    def yield_to_work(self):
        if self.mode in DANCES and not self.departing:
            clip = self.mode
            if self.request(None):
                self.pause_dance(clip)

    def request(self, mode, point=None):
        app = self.app
        if not app.ready or not app.layout or app.workspace_entry:
            return False
        if mode in DANCES and not self.busy and (app.activities.uses_dance_hands or
                                                 app.activities.showing in ("code","think")):
            self.pause_dance(mode)
            return True
        self.paused_dance = None
        self.unaccompanied_sway = False
        if not self.busy and mode is None:
            return True
        previous = self.mode
        if mode in DANCES or (previous in DANCES and mode is None):
            if previous == mode and not self.departing:
                return True
            self.departing = False
            self.mode = self.next_mode = mode
            self.point = self.next_point = None
            self.reveal_at = self.chair_slide = self.chair_home = None
            app.window.set_opacity(1)
            app.activities.suspend(mode is not None)
            walk = app.walk
            free = not (walk.support and app.ledge_canvas) and not walk.flight
            if free and previous not in DANCES and walk.phase != "rest":
                walk.reset(time.monotonic())
            offset = app.frame_dance() if free else 0
            app.js("danceClip",mode,offset)
            return True
        if self.departing:
            self.next_mode, self.next_point = mode, point
            return True
        if (mode, point) == (self.mode, self.point):
            return True
        if previous in DANCES:
            app.js("danceClip",None,0)
        self.next_mode, self.next_point = mode, point
        self.departing = True
        self.deadline = time.monotonic() + 1.25
        self.reveal_at = None
        app.window.set_opacity(1)
        app.activities.suspend(True)
        app.work_positioned = False
        app.js("workPositioned", False)
        app.js("cursorPlay", 0, 0, 0)
        app.js("gaze", 0, 0)
        app.gaze = None
        app.walk.animate("warp_out", app.walk.direction)
        return True

    def stop(self):
        if self.music_playing or self.swaying:
            self.music_dismissed = True
        if self.movie_point is not None:
            self.movie_dismissed = True
        return self.request(None)

    def tick(self, now):
        app = self.app
        wants_movie = self.movie_point and app.prefs.get("auto_cinema", True) and not self.movie_dismissed
        target = self.next_mode if self.departing else self.mode
        music = (self.music_playing or now < self.music_grace_until) and not self.music_dismissed and app.prefs.get("auto_music",True)
        if wants_movie:
            self.request("cinema", self.movie_point)
        elif target == "cinema":
            self.request(None)
        elif self.paused_dance and not app.activities.suspended and not app.activities.showing and not app.activities.outcomes:
            if not app.activities.preferred(now)[0]:
                self.request(self.paused_dance)
        sway = bool((music or self.unaccompanied_sway) and not self.busy and not wants_movie)
        if sway != self.swaying:
            self.swaying = sway
            app.js("musicSway",sway)
        if self.departing and now >= self.deadline:
            self.arrive(now)
        if self.reveal_at is not None:
            alpha = min(1, max(0, (now-self.reveal_at)/.32))
            app.window.set_opacity(alpha)
            if alpha == 1:
                self.reveal_at = None

    def notice_pointer(self, now, px, py):
        app = self.app
        bounds = app.avatar_bounds
        if self.chair_home is None or not bounds or bounds["pose"] != "cinema":
            return
        x,y = app.window.get_position()
        home, limit = self.chair_home
        # Compare the visible figure with the center of this monitor. The
        # transparent window itself can extend much farther on one side.
        center = (home+limit+app.avatar_size[0])/2
        offset = x+(bounds["left"]+bounds["right"])/2-center
        if self.facing*offset > app.avatar_size[0]*.10:
            self.facing = -self.facing
            app.js("cinemaFacing",self.facing)
        if self.chair_slide:
            return
        local_x, local_y = px-x, py-y
        regions = bounds["regions"]
        row = [(l,r) for l,t,r,b in regions if t-3 <= local_y <= b+3]
        if any(l-3 <= local_x <= r+3 for l,r in row):
            left = min(l for l,r in row)
            right = max(r for l,r in row)
            low,high = sorted((home,limit))
            target = x
            for dest in seated_yield_targets(x,px,left,right):
                dest = clamp(dest,low,high)
                if px <= dest+left-4 or px >= dest+right+4:
                    target = dest
                    break
            self.clear_since = None
        elif x != home:
            # Keep the whole return path clear, including the original corner.
            blocked = any(min(home,x)+l-8 <= px <= max(home,x)+r+8 and t-8 <= local_y <= b+8
                          for l,t,r,b in regions)
            if blocked:
                self.clear_since = None
                return
            if self.clear_since is None:
                self.clear_since = now
            if now-self.clear_since < 1.5:
                return
            target = home
        else:
            return
        if target != x:
            self.chair_slide = (now,x,target,y)

    def move_chair(self, now):
        if self.chair_slide is None or self.departing:
            return
        start,x,target,y = self.chair_slide
        t = min(1,max(0,(now-start)/.30))
        self.app.window.move(round(x+(target-x)*t*t*(3-2*t)),y)
        if t == 1:
            self.chair_slide = None

    def arrive(self, now):
        app = self.app
        if not self.departing:
            return
        self.departing = False
        self.mode, self.point = self.next_mode, self.next_point
        x,y = app.window.get_position()
        w,h = app.avatar_size
        center = self.point or (x+w/2,y+h/2)
        area = containing(app.layout,*center)
        app.window.set_opacity(0)
        self.reveal_at = now
        app.walk.reset(now)
        self.chair_home = self.chair_slide = self.clear_since = None
        app.avatar_size = w,h = app.size_for_layout(app.layout)
        if self.mode == "cinema":
            side_margin = min(16, max(0, (area[2]-w)//2))
            x = area[0]+area[2]-w-side_margin
            direction = -1
            self.chair_home = (x, area[0]+side_margin)
            self.facing = direction
        else:
            x = round(clamp(center[0]-w/2,area[0],area[0]+area[2]-w))
            direction = 1
        app.land_on_floor(x,area[1]+area[3]-h)
        if self.mode:
            app.walk.phase = self.mode
            app.walk.animate(self.mode,direction)
            if self.mode == "cinema":
                app.js("cinemaFacing",self.facing)
        else:
            app.activities.suspend(False)

    def workspace_changed(self):
        if self.mode in DANCES:
            self.app.js("danceClip",None,0)
        self.chair_home = self.chair_slide = self.clear_since = None
        self.mode = self.next_mode = self.point = self.next_point = self.reveal_at = None
        self.paused_dance = None
        self.unaccompanied_sway = False
        self.departing = False
        self.movie_point = None
        self.movie_dismissed = False
        self.app.activities.suspend(False)
