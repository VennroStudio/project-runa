"""EWMH snapshots and desktop hit testing in GTK logical pixels."""
import sys
from bisect import bisect_right
from collections import defaultdict
from math import ceil, floor
from pathlib import Path

from gi.repository import GLib

from rectangles import area as rect_area, horizontal_coverage, intersection

# Ubuntu python3-xlib 0.33-2 and its six dependency, including source and licenses.
sys.path.insert(0,str(Path(__file__).with_name("vendor")/"python-xlib.zip"))
from Xlib import X, Xatom, display, error
sys.path.pop(0)


class EwmhDesktop:
    """A private protocol connection. Cached records contain only IDs and numbers."""

    def __init__(self,screen):
        self.display=display.Display(screen.get_display().get_name())
        self.root=self.display.screen().root
        self.scale=screen.get_root_window().get_scale_factor
        names=("CLIENT_LIST_STACKING","CLIENT_LIST","CURRENT_DESKTOP","NUMBER_OF_DESKTOPS",
               "DESKTOP_LAYOUT","WM_PID","WM_DESKTOP","WM_WINDOW_TYPE","WM_WINDOW_TYPE_NORMAL",
               "WM_WINDOW_TYPE_DIALOG","WM_STATE","WM_STATE_HIDDEN","FRAME_EXTENTS")
        self.atoms={name:self.display.intern_atom("_NET_"+name) for name in names}
        self.root_properties={self.atoms[k] for k in names[:5]}
        self.client_properties={self.atoms[k] for k in ("WM_PID","WM_DESKTOP","WM_WINDOW_TYPE","WM_STATE","FRAME_EXTENTS")}
        self.root.change_attributes(event_mask=X.PropertyChangeMask)
        self.watched=set()
        self.owners={}
        self.cache={}
        self.desktop=None

    def fileno(self):
        return self.display.fileno()

    def values(self,win,name,kind):
        prop=win.get_full_property(self.atoms[name],kind,sizehint=128)
        return prop.value if prop is not None and prop.format==32 else ()

    def subscribe(self,win):
        if win.id in self.watched or win.id==self.root.id:return
        # The server may close a client between any two requests. Xlib returns
        # BadWindow on this connection without involving GTK's event handlers.
        win.change_attributes(event_mask=X.PropertyChangeMask|X.StructureNotifyMask,
                              onerror=error.CatchError(error.BadWindow))
        self.watched.add(win.id)

    def read_window(self,xid,own_pid,scale):
        win=self.display.create_resource_object("window",xid)
        parent=None
        try:
            if own_pid in self.values(win,"WM_PID",Xatom.CARDINAL):return None,None
            self.subscribe(win)
            types=self.values(win,"WM_WINDOW_TYPE",Xatom.ATOM)
            if types and types[0] not in (self.atoms["WM_WINDOW_TYPE_NORMAL"],self.atoms["WM_WINDOW_TYPE_DIALOG"]):
                return None,None
            desktops=self.values(win,"WM_DESKTOP",Xatom.CARDINAL)
            if desktops and desktops[0] not in (self.desktop,0xffffffff):return None,None
            if (self.atoms["WM_STATE_HIDDEN"] in self.values(win,"WM_STATE",Xatom.ATOM)
                    or win.get_attributes().map_state!=X.IsViewable):return None,None
            frame=win.query_tree().parent
            if frame.id!=self.root.id:
                self.subscribe(frame)
                parent=frame.id
            if parent:
                # The hierarchy includes a WM's decoration even when that WM
                # does not advertise _NET_FRAME_EXTENTS (e.g. small X11 WMs).
                geo=frame.get_geometry()
                at=self.root.translate_coords(frame,0,0)
                l,t,r,b=-geo.border_width,-geo.border_width,geo.width+geo.border_width,geo.height+geo.border_width
            else:
                geo=win.get_geometry()
                at=self.root.translate_coords(win,0,0)
                ext=self.values(win,"FRAME_EXTENTS",Xatom.CARDINAL)
                el,er,et,eb=ext if len(ext)==4 else (0,0,0,0)
                l,t,r,b=-el,-et,geo.width+er,geo.height+eb
            left,top=round((at.x+l)/scale),round((at.y+t)/scale)
            rect=(left,top,round((at.x+r)/scale)-left,round((at.y+b)/scale)-top)
            return parent,rect
        except (error.BadWindow,error.BadDrawable):
            return None,None

    def drain(self):
        dirty=False
        while self.display.pending_events():
            event=self.display.next_event()
            xid=getattr(getattr(event,"window",None),"id",None)
            if xid==self.root.id:
                if event.type==X.PropertyNotify and event.atom in self.root_properties:dirty=True
                continue
            if event.type==X.PropertyNotify and event.atom not in self.client_properties:continue
            if event.type not in (X.PropertyNotify,X.DestroyNotify,X.ConfigureNotify,X.ReparentNotify,X.MapNotify,X.UnmapNotify):continue
            for owner in self.owners.get(xid, ()):
                self.cache.pop(owner, None)
                dirty=True
        return dirty

    def snapshot(self,own_pid):
        current=self.values(self.root,"CURRENT_DESKTOP",Xatom.CARDINAL)
        number=current[0] if current else 0
        scale=self.scale()
        if self.desktop!=number or getattr(self,"previous_scale",None)!=scale:self.cache.clear()
        self.desktop=number
        self.previous_scale=scale
        layout=self.values(self.root,"DESKTOP_LAYOUT",Xatom.CARDINAL)
        count=self.values(self.root,"NUMBER_OF_DESKTOPS",Xatom.CARDINAL)
        column=number
        if len(layout)>=3:
            orient,cols,rows=layout[:3]
            total=count[0] if count else number+1
            cols=cols or (total+max(1,rows)-1)//max(1,rows)
            rows=rows or (total+max(1,cols)-1)//max(1,cols)
            column=number//max(1,rows) if orient else number%max(1,cols)
            if len(layout)>3 and layout[3] in (1,2):column=cols-1-column
        ids=self.values(self.root,"CLIENT_LIST_STACKING",Xatom.WINDOW)
        stacking=bool(len(ids))
        if not stacking:
            ids=self.values(self.root,"CLIENT_LIST",Xatom.WINDOW)
        owners=defaultdict(set)
        visible=[]
        for xid in ids:
            if xid not in self.cache:self.cache[xid]=self.read_window(xid,own_pid,scale)
            parent,rect=self.cache[xid]
            if xid in self.watched:owners[xid].add(xid)
            if parent:owners[parent].add(xid)
            if rect:visible.append((xid,rect))
        if visible and not stacking:
            # _NET_CLIENT_LIST is ordered by creation. Use the root's
            # bottom-to-top stack when the WM omits the stacking property.
            z_order={window.id:index for index,window in enumerate(self.root.query_tree().children)}
            visible.sort(key=lambda item:z_order.get(self.cache[item[0]][0] or item[0],-1))
        self.owners=owners
        self.watched.intersection_update(owners)
        for xid in self.cache.keys()-set(ids):del self.cache[xid]
        return number,column,tuple(visible)

    def close(self):
        try:
            self.display.close()
        except error.ConnectionClosedError:
            pass


def brush_shelf(visible,xid,overlay,size,area):
    """Exposed stretches of the seated window, in WebKit viewport pixels."""
    wx,wy=overlay
    width,height=size
    ax,ay,aw,ah=area
    for i,(owner,(x,y,w,_)) in enumerate(visible):
        if owner!=xid:continue
        left=max(x,wx,ax)
        right=min(x+w,wx+width,ax+aw)
        if left>=right or not ay<=y<ay+ah:return None
        spans=[(left,right)]
        for _,(bx,by,bw,bh) in visible[i+1:]:
            if by>y+3 or by+bh<=y-height*.37:continue
            spans=[part for l,r in spans for part in ((l,min(r,bx)),(max(l,bx+bw),r)) if part[0]<part[1]]
        if spans:
            return {"id":xid,"origin":x-wx,"row":y-wy,"spans":[[l-wx,r-wx] for l,r in spans]}
    return None


class WindowStack:
    """Publish immutable ordered frames after each burst of desktop events."""

    def __init__(self,backend,own_pid,on_workspace):
        self.backend=backend
        self.own_pid=own_pid
        self.on_workspace=on_workspace
        self.desktop=None
        self.visible=()
        self.pending=None
        self.closed=False
        self.io_failure=GLib.IO_HUP|GLib.IO_ERR|GLib.IO_NVAL
        self.watch=GLib.io_add_watch(backend.fileno(),GLib.PRIORITY_DEFAULT,
            GLib.IO_IN|self.io_failure,self.readable)
        self.safety_timer=GLib.timeout_add_seconds(3,self.check)
        self.refresh()

    def readable(self,_,condition):
        try:
            if not (condition & self.io_failure):
                if self.backend.drain():
                    self.invalidate()
                return True
        except error.ConnectionClosedError:
            pass
        # Returning False removes this watch. Close the other sources here.
        self.watch=None
        self.close()
        return False

    def invalidate(self,*_):
        if not self.closed and self.pending is None:self.pending=GLib.timeout_add(25,self.apply_pending)

    def apply_pending(self):
        self.pending=None
        return self.refresh()

    def refresh(self):
        if self.closed:
            return False
        try:
            number,column,self.visible=self.backend.snapshot(self.own_pid)
            # Replies can pull later events off the socket into Python-Xlib's queue.
            dirty=self.backend.drain()
        except error.ConnectionClosedError:
            self.close()
            return False
        old=self.desktop
        self.desktop=number,column
        if old is not None and number!=old[0]:
            order=column-old[1] or number-old[0]
            self.on_workspace(number,1 if order>0 else -1)
        if dirty:self.invalidate()
        return False

    def check(self):
        self.backend.cache.clear()
        self.invalidate()
        return True

    def close(self):
        if self.closed:return
        self.closed=True
        for source in (self.watch,self.safety_timer,self.pending):
            if source is not None:GLib.source_remove(source)
        self.watch=self.safety_timer=self.pending=None
        self.visible=()
        self.backend.close()


class CursorGesture:
    """Reserve the area around the head for a reach or a short wave."""

    def __init__(self):
        self.contacts = []
        self.reset()

    def reset(self, clear_series=False):
        if clear_series:
            self.contacts.clear()
        self.clap = False
        self.near_since = None
        self.offered_at = None
        self.hand_side = 0
        self.contact_at = None
        self.origin = None
        self.extreme = None
        self.direction = 0
        self.last_move = 0
        self.play_until = 0

    def sample(self, now, px, py, width, height, face):
        left, top, right, bottom = face
        # The pointer may be outside the transparent avatar window. A wider
        # release zone keeps a raised hand steady as the head follows it.
        engaged = now < self.play_until
        pad_x = width*(.65 if engaged else .52)
        pad_y = height*(.10 if engaged else .06)
        if not (left-pad_x <= px <= right+pad_x and top-pad_y <= py <= bottom+pad_y):
            self.reset()
            return False
        if self.near_since is None:
            self.near_since = now
        if now-self.near_since >= .28:
            self.play_until = max(self.play_until, now+.30)

        if self.origin is None or now-self.last_move > .65:
            self.origin = self.extreme = px
            self.last_move = now
            self.direction = 0
        distance = max(8, width*.055)
        if not self.direction:
            if abs(px-self.origin) >= distance:
                self.direction = 1 if px > self.origin else -1
                self.extreme = px
                self.last_move = now
            return now < self.play_until
        travel = self.direction*(px-self.extreme)
        if travel > 0:
            self.extreme = px
            self.last_move = now
        elif travel <= -distance:
            self.origin = None
            self.play_until = now+1.35
        return now < self.play_until

    def touch_palm(self, now, px, py, head_x, palms):
        if self.offered_at is None:
            self.offered_at = now
            self.hand_side = 1 if px >= head_x else -1
        if self.contact_at is not None or now-self.offered_at < .24 or not palms:
            return False
        target = palms[0 if self.hand_side > 0 else 1]
        if target is None:
            return False
        x,y,radius = target
        if (px-x)**2 + (py-y)**2 > radius**2:
            return False
        self.contact_at = now
        self.contacts = [t for t in self.contacts if now-t <= 12]
        self.contacts.append(now)
        self.clap = len(self.contacts) >= 3
        if self.clap:
            self.contacts.clear()
        return True


def place_action(origin, width, sweep, area, allowed_x, obstacles):
    """Choose a hand and a nearby position for the whole motion, in GTK pixels."""
    x,y=origin
    left, _, aw, _ = area
    lo=ceil(max(left,allowed_x[0],x-width*.55))
    hi=floor(min(left+aw-width,allowed_x[1],x+width*.55))
    if lo>hi:
        lo=hi=x
    l,t,r,b=sweep
    preferred=1 if left+aw-(x+width/2)>=x+width/2-left else -1
    vertical_strip=intersection(area,(left,y+t,aw,b-t))
    # Integrate covered height once. Each position then needs just two
    # queries into the accumulated area along the horizontal sweep.
    edges,prefixes = (horizontal_coverage(obstacles,vertical_strip)
                      if vertical_strip else ((left,left+aw),((0,0),(0,0))))
    occlusion=prefixes[-1][0]>0

    def blocked_through(x):
        i=bisect_right(edges,x)-1
        blocked,height=prefixes[i]
        return blocked+(x-edges[i])*height

    best=None
    for side in (preferred,-preferred):
        near,far=(l,r) if side==1 else (width-r,width-l)
        # Clear area is linear between edge alignments. Check both of the
        # integer positions around each alignment, plus the nearest origin.
        candidates={lo,hi,max(lo,min(hi,x))}
        for edge in edges:
            for alignment in (edge-near,edge-far):
                candidates.update((max(lo,min(hi,floor(alignment))),max(lo,min(hi,ceil(alignment)))))
        swept_area=(far-near)*(b-t)
        for target in candidates:
            visible=intersection((target+near,y+t,far-near,b-t),area)
            clear=rect_area(visible)
            if visible and occlusion:
                start,_,length,_=visible
                clear-=blocked_through(start+length)-blocked_through(start)
            score=(max(0,swept_area-clear),abs(target-x),int(side!=preferred),target)
            if best is None or score<best[0]:
                best=score,side,target
    score,side,target=best
    return side,target,score[0]>1
