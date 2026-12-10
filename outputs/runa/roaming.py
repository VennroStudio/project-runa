"""Move Runa across the desktop and perch at the frame of a visible window."""
from collections import deque
from dataclasses import dataclass
from work_scenes import KINDS
import heapq
import math
import time


def clamp(value, lo, hi):
    return max(lo, min(value, hi))


def preferred_seat(choices):
    owner = min(choices,key=lambda site: site[0])[1]
    return max((site for site in choices if site[1]==owner),key=lambda site: site[4])


def seated_yield_targets(x, pointer_x, left, right):
    """Try the shorter slide first, leaving room around the pointer."""
    return sorted((pointer_x-right-14, pointer_x-left+14), key=lambda dest: abs(dest-x))


def ledge_offset(height):
    """Projection of the support plane in the unextended viewport (logical pixels)."""
    return height-1


def recline_direction(support):
    return support[7] if support and len(support)>7 else 0


def perch_width(support,width,height):
    return max(width,math.ceil(height*1.14)) if recline_direction(support) else width


def perch_hip(support,width,height):
    return support[4]+perch_width(support,width,height)*(.50-.10*recline_direction(support))


def overlap(x, y, w, h, rect):
    rx, ry, rw, rh = rect
    return max(0, min(x+w, rx+rw)-max(x, rx))*max(0, min(y+h, ry+rh)-max(y, ry))


def containing(areas, x, y):
    """Use the nearest work area also when the pointer lies in a panel or gap."""
    def distance(a):
        l,t,w,h=a
        return math.hypot(x-clamp(x,l,l+w),y-clamp(y,t,t+h))
    return min(areas,key=distance)


def gaps(a,b):
    x,y,w,h=a
    l,t,r,d=b
    return max(0,l-x-w,x-l-r),max(0,t-y-h,y-t-d)


def monitor_path(areas,start,end):
    # Prefer contiguous work areas; avoid cutting across a gap in an L-shaped layout.
    queue=[(0,[start])]
    visited=set()
    while queue:
        cost,path=heapq.heappop(queue)
        current=path[-1]
        if current==end:return path
        if current in visited:continue
        visited.add(current)
        x,y,w,h=current
        for other in areas:
            if other in visited:continue
            l,t,r,d=other
            distance=math.hypot((l+r/2)-(x+w/2),(t+d/2)-(y+h/2))
            dx,dy=gaps(current,other)
            corner=(max(x,l)>=min(x+w,l+r) and max(y,t)>=min(y+h,t+d))
            heapq.heappush(queue,(cost+distance+20*math.hypot(dx,dy)+10000*corner,path+[other]))


@dataclass(frozen=True)
class Jump:
    x: int
    y: int
    direction: int
    motion: str = "jump"


class PositionFeedback:
    """Track a waypoint across integral steps and asynchronous WM updates."""

    def __init__(self):
        self.pending=None
        self.accepted=None

    def accept(self,target,actual):
        self.pending=None
        self.accepted=(target,actual)

    def reached(self,target,actual):
        if self.accepted==(target,actual):
            return True
        if max(abs(x-y) for x,y in zip(target,actual))<=1:
            self.accept(target,actual)
            return True
        return False

    def move(self,win,now,target,actual,step):
        distance=math.dist(actual,target)
        if self.pending!=target or distance<self.best_distance:
            self.pending=target
            self.accepted=None
            self.best_distance=distance
            self.since=now
            self.retried=False
        elif now-self.since>=.30:
            self.accept(target,actual)
            return False
        elif self.retried or now-self.since<.15:
            return False
        else:
            self.retried=True
        win.move(*step)
        return True


def crossing(a,b,w,h,look=False):
    """Plan a grounded approach, an optional look, and a landing on b."""
    x,y,aw,ah=a
    l,t,bw,bh=b
    floor=y+ah-h
    landing=t+bh-h
    shared_y=min(y+ah,t+bh)-max(y,t)
    shared_x=min(x+aw,l+bw)-max(x,l)
    if shared_y>0 and (shared_x<=0 or shared_y>=shared_x):
        direction=1 if l+bw/2>x+aw/2 else -1
        edge=x+aw if direction==1 else x
        far=l if direction==1 else l+bw
        # The hips stay just inside the source screen; leaning carries the
        # head across. For non-touching displays use the actual far edge.
        near=round(edge-w/2-direction*w*(.075 if look else .32))
        end=round(clamp(far-w/2+direction*w*.57,l,l+bw-w))
        before=[(near,floor)]
        gripping=look and floor-landing>h*.70 and abs(far-edge)<w*.23
        if gripping:
            # Below the neighbouring monitor even the hand is outside the desktop.
            # Push off with the whole avatar on the source display first.
            before[0]=(round(clamp(near,x,x+aw-w)),floor)
            before.append(Jump(near,round(landing+.60*h),direction,"catch_edge"))
        level=abs(floor-landing)<=1 and abs(far-edge)<=1
        after=[(end,landing) if level else Jump(end,landing,direction,"vault" if gripping else "jump")]
        return before,after,"peek_hold" if gripping else "peek",direction
    down=t+bh/2>y+ah/2
    if shared_x>0:
        at=round((max(x,l)+min(x+aw,l+bw)-w)/2)
        end=round(clamp(at,l,l+bw-w))
    else:
        at=round(clamp(l,x,x+aw-w))
        end=round(clamp(x,l,l+bw-w))
    before=[(at,floor)]
    if look and not down and floor-landing>h*.70:
        before.append(Jump(at,round(landing+.60*h),1,"catch_edge"))
        return before,[Jump(end,landing,1,"vault")],"peek_hold",1
    return before,[Jump(end,landing,1)],"peek_down" if down else "peek_up",1


class Walk:
    def __init__(self,app):
        self.app=app
        self.pose=None
        self.work_kind=None
        self.work_target=None
        self.window_stack=None
        self.reset(time.monotonic())

    def reset(self,now):
        self.route=deque()
        self.position=PositionFeedback()
        self.portal_position=None
        self.peek_source=None
        self.manual_peek=False
        self.grip_edge=None
        self.after_peek=deque()
        self.cursor_area=None
        self.cursor_engaged=False
        self.protest_source=None
        self.reconcile_on_seat=False
        self.social_until=0
        self.destination=None
        self.support=None
        self.tracked_seat=None
        self.tracked_stack=None
        self.tracked_rect=None
        self.recline_row=None
        self.dismount_shift=0
        self.unreachable_seats=set()
        self.covered_since=None
        self.phase="rest"
        self.wait_until=now
        self.last=now
        self.next_scan=0
        self.pointer=None
        self.avoid_origin=None
        self.avoid_seat=None
        self.resume_route=None
        self.clear_since=None
        self.ledge_shift=0
        self.step_aside=0
        self.warp_target=None
        self.flight=None
        self.laugh_until=0
        self.walk_speed=0.0
        self.walk_fraction=0.0
        self.work_shift=None
        self.work_insets=(0,0)
        self.avoid_until=0
        self.pose=None
        self.direction=1
        self.animate("still",1)

    def can_play_with_cursor(self):
        if self.manual_peek or self.flight or self.warp_target or not self.pose:
            return False
        if self.protest_source and self.phase in ("approach_seam","follow"):
            return False
        if self.support:
            return self.phase=="sit" and self.pose[0]=="sit"
        return (self.phase in ("rest","return","follow","approach_seam","avoid") and
                self.pose[0] in ("still","walk"))

    def set_work(self,kind,target=None):
        """A target is a point in desktop coordinates; otherwise use the pointer."""
        if kind is not None and kind not in KINDS:
            raise ValueError(f"Unknown work scene: {kind}")
        if self.work_kind not in (None,"think","code") and kind in (None,"think","code"):
            self.cursor_area=None
            if self.phase=="work_rest":
                self.phase="rest"
                self.next_scan=0
        if kind!=self.work_kind:
            self.work_shift=None
            self.work_insets=(0,0)
        if kind not in (None,"think","code"):
            self.protest_source=None
            self.reconcile_on_seat=False
        self.work_kind=kind
        self.work_target=tuple(target) if target is not None else None

    def center_for_work(self,x,y,w,h):
        point=self.work_target or self.pointer or (x+w/2,y+h/2)
        left,top,width,height=containing(self.app.layout,*point)
        position=(round(left+(width-w)/2),round(top+(height-h)/2))
        if not self.support and self.position.reached(position,(x,y)):
            self.phase="work_center"
            self.animate("still",self.direction)
        else:
            self.phase="work_portal"
            self.warp_target=position
            self.animate("warp_out",self.direction)

    def position_for_work(self,area,x,y,w,h):
        if self.manual_peek:return False
        if self.phase=="work_center" and self.work_kind!="computer":
            # The working pose is in the middle of the screen. Descend once,
            # then hand the grounded figure back to its normal navigation.
            self.return_home(area,x,w,h)
            floor=area[1]+area[3]-h
            if y!=floor:
                self.start_jump(Jump(x,floor,self.direction),x,y,h)
                return True
        if self.work_kind in (None,"think") or self.pose[0]=="peek_hold" or self.phase in ("peek_goodbye","avoid","wait_clear","ledge_step","ledge_slide"):
            return False
        # Typing uses the hands. Keep any route, including the landing and
        # subsequent waypoints that belong to a monitor crossing.
        if self.work_kind=="code":
            if self.phase=="sit" and recline_direction(self.support):
                self.leave_ledge()
                return True
            return False
        # A portal, ledge movement or landing owns its animation callbacks.
        # On the next stable frame, use the most recent request.
        if self.support and self.phase not in ("sit","notice","seated_annoyed"):
            return False
        if recline_direction(self.support):
            # A prop or chair needs an upright pose with enough headroom.
            self.leave_ledge()
            return True
        if self.work_kind!="computer" and not self.support:
            if self.phase in ("follow","approach_seam") and y!=area[1]+area[3]-h:
                return False
        self.route.clear()
        self.after_peek.clear()
        self.destination=self.resume_route=None
        if self.support:
            if self.work_kind=="computer":
                self.phase="work_rise"
                self.animate("rise",self.direction)
            else:
                self.phase="sit"
                self.animate("sit",self.direction)
            # Continue through support validation and alignment every frame.
            return False
        if self.work_kind=="computer":
            self.center_for_work(x,y,w,h)
        else:
            self.phase="work_rest"
            self.animate("still",self.direction)
        return True

    def animate(self,mode,direction):
        pose=mode,direction
        if self.pose!=pose:
            self.walk_fraction=0.0
            self.pose=pose
            if mode!="sit":
                self.tracked_seat=self.tracked_stack=self.tracked_rect=None
            self.app.js("travel",*pose)

    def support_translation(self):
        """Watch cached compositor frames; only movement of the occupied window drives the feet."""
        if self.phase!="sit" or not self.support or self.pose[0]!="sit" or not self.window_stack:
            return 0
        visible=self.window_stack.visible
        seat=self.support[1:3]
        if self.tracked_seat==seat and self.tracked_stack is visible:return 0
        rect=next((rect for xid,rect in visible if xid==seat[0]),None)
        old=self.tracked_rect if self.tracked_seat==seat else None
        self.tracked_seat,self.tracked_stack,self.tracked_rect=seat,visible,rect
        if old is None or old==rect:return 0
        self.next_scan=0
        if rect is None or old[2:]!=rect[2:]:return 0
        return rect[0]-old[0]

    def make_room_for_laugh(self,now):
        if self.phase!="workspace_entry" and not self.support and not self.flight and self.pose and self.pose[0] in ("walk","still"):
            self.laugh_until=now+1.85
            self.animate("still",self.direction)

    def travel_pixels(self,speed,dt):
        # GTK positions are integral. Carry the remainder so cadence does not
        # depend on whether the compositor ticks at 60, 120 or 144 Hz.
        total=self.walk_fraction+speed*dt
        pixels=int(total)
        self.walk_fraction=total-pixels
        return pixels

    def animation_event(self,kind,data):
        if kind=="seated" and self.phase in ("landing","ledge_slide"):
            if self.phase=="landing":self.phase="sit"
            self.animate("sit",self.direction)
            if self.reconcile_on_seat:
                self.reconcile(self.last)
        elif kind=="protested" and self.phase=="seated_annoyed":
            self.phase="rise_to_follow"
            self.animate("rise",self.direction)
        elif kind=="stood" and self.support and (self.phase=="work_rise" or
                (self.work_kind not in (None,"think","code") and not self.manual_peek and self.phase in ("rising","rise_to_follow"))):
            self.step_aside=0
            if self.work_kind=="computer":
                self.center_for_work(*self.app.window.get_position(),*self.app.avatar_size)
            else:
                self.phase="landing"
                self.animate("settle",self.direction)
        elif kind=="stood" and self.phase=="rise_to_follow":
            w,h=self.app.avatar_size
            x=self.support[4]
            source=containing(self.app.layout,x+w/2,self.support[3])
            if self.destination not in self.app.layout or self.destination==source:
                self.phase="landing"
                self.animate("settle",self.direction)
            else:
                self.approach_cursor(source,x,w,h,from_seat=True)
        elif kind=="stood" and self.phase=="rising":
            if self.step_aside:
                self.phase="ledge_step"
                self.ledge_shift+=self.step_aside
                self.step_aside=0
                self.next_scan=0
            else:self.leave_ledge()
        elif kind=="hidden" and self.pose and self.pose[0]=="warp_out":
            self.portal_position=self.warp_target
            if self.phase=="work_portal" and self.warp_target:
                self.support=None
                self.step_aside=self.ledge_shift=0
                self.phase="work_arrival"
                self.app.land_on_floor(*self.warp_target)
                self.warp_target=None
            elif self.phase=="warp_ledge" and self.support:
                self.phase="landing"
                self.app.set_ledge_canvas(True)
                self.align_to_ledge()
                self.animate("arrive",self.direction)
            elif self.phase=="warp_to_seam" and self.warp_target:
                self.support=None
                self.step_aside=self.ledge_shift=0
                self.phase="seam_arrival"
                self.app.land_on_floor(*self.warp_target)
                self.warp_target=None
            elif self.warp_target:
                self.app.set_ledge_canvas(False)
                self.app.window.move(*self.warp_target)
                self.warp_target=None
                self.animate("warp_in",self.direction)
        elif kind=="visible" and self.pose and self.pose[0]=="warp_in":
            if self.portal_position is not None:
                # The landing acknowledgement (or the full reveal animation)
                # has elapsed. The current allocation is the permitted endpoint.
                self.position.accept(self.portal_position,tuple(self.app.window.get_position()))
                self.portal_position=None
            if self.phase=="work_emerging":
                self.phase="work_center"
            self.animate("still",self.direction)

    def align_to_ledge(self):
        win=self.app.window
        h=self.app.avatar_size[1]
        edge,seat=self.support[3:5]
        direction=recline_direction(self.support)
        top=self.support[5] if direction else round(edge-ledge_offset(h))
        pos=(round(seat),top)
        if self.phase=="sit":
            if direction:
                if self.pose[0]!="recline":self.app.set_ledge_canvas(True,pos)
                row=(edge-top)/h
                if row!=self.recline_row:self.app.js("perchRow",row)
                self.recline_row=row
                self.animate("recline",direction)
            elif self.pose[0]=="recline":
                self.app.set_ledge_canvas(True,pos)
                self.recline_row=None
                self.animate("sit",self.direction)
        actual=tuple(win.get_position())
        if self.position.reached(pos,actual):
            if abs(pos[1]-actual[1])>1 or abs(pos[0]-actual[0])>self.app.avatar_size[0]*.15:
                # The WM cannot put the pelvis on this edge. Wait until its
                # geometry changes before considering this particular seat again.
                self.unreachable_seats.add(tuple(self.support[1:5]))
                self.leave_ledge()
            return
        self.position.move(win,self.last,pos,actual,pos)

    def leave_ledge(self):
        self.manual_peek=False
        self.reconcile_on_seat=False
        self.protest_source=None
        win=self.app.window
        x,y=win.get_position()
        w,h=self.app.avatar_size
        # The overlay may straddle a seam. The window's supporting monitor
        # owns the landing, even if the overlay's centre is on its neighbour.
        hip=perch_hip(self.support,w,h) if self.support else x+w/2
        edge=self.support[3] if self.support else y+h/2
        area=containing(self.app.layout,hip,edge)
        # Track the same centre as the wide perch canvas shrinks during takeoff.
        self.dismount_shift=round((perch_width(self.support,w,h)-w)/2)
        x+=self.dismount_shift
        floor_x=clamp(x,area[0],area[0]+area[2]-w)
        floor_y=area[1]+area[3]-h
        self.support=self.warp_target=None
        self.step_aside=self.ledge_shift=0
        self.phase="drop"
        self.route=deque(self.home_route(area,floor_x,w,h))
        self.start_jump(Jump(round(floor_x),round(floor_y),self.direction,"dismount"),x,y,h)

    def fit_workstation(self, quads, kinds, center=False):
        if not kinds:
            self.work_insets=(0,0)
            return
        if not quads or self.phase not in ("rest","work_rest","sit") or self.flight or self.manual_peek:
            return
        keys = ["center"] if center and len(kinds)==1 else ["research" if k=="research" else "image" for k in kinds]
        points = [p for key in ("center", *keys) for p in (quads.get(key) or ())]
        if not points or not self.app.layout:
            return
        x,y = self.app.window.get_position()
        w,h = self.app.avatar_size
        left,_,width,_ = containing(self.app.layout,x+w/2,y+h/2)
        pad = max(5,round(.022*h))
        # Keep the largest required margin during this scene. A head turn or
        # a change of yaw must not make Runa pace back and forth at the edge.
        lo = max(self.work_insets[0], math.ceil(pad-min(p[0] for p in points)))
        hi = max(self.work_insets[1], math.ceil(max(p[0] for p in points)+pad-w))
        self.work_insets=(lo,hi)
        dest = round(clamp(x,left+lo,left+width-w-hi)) if lo+hi+w<=width else left+(width-w)//2
        if abs(dest-x)<=2 or self.work_shift is not None:
            return
        if self.support:
            if self.phase!="sit" or recline_direction(self.support):
                return
            old = self.ledge_shift
            self.ledge_shift += dest-x
            seat = next((s for s in self.ledges(x,y,w,h) if s[1:3]==self.support[1:3]),None)
            if seat and abs(seat[4]-x)>2 and abs(seat[4]-dest)<abs(x-dest):
                self.support, self.phase = seat, "ledge_slide"
            else:
                self.ledge_shift = old
        else:
            self.work_shift = dest

    def home(self,area,w,h):
        x,y,aw,ah=area
        corner=self.app.prefs.get("rest_corner","right")
        left, right = self.work_insets
        room = max(0, aw-w)
        rest_x = x+min(left,room) if corner in ("left","top-left") else x+room-min(right,room)
        rest_y=y if corner in ("top-left","top-right") else y+ah-h
        return rest_x,rest_y

    def home_route(self,area,x,w,h):
        floor=area[1]+area[3]-h
        corner,rest_y=self.home(area,w,h)
        return [(clamp(x,area[0],area[0]+area[2]-w),floor),(corner,floor),(corner,rest_y)]

    def return_home(self,area,x,w,h):
        self.support=self.destination=None
        self.after_peek.clear()
        self.route=deque(self.home_route(area,x,w,h))
        self.phase="return"

    def reconcile(self,now):
        self.protest_source=None
        self.reconcile_on_seat=False
        self.social_until=now+1.12
        self.animate("sit" if self.support else "still",self.direction)
        self.app.js("reconcile")

    def request_peek(self,px,py,x,y,w,h):
        layout=self.app.layout
        area=containing(layout,perch_hip(self.support,w,h),self.support[3]) if self.support else containing(layout,x+w/2,y+h/2)
        others=[display for display in layout if display!=area]
        if not others:return False
        aimed=containing(layout,px,py)
        if aimed==area:
            aimed=containing(others,area[0]+area[2]/2,area[1]+area[3]/2)
        self.destination=monitor_path(layout,area,aimed)[1]
        self.manual_peek=True
        self.cursor_engaged=False
        if self.support:
            self.phase="rise_to_follow"
            self.animate("rise",self.direction)
        else:
            self.approach_cursor(area,x,w,h)
        return True

    def notice_cursor(self,now,px,py,x,y,w,h):
        if self.manual_peek:return
        if self.work_kind not in (None,"think","code") or self.phase.startswith("work_"):return
        if self.phase=="peek_goodbye":return
        if self.phase=="landing" and self.reconcile_on_seat and containing(self.app.layout,px,py)!=self.protest_source:
            self.reconcile_on_seat=False
        if self.peek_source and self.phase=="peek" and not self.flight:
            target=containing(self.app.layout,px,py)
            if target==self.peek_source:
                self.cursor_area=target
                self.phase="peek_goodbye"
                self.wait_until=now+1.25
                self.app.js("waveGoodbye")
                return
            if self.pose[0]=="peek_hold":return
        if not self.app.layout or self.phase in ("warp_ledge","landing","rising","ledge_step","ledge_slide","seam_arrival") or self.warp_target or self.pose and self.pose[0] in ("warp_in","catch_edge","peek_hold","vault","jump","dismount"):return
        target=containing(self.app.layout,px,py)
        previous=self.cursor_area
        self.cursor_area=target
        if previous==target:return
        current=containing(self.app.layout,x+w/2,y+h/2)
        if self.support:
            current=containing(self.app.layout,perch_hip(self.support,w,h),self.support[3])
        if self.phase in ("seated_annoyed","rise_to_follow"):
            self.destination=target if target!=current else None
            self.reconcile_on_seat=self.phase=="rise_to_follow" and target==self.protest_source
            if self.phase=="seated_annoyed" and self.destination is None:
                self.phase="sit"
                self.animate("sit",self.direction)
                if target==self.protest_source:self.reconcile(now)
            return
        if self.phase=="notice" and target==current:
            if self.interrupted in ("annoyed","approach_seam","peek","follow"):
                self.return_home(current,x,w,h)
                if target==self.protest_source:self.reconcile(now)
            else:
                self.phase=self.interrupted
            self.destination=None
            self.wait_until=now+1
            return
        if recline_direction(self.support) and target!=current:
            self.cursor_area=None
            self.leave_ledge()
            return
        if target==current:
            if self.destination and self.phase in ("annoyed","approach_seam","peek","follow"):
                self.return_home(current,x,w,h)
                if target==self.protest_source:self.reconcile(now)
            return
        if self.phase!="notice":self.interrupted=self.phase
        self.phase="notice"
        self.destination=target
        self.wait_until=now+1.6
        if self.interrupted!="sit":self.animate("still",self.direction)

    def approach_cursor(self,area,x,w,h,from_seat=False):
        path=monitor_path(self.app.layout,area,self.destination)
        if len(path)<2:
            self.phase="rest";self.destination=None
            return
        before,after,self.peek_pose,self.peek_direction=crossing(*path[:2],w,h,look=True)
        self.peek_source=area
        self.grip_edge=None
        if self.peek_pose=="peek_hold":
            left,top,width,height=path[1]
            sx,sy,sw,sh=area
            side_by_side=min(sy+sh,top+height)>max(sy,top) and (sx+sw<=left or left+width<=sx)
            seam=(left if self.peek_direction>0 else left+width) if side_by_side else None
            self.grip_edge=(seam,top+height)
        if from_seat:
            near,floor=before[0]
            corner=round(clamp(near,area[0],area[0]+area[2]-w))
            self.warp_target=(corner,floor)
            self.direction=self.peek_direction
            self.route=deque(before[1:] or [Jump(near,floor,self.direction)])
            self.phase="warp_to_seam"
            self.animate("warp_out",self.direction)
        else:
            self.route=deque([(clamp(x,area[0],area[0]+area[2]-w),area[1]+area[3]-h),*before])
            self.phase="approach_seam"
        self.after_peek=deque(after)
        for a,b in zip(path[1:],path[2:]):
            before,after,_,_=crossing(a,b,w,h)
            self.after_peek.extend(before+after)

    def avoid(self,now,px,py,x,y,w,h):
        self.pointer=(px,py)
        if self.manual_peek or now<self.social_until:return
        if self.work_kind=="computer" or self.phase.startswith("work_") and self.phase!="work_rest":return
        if now<self.avoid_until or not self.app.layout:return
        lower=1.42 if self.phase=="landing" and self.app.ledge_canvas else .98
        bounds=getattr(self.app,"avatar_bounds",None)
        left,right=w*.21,w*.79
        if bounds and self.pose and bounds.get("pose")==self.pose[0]:
            wx,wy=self.app.window.get_position()
            regions=bounds.get("regions") or [(bounds["left"],bounds["top"],bounds["right"],bounds["bottom"])]
            row=[(l,r) for l,t,r,b in regions if wy+t<py<wy+b]
            inside=any(wx+l<px<wx+r for l,r in row)
            if inside:
                left=min(l for l,r in row)
                right=max(r for l,r in row)
        else:
            inside=x+w*.21<px<x+w*.79 and y+h*.04<py<y+h*lower
        if not inside:return
        if self.phase in ("peek","peek_goodbye","warp_ledge","rising","ledge_step","ledge_slide","seated_annoyed","rise_to_follow","seam_arrival") or self.warp_target or self.pose and self.pose[0] in ("warp_in","catch_edge","peek_hold","vault","jump","dismount"):return
        if self.support and self.phase in ("sit","landing"):
            if recline_direction(self.support):return
            # Try both directions on the same exposed sill. A clamped target
            # that still overlaps the pointer would immediately retrigger.
            shift=self.ledge_shift
            for dest in seated_yield_targets(x,px,left,right):
                self.ledge_shift=shift+round(dest-x)
                site=next((c for c in self.ledges(*self.app.window.get_position(),w,h) if c[1:3]==self.support[1:3]),None)
                if site and (px<=site[4]+left-4 or px>=site[4]+right+4):
                    self.support=site
                    if self.phase=="landing" and self.pose[0]=="arrive":
                        self.animate("settle",self.direction)
                    self.phase="ledge_slide"
                    self.avoid_until=now+.25
                    return
            self.ledge_shift=shift
            self.leave_ledge()
            return
        area=containing(self.app.layout,x+w/2,y+h/2)
        left,top,aw,ah=area
        # Move only as far as necessary for the pointer to clear the body.
        candidates=[clamp(px-w*.85,left,left+aw-w),clamp(px-w*.15,left,left+aw-w)]
        clear=[pos for pos in candidates if abs(px-pos-w/2)>=w*.32]
        away=min(clear,key=lambda pos:abs(pos-x)) if clear else max(candidates,key=lambda pos:abs(px-pos-w/2))
        if self.phase not in ("avoid","wait_clear"):
            self.avoid_origin=(x,y,w,h)
            self.resume_route=None
            if self.phase in ("follow","return","approach_seam"):
                self.resume_route=(self.phase,self.route,self.after_peek,self.destination)

            self.avoid_seat=self.support[1:3] if self.phase=="sit" and self.support else None
        self.clear_since=None
        self.route=deque([(away,clamp(y,top,top+ah-h))])
        self.destination=None
        self.after_peek=deque()
        self.phase="avoid"
        self.support=None
        self.avoid_until=now+.65

    def ledges(self, x, y, w, h):
        if self.window_stack is None:return []
        display = self.app.window.get_display()
        anchor=(round(perch_hip(self.support,w,h)),round(self.support[3])) if self.support else (x+w//2,y+h//2)
        home_monitor = display.get_monitor_at_point(*anchor)
        visible=self.window_stack.visible
        area=home_monitor.get_workarea()
        # Focus does not own the perch. Keep the current seat for as long
        # as its part of the window's top edge is still exposed.
        choices=[]
        for i in reversed(range(len(visible))):
            xid,(rx,ry,rw,rh)=visible[i]
            compact=ry-ledge_offset(h)<area.y
            if compact and (not self.support or xid!=self.support[1] or self.phase!="sit" or ry-area.y<h*.38):continue
            if ry+h*getattr(self.app,"ledge_extra",.44)>area.y+area.height or rh<70:continue
            left=max(rx,area.x)
            right=min(rx+rw,area.x+area.width)
            if right-left<w*.72:continue
            inset=min((right-left)*.25,w*.85)
            lo=max(left+w*.22,area.x+w/2)
            hi=min(right-w*.22,area.x+area.width-w/2)
            if lo>hi:continue
            sites=[(-1,left+inset),(1,right-inset)]
            blockers=[]
            for above,rect in visible[i+1:]:
                ox,oy,ow,oh=rect
                if oy>=ry+4 or oy+oh<=ry:continue
                blockers.append(rect)
                # Either end of an occluder can expose a usable middle span.
                sites.extend([((above,-1),ox-w*.21-1),
                              ((above,1),ox+ow+w*.21+1)])
            if self.support and self.support[1]==xid:
                old_side=self.support[2]
                if all(side!=old_side for side,_ in sites):
                    hip=perch_hip(self.support,w,h)
                    sites.append((old_side,hip-self.ledge_shift))
            for side,center in sites:
                if compact and side!=self.support[2]:continue
                if self.support and self.support[1:3]==(xid,side):
                    center+=self.ledge_shift
                center=clamp(center,lo,hi)
                if compact:
                    # Preserve the hip position. Point the feet into the longer
                    # exposed stretch, with space for the head behind the hip.
                    preferred=1 if right-center>=center-left else -1
                    wide=max(w,math.ceil(h*1.14))
                    for direction in (preferred,-preferred):
                        x0=center-wide*(.40 if direction>0 else .60)
                        if x0<left or x0+wide>right:continue
                        if any(overlap(x0,ry-.38*h,wide,.38*h+3,r) for _,r in visible[i+1:]):continue
                        choices.append((abs(x0-x),xid,side,ry,x0,area.y,area,direction))
                        break
                    continue
                if any(overlap(center-w*.21,ry,w*.42,4,r) for r in blockers):
                    continue
                seat_x=center-w/2
                bounds=getattr(self.app,"avatar_bounds",None)
                face=bounds.get("face") if bounds and bounds.get("pose")=="sit" else None
                if face:
                    fx,fy,fr,fb=face
                    fw,fh=fr-fx,fb-fy
                    fx,fy=seat_x+fx,ry-ledge_offset(h)+fy
                else:
                    fx,fy,fw,fh=center-w*.13,ry-h*.52,w*.26,h*.16
                if any(overlap(fx,fy,fw,fh,rect)>.55*fw*fh for _,rect in visible[i+1:]):
                    continue
                choices.append((abs(seat_x-x),xid,side,ry,seat_x,round(ry-h*.55),area))
        return choices

    def start_jump(self,target,x,y,h):
        # The same gravity gives a high jump more ascent time and a drop
        # more descent time. The trajectory always clears the higher floor.
        headroom=min(y,target.y)-min(r[1] for r in self.app.layout)
        clearance=max(0,min(h*(.025 if target.motion=="catch_edge" else .14),headroom))
        apex=min(y,target.y)-clearance
        gravity=6.4*h
        ascent=math.sqrt(2*(y-apex)/gravity)
        descent=math.sqrt(2*(target.y-apex)/gravity)
        duration=max(.32,ascent+descent,abs(target.x-x)/(h*1.35))
        self.flight=(target,x,y,apex,ascent,descent,duration,0)
        self.direction=target.direction
        self.animate(target.motion,target.direction)
        if self.grip_edge and target.motion in ("catch_edge","vault"):
            self.send_grip_frame(0,0,0,.5,x,y)
        else:
            self.app.js("jumpFrame",0,0,0)

    def send_grip_frame(self,prepare,t,impact,peak,x,y):
        edge,bottom=self.grip_edge
        w,h=self.app.avatar_size
        self.app.js("jumpFrame",prepare,t,impact,(bottom-y)/h,peak,(edge-x)/w if edge is not None else None)

    def advance_jump(self,dt):
        target,x,y,apex,up,down,duration,elapsed=self.flight
        elapsed+=dt
        launch=.18
        land=.18
        t=clamp((elapsed-launch)/duration,0,1)
        apex_time=clamp(up/max(.001,up+down),.05,.95)
        across=t/(t+(1-t)*apex_time/(1-apex_time))
        across=across*across*(3-2*across)
        if target.motion=="catch_edge":
            # Raise the hands alongside the seam before reaching onto the ledge.
            # The pose has time to finish the grip during the contact phase.
            reach=clamp((elapsed-launch-duration*.63)/(duration*.37+land*.6),0,1)
            across=reach*reach*(3-2*reach)
        if target.motion=="vault":
            # Stay on the visible side of the riser until the feet clear it.
            lift=min(1,t/apex_time)
            across*=lift*lift*(3-2*lift)
        nx=round(x+(target.x-x)*across)
        ny=round(apex+(math.sqrt(y-apex)*(1-t)-math.sqrt(target.y-apex)*t)**2)
        if target.motion=="dismount" and self.app.ledge_canvas and t>0:
            # Keep the dangling feet visible during push-off. Shrink the
            # canvas near the apex, before the compositor reaches the floor.
            self.dismount_shift=0
            self.app.land_on_floor(nx,ny)
        else:
            self.app.window.move(nx-self.dismount_shift if target.motion=="dismount" else nx,ny)
        prepare=clamp(elapsed/launch,0,1)
        impact=clamp((elapsed-launch-duration)/land,0,1)
        h=self.app.avatar_size[1]
        grip_y=target.y if target.motion=="catch_edge" else y
        if self.grip_edge and target.motion in ("catch_edge","vault"):
            self.send_grip_frame(prepare,t,impact,apex_time,nx,ny)
        else:
            self.app.js("jumpFrame",prepare,t,impact,.33+(grip_y-ny)/h,apex_time)
        if impact>=1:
            self.flight=None
            if target.motion=="dismount":
                self.phase="return"
                self.cursor_area=None
            if target.motion=="catch_edge":
                self.animate("peek_hold",target.direction)
            else:
                self.animate("still",target.direction)
        else:
            self.flight=(target,x,y,apex,up,down,duration,elapsed)

    def step(self,now):
        dt=clamp(now-self.last,0,.1)
        self.last=now
        if now<self.laugh_until and not self.support and not self.flight and self.pose[0]=="still":return
        if self.flight:
            self.advance_jump(dt)
            return
        win=self.app.window
        x,y=win.get_position()
        w,h=self.app.avatar_size
        area=containing(self.app.layout,x+w/2,y+h/2)
        floor=area[1]+area[3]-h
        if self.warp_target or self.pose and self.pose[0]=="warp_in":return
        if now<self.social_until and not self.support and self.pose[0]=="still" and not self.work_kind:return
        if self.cursor_engaged and not self.support and self.can_play_with_cursor() and not self.work_kind:
            self.animate("still",self.direction)
            return
        if self.phase=="work_arrival":
            self.phase="work_emerging"
            self.animate("warp_in",self.direction)
            return
        if self.phase=="seam_arrival":
            self.phase="approach_seam"
            self.animate("warp_in",self.direction)
            return
        if self.work_shift is not None:
            delta=self.work_shift-x
            target=(self.work_shift,y)
            if self.phase not in ("rest","work_rest","work_adjust") or not self.work_kind:
                self.work_shift=None
            elif self.position.reached(target,(x,y)):
                self.work_shift=None
                self.phase="rest"
                self.animate("still",self.direction)
            else:
                self.phase="work_adjust"
                self.direction=1 if delta>0 else -1
                self.animate("walk",self.direction)
                step=min(abs(delta),self.travel_pixels(h*.52,dt))
                if step and self.position.move(win,now,target,(x,y),(x+self.direction*step,y)):
                    self.app.js("walkDistance",step/h,(abs(delta)-step)/h)
                return
        if self.position_for_work(area,x,y,w,h):return
        if self.phase=="wait_clear":
            ox,oy,ow,oh=self.avoid_origin
            px,py=self.pointer
            if ox+.12*ow<px<ox+.88*ow and oy<py<oy+oh:
                self.clear_since=None
                return
            if self.clear_since is None:self.clear_since=now
            if now-self.clear_since<1.5:return
            if self.avoid_seat:
                seat=next((c for c in self.ledges(x,y,w,h) if c[1:3]==self.avoid_seat),None)
                if seat:
                    self.support=seat
                    self.phase="warp_ledge"
            if self.resume_route:
                self.phase,self.route,self.after_peek,self.destination=self.resume_route
                self.resume_route=None
            if self.phase=="wait_clear":
                home=self.home(area,w,h)
                if abs(home[1]-y)<=1:
                    self.route=deque([home])
                    self.phase="return"
                else:
                    self.return_home(area,x,w,h)
        if self.phase=="notice":
            if now<self.wait_until:return
            self.protest_source=containing(self.app.layout,perch_hip(self.support,w,h),self.support[3]) if self.support else area
            self.direction=1 if self.destination[0]+self.destination[2]/2>=area[0]+area[2]/2 else -1
            if self.support:
                self.phase="seated_annoyed"
                self.animate("sit_annoyed",self.direction)
                return
            self.route.clear()
            self.phase="annoyed"
            self.wait_until=now+1.52
            self.animate("annoyed",self.direction)
            return
        if self.phase=="annoyed":
            if now<self.wait_until:return
            self.approach_cursor(area,x,w,h)
        if self.phase=="peek_goodbye":
            if now<self.wait_until:return
            source=self.peek_source
            self.peek_source=None
            self.cursor_area=None
            start=round(clamp(x,source[0],source[0]+source[2]-w))
            self.return_home(source,start,w,h)
            floor=source[1]+source[3]-h
            if self.pose[0]=="peek_hold" or y!=floor:
                self.start_jump(Jump(start,floor,-self.peek_direction),x,y,h)
            return
        if self.phase=="peek":
            if now<self.wait_until:return
            if self.manual_peek:
                self.manual_peek=False
                if self.pointer and containing(self.app.layout,*self.pointer)==self.peek_source:
                    self.phase="peek_goodbye"
                    self.wait_until=now+1.25
                    self.app.js("waveGoodbye")
                    return
            self.route,self.after_peek=self.after_peek,deque()
            self.peek_source=None
            self.phase="follow"
        window_dx=self.support_translation()
        if self.support and now>=self.next_scan:
            self.next_scan=now+.30
            choices=self.ledges(x,y,w,h)
            target=next((c for c in choices if c[1:3]==self.support[1:3]),None)
            if target:
                seat_dx=target[4]-self.support[4]
                if 0<abs(window_dx)<h*.6 and seat_dx*window_dx>0 and not recline_direction(target):
                    self.app.js("seatShift",math.copysign(min(abs(window_dx),abs(seat_dx)),window_dx)/h)
                self.support=target
                self.covered_since=None
            elif self.window_stack and any(xid==self.support[1] for xid,_ in self.window_stack.visible) and (
                    self.covered_since is None or now-self.covered_since<.32):
                if self.covered_since is None:self.covered_since=now
            elif any(c[1]==self.support[1] for c in choices):
                self.covered_since=None
                self.ledge_shift=self.step_aside=0
                self.support=min(choices,key=lambda c:(c[1]!=self.support[1],c[0]))
                self.phase="warp_ledge"
            else:
                self.leave_ledge()
                return
        if self.phase=="rest":
            if self.cursor_area is None or now<self.next_scan:return
            self.next_scan=now+.30
            choices=self.ledges(x,y,w,h)
            self.unreachable_seats.intersection_update(tuple(c[1:5]) for c in choices)
            choices=[c for c in choices if tuple(c[1:5]) not in self.unreachable_seats]
            if self.pointer:
                px,py=self.pointer
                choices=[c for c in choices if not (c[4]+.16*w<px<c[4]+.84*w and c[3]-h<py<c[3]+.44*h)]
            if choices:
                self.step_aside=self.ledge_shift=0
                self.support=preferred_seat(choices)
                self.phase="warp_ledge"
            elif not self.position.reached(self.home(area,w,h),(x,y)):
                self.return_home(area,x,w,h)
            else:return
        if self.support:
            if self.phase=="warp_ledge":
                self.animate("warp_out",self.direction)
            elif self.phase in ("ledge_step","ledge_slide"):
                edge,seat=self.support[3:5]
                delta=round(seat)-x
                target=(round(seat),round(edge-ledge_offset(h)))
                if not self.position.reached(target,(x,y)):
                    self.direction=1 if delta>0 else -1
                    sliding=self.phase=="ledge_slide"
                    if not sliding:self.animate("walk",self.direction)
                    step=min(abs(delta),self.travel_pixels(h*.64,dt))
                    if not step and delta:return
                    moved=self.position.move(win,now,target,(x,y),(x+self.direction*step,target[1]))
                    if moved and step and not sliding:self.app.js("walkDistance",step/h,(abs(delta)-step)/h)
                elif self.phase=="ledge_slide":
                    self.phase="sit" if self.pose[0]=="sit" else "landing"
                else:
                    self.phase="landing"
                    self.animate("settle",self.direction)
            elif self.phase in ("landing","sit","rising","seated_annoyed","rise_to_follow","work_rise"):
                self.align_to_ledge()
            return
        else:
            while self.route and not isinstance(self.route[0],Jump) and self.position.reached(tuple(map(round,self.route[0])),(x,y)):
                self.route.popleft()
            if not self.route:
                if self.phase=="avoid":
                    self.phase="wait_clear"
                    self.animate("sit" if self.avoid_seat else "still",self.direction)
                    return
                if self.phase=="approach_seam":
                    self.protest_source=None
                    self.phase="peek"
                    self.animate(self.peek_pose,self.peek_direction)
                    self.wait_until=now+3.0
                    return
                self.destination=None
                self.phase="rest"
                self.next_scan=0
                self.animate("still",self.direction)
                return
            if isinstance(self.route[0],Jump):
                self.start_jump(self.route.popleft(),x,y,h)
                return
            tx,ty=self.route[0]
            if abs(ty-y)>abs(tx-x):
                if self.phase in ("approach_seam","follow"):
                    self.route.popleft()
                    self.start_jump(Jump(round(tx),round(ty),self.direction),x,y,h)
                    return
                self.warp_target=tuple(map(round,(tx,ty)))
                self.animate("warp_out",self.direction)
                return
            mode="walk"
        dx,dy=tx-x,ty-y
        distance=math.hypot(dx,dy)
        speed=h*(1.15 if self.phase=="avoid" else .70)
        if mode=="walk" and dx:
            heading=1 if dx>0 else -1
            if self.pose!=("walk",heading):
                self.walk_speed=0.0
            self.direction=heading
            accel=h*2.7
            cruise=h*(.84 if self.phase=="avoid" else .55)
            self.walk_speed=min(cruise,self.walk_speed+accel*dt,math.sqrt(2*accel*distance))
            speed=self.walk_speed
        self.animate(mode,self.direction)
        stride=self.travel_pixels(speed,dt)
        if not stride:return
        fraction=min(1,stride/distance) if distance else 1
        nx,ny=round(x+fraction*dx),round(y+fraction*dy)
        moved=self.position.move(win,now,(round(tx),round(ty)),(x,y),(nx,ny))
        if moved and mode=="walk" and nx!=x:self.app.js("walkDistance",abs(nx-x)/h,abs(tx-nx)/h if len(self.route)==1 else 1.0)
