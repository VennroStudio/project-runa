"""A short, interruptible dash to the monitor edge and a peek back."""
from roaming import clamp, containing


def smooth(value):
    t = clamp(value, 0, 1)
    return t * t * (3 - 2 * t)


class PlayfulExit:
    def __init__(self, app):
        self.app = app
        self.phase = None
        self.last = 0

    def start(self, now):
        app = self.app
        walk = app.walk
        if self.phase:
            return {"ok": True, "status": "already performing"}
        if (app.leisure.busy or app.workspace_entry or not app.layout or app.floor_target
                or walk.flight or walk.warp_target or walk.pose[0] not in ("still", "sit", "walk")):
            return {"ok": False, "reason": "Runa is in another transition"}
        self.seat = walk.support
        self.phase = "prepare"
        self.since = self.last = now
        app.activities.suspend(True)
        if self.seat:
            walk.leave_ledge()
        return {"ok": True, "status": "started"}

    def stop(self):
        if not self.phase:
            return
        app = self.app
        self.phase = None
        app.js("playfulOffset", 0)
        if not app.walk.flight:
            app.walk.animate("still", app.walk.direction)
        if not app.leisure.busy:
            app.activities.suspend(False)

    def advance(self, now):
        app = self.app
        walk = app.walk
        if not self.phase:
            return False
        if app.leisure.busy or not app.layout:
            self.stop()
            return False
        if walk.flight:
            walk.step(now)
            return True
        x, y = app.window.get_position()
        w, h = app.avatar_size
        dt = clamp(now - self.last, 0, .1)
        self.last = walk.last = now
        if self.phase == "prepare":
            area = self.area = containing(app.layout, x + w / 2, y + h / 2)
            self.origin = x
            left, right = area[0], area[0] + area[2] - w
            self.direction = -1 if x - left < right - x else 1
            self.edge = left if self.direction == -1 else right
            self.phase, self.since = "approach", now
        if self.area not in app.layout:
            self.stop()
            return False
        if self.phase in ("approach", "return"):
            target = self.edge if self.phase == "approach" else self.origin
            delta = target - x
            if abs(delta) > 2 and now - self.since < 4:
                direction = 1 if delta > 0 else -1
                walk.animate("walk", direction)
                stride = min(abs(delta), max(1, round(h * 1.65 * dt)))
                app.window.move(x + direction * stride, y)
                app.js("walkDistance", stride / h, max(.2, (abs(delta) - stride) / h))
                return True
            if self.phase == "return" or abs(delta) > 2:
                self.stop()
                if self.seat and not walk.support:
                    seat = next((s for s in walk.ledges(x,y,w,h) if s[1:3] == self.seat[1:3]), None)
                    if seat:
                        walk.support, walk.phase = seat, "warp_ledge"
                return True
            self.phase, self.since = "dash", now
        age = now - self.since
        side = self.direction
        if age < .57:
            walk.animate("walk", side)
            amount = smooth(age / .57)
            app.js("walkDistance", dt * 1.15, .55)
        elif age < .91:
            amount = 1
        elif age < 1.40:
            walk.animate("peek", -side)
            amount = 1 - .55 * smooth((age - .91) / .49)
        elif age < 2.12:
            amount = .45
        else:
            walk.animate("walk", -side)
            amount = .45 * (1 - smooth((age - 2.12) / .64))
            app.js("walkDistance", dt * .7, .35)
        app.js("playfulOffset", round(100 * amount, 2) * side)
        if age >= 2.76:
            self.phase, self.since = "return", now
        return True
