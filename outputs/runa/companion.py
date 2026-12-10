#!/usr/bin/python3
import ctypes
import json
import os
from pathlib import Path
import sys
import threading
import time

if __name__ == "__main__":
    # Use English for GTK-provided labels in Runa’s file chooser as well.
    os.environ["LANGUAGE"] = "en"

import gi
gi.require_version("Gtk","3.0")
gi.require_version("Gdk","3.0")
gi.require_version("WebKit2","4.1")
from gi.repository import Gdk, Gio, GLib, Gtk, WebKit2
from roaming import Walk, containing, perch_width
from leisure import DANCES, Leisure
from cinema_watch import CinemaWatch
from desktop_geometry import CursorGesture, EwmhDesktop, WindowStack, place_action, brush_shelf
from render_commands import RenderCommands
from model_selection import ModelSelection
from avatar_control import AvatarControl
from thought_marks import ThoughtMarks
from work_displays import WorkDisplays
from playful_exit import PlayfulExit
from work_scenes import WorkScenes
from work_events import follow_work
from tray import Tray, preferences_window
from bridge import ROOT, follow_audio
from voice_session import follow_reply_boundaries
from voice_reminders import VoiceReminders

CONFIG = Path(GLib.get_user_config_dir())/"runa-codex"/"settings.json"
APP_ID = "local.vennro.RunaCodex"

def ignore_pointer(widget):
    # Apply the shape to the toplevel including its WebKit child. Calling the
    # GTK API directly also works on systems without python3-gi-cairo.
    cairo=ctypes.CDLL("libcairo.so.2")
    gtk=ctypes.CDLL("libgtk-3.so.0")
    cairo.cairo_region_create.restype=ctypes.c_void_p
    region=ctypes.c_void_p(cairo.cairo_region_create())
    try:
        gtk.gtk_widget_input_shape_combine_region(ctypes.c_void_p(hash(widget)),region)
    finally:
        cairo.cairo_region_destroy(region)


class Companion(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.ready=False
        self.renderer_failed=False
        self.stop=threading.Event()
        self.status="Loading model…"
        self.gaze=None
        self.last_laugh=0.0
        self.prefs=json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
        self.pid=os.getpid()
        self.avatar_size=(0,0)
        self.avatar_aspect=.74
        self.ledge_canvas=False
        self.paint_shelf=None
        self.ledge_extra=.44
        self.next_layout_check=0
        self.floor_target=None
        self.motion_serial=0
        self.avatar_bounds=None
        self.cursor_gesture=CursorGesture()
        self.cursor_playing=False
        self.work_compact=False
        self.render_commands=RenderCommands()
        self.render_scheduled=False
        self.thought_marks=None
        self.work_displays=None
        self.workstation_projection=None
        self.desk_attention=False
        self.workspace_screen=None
        self.workspace_entry=None
        self.workspace_serial=0
        self.workspace_primary=None
        self.walk=Walk(self)
        self.activities=WorkScenes(self)
        self.playful_exit=PlayfulExit(self)
        self.leisure=Leisure(self)
        self.cinema_watch=None
        self.work_positioned=False
        self.window=None
        self.layout=()
        self.tray=None
        self.preferences=None
        self.models=ModelSelection(self,CONFIG.parent/"models")

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.reminders=VoiceReminders(CONFIG.parent/"voice-reminders.sqlite")
        self.control=AvatarControl(self)
        for name,kind,fn in [("expression","s",self.voice_expression),
                             ("settings",None,lambda _:self.show_preferences()),
                             ("probe",None,lambda _:self.js("probe")),
                             ("quit",None,lambda _:self.quit())]:
            act=Gio.SimpleAction.new(name,GLib.VariantType.new(kind) if kind else None)
            act.connect("activate",lambda _,arg,fn=fn:fn(arg.unpack() if arg else None))
            self.add_action(act)

    def show_preferences(self):
        if self.preferences is None:
            self.preferences=preferences_window(self)
        self.preferences.present()

    def set_preference(self,key,value):
        new_prefs={**self.prefs,key:value}
        CONFIG.parent.mkdir(parents=True,exist_ok=True)
        tmp=CONFIG.with_suffix(".tmp")
        tmp.write_text(json.dumps(new_prefs,ensure_ascii=False),encoding="utf-8")
        tmp.replace(CONFIG)
        self.prefs[key]=value
        if key=="mouth_gain":
            self.js("gain",value)
        elif key=="chat_gestures":
            self.js("chatGestures",value)
        elif key=="avatar_scale" and self.window:
            self.place_at_home(keep_perch=True)
        elif key in ("auto_cinema","auto_music"):
            self.sync_cinema_watch()
        elif key=="rest_corner" and self.window and self.layout and not self.walk.support and not self.leisure.busy:
            x,y=self.window.get_position()
            w,h=self.window.get_size()
            area=containing(self.layout,x+w/2,y+h/2)
            self.walk.return_home(area,x,w,h)

    def sync_cinema_watch(self):
        if self.workspace_screen and (self.prefs.get("auto_cinema",True) or self.prefs.get("auto_music",True)):
            if self.cinema_watch is None:
                self.cinema_watch=CinemaWatch(self.workspace_screen,self.leisure.film_changed,self.leisure.music_changed)
        elif self.cinema_watch is not None:
            self.cinema_watch.close()
            self.cinema_watch=None
            self.leisure.film_changed(None)
            self.leisure.music_changed(False)

    def do_activate(self):
        if self.window:
            return
        w=self.window=Gtk.ApplicationWindow(application=self,title="Runa · Codex")
        w.set_decorated(False);w.set_keep_above(True);w.set_skip_taskbar_hint(True)
        w.set_skip_pager_hint(True);w.set_accept_focus(False);w.set_focus_on_map(False)
        w.set_app_paintable(True)
        visual=w.get_screen().get_rgba_visual()
        if visual:w.set_visual(visual)
        manager=WebKit2.UserContentManager()
        manager.register_script_message_handler("runa")
        manager.connect("script-message-received::runa", self.message)
        if self.models.open_store():
            WebKit2.WebContext.get_default().add_path_to_sandbox(str(self.models.directory),True)
        self.web=WebKit2.WebView.new_with_user_content_manager(manager)
        self.web.connect("web-process-terminated",self.renderer_terminated)
        settings=self.web.get_settings()
        settings.set_enable_webgl(True);settings.set_allow_file_access_from_file_urls(True)
        self.web.set_background_color(Gdk.RGBA(0,0,0,0))
        w.add(self.web)
        # An empty native input region lets the underlying app receive the first
        # press, release and scroll, even while the avatar is moving away.
        w.connect("realize",ignore_pointer)
        w.connect_after("map",ignore_pointer)
        w.connect("delete-event",lambda *_: self.quit())
        self.web.load_uri((ROOT/"index.html").as_uri())
        screen=w.get_screen()
        screen.connect("monitors-changed",lambda *_:self.place_at_home())
        self.place_at_home(startup=True)
        self.thought_marks=ThoughtMarks(w,ROOT/"assets",ignore_pointer)
        self.work_displays=WorkDisplays(w,ignore_pointer,lambda *args:self.js("workCard",*args))
        w.show_all()
        native=w.get_window()
        if hasattr(native,"move_to_desktop"):
            self.workspace_screen=screen
            self.walk.window_stack=WindowStack(EwmhDesktop(screen),self.pid,self.enter_workspace)
            if screen.get_window_manager_name()=="GNOME Shell":
                schema=Gio.SettingsSchemaSource.get_default().lookup("org.gnome.mutter",True)
                if schema and schema.has_key("workspaces-only-on-primary"):
                    self.workspace_primary=Gio.Settings.new_full(schema,None,None)
        else:
            w.stick()
        self.tray=Tray(self)
        self.sync_cinema_watch()
        # A transparent GTK toplevel can receive only every other frame-clock
        # tick on X11 even while its WebView renders at 60 Hz.
        GLib.timeout_add(16,self.walk_frame,w,None)
        GLib.timeout_add(45,self.tick)
        threading.Thread(target=follow_work,args=(self.stop,self.queue_work),daemon=True).start()
        threading.Thread(target=follow_audio,args=(self.stop,self.enqueue,self.queue_laugh),daemon=True).start()
        threading.Thread(target=follow_reply_boundaries,args=(self.stop,self.queue_reply_boundary),daemon=True).start()

    def enter_workspace(self,number,direction):
        now=time.monotonic()
        self.playful_exit.stop()
        if self.leisure.busy or self.leisure.paused_dance:
            self.leisure.workspace_changed()
            self.avatar_size=self.size_for_layout(self.layout)
        self.workspace_serial+=1
        self.workspace_entry=(number,direction)
        self.entry_prepared=False
        self.entry_started=False
        self.entry_after=now+.28
        self.thought_marks.hide()
        self.work_displays.hide()
        self.window.set_opacity(0)
        self.walk.reset(now)
        self.walk.phase="workspace_entry"
        self.work_positioned=False
        self.js("workPositioned",False)
        display=self.window.get_display()
        _,px,py=display.get_default_seat().get_pointer().get_position()
        monitor=display.get_monitor_at_point(px,py)
        if self.workspace_primary and self.workspace_primary.get_boolean("workspaces-only-on-primary"):
            monitor=display.get_primary_monitor() or monitor
        area=monitor.get_workarea()
        w,h=self.avatar_size
        self.land_on_floor(area.x if direction>0 else area.x+area.width-w,area.y+area.height-h)
        self.window.get_window().move_to_desktop(number)
        self.js("prepareEntry",self.workspace_serial,direction)

    def begin_entry_when_visible(self,now):
        if self.entry_started or not self.entry_prepared or now<self.entry_after:return
        number,direction=self.workspace_entry
        native=self.window.get_window()
        if native.get_desktop() not in (number,0xffffffff):
            native.move_to_desktop(number)
            self.entry_after=now+.15
            return
        if self.floor_target:return
        self.entry_started=True
        self.walk.animate("walk",direction)
        self.js("startEntry",self.workspace_serial,direction)
        self.window.set_opacity(1)

    def queue_work(self,kind,token,started,target=None):
        GLib.idle_add(self.activities.event,kind,token,started,target)

    def queue_reply_boundary(self,thread,stamp):
        GLib.idle_add(self.control.interrupt_reply,thread,stamp)

    def queue_laugh(self,source):
        GLib.idle_add(self.voice_expression,"amused",source)

    def voice_expression(self,cue,source="manual"):
        if not self.prefs.get("chat_gestures",True):return
        if source=="audio" and self.control.has_voice_direction():return
        if cue=="amused" and self.ready:
            now=time.monotonic()
            if source!="plugin" and now-self.last_laugh<1.85:return
            self.last_laugh=now
            self.walk.make_room_for_laugh(now)
            print("laugh cue",source,flush=True)
        self.js("expression",cue)

    def areas(self):
        display=self.window.get_display()
        areas=[display.get_monitor(i).get_workarea() for i in range(display.get_n_monitors())]
        return sorted({(a.x,a.y,a.width,a.height) for a in areas if a.width>0 and a.height>0})

    def work_portal_side(self):
        x,y=self.window.get_position()
        w,h=self.avatar_size
        area=containing(self.layout,x+w/2,y+h/2)
        left,_,width,_=area
        limits=(left,left+width-w)
        obstacles=()
        walk=self.walk
        if walk.support and walk.window_stack:
            visible=walk.window_stack.visible
            for i,(xid,(lx,_,lw,_)) in enumerate(visible):
                if xid==walk.support[1]:
                    limits=(max(left,lx)-.28*w,min(left+width,lx+lw)-.72*w)
                    obstacles=tuple(rect for _,rect in visible[i+1:])
                    break
        side=1 if left+width-x-w/2>=x+w/2-left else -1
        kind=self.activities.showing
        bounds=self.avatar_bounds or {}
        sweep=bounds.get("actions",{}).get(kind)
        self.work_compact=False
        if not sweep or kind=="computer":return side
        side,dest,self.work_compact=place_action((x,y),w,sweep,area,limits,obstacles)
        if abs(dest-x)>1 and walk.phase=="sit" and walk.support and walk.pose[0]!="recline":
            old=walk.ledge_shift
            walk.ledge_shift+=dest-x
            seat=next((c for c in walk.ledges(x,y,w,h) if c[1:3]==walk.support[1:3]),None)
            if seat and abs(seat[4]-dest)<=2:
                walk.support=seat
                walk.phase="ledge_slide"
            else:
                walk.ledge_shift=old
                side,_,self.work_compact=place_action((x,y),w,sweep,area,(x,x),obstacles)
        elif abs(dest-x)>1 and kind!="code" and not walk.support and walk.phase in ("rest","work_rest"):
            walk.work_shift=dest
        elif abs(dest-x)>1:
            side,_,self.work_compact=place_action((x,y),w,sweep,area,(x,x),obstacles)
        canvas_height=self.window.get_size()[1]
        # Thought marks have their own transparent window and can legitimately
        # sit above the avatar's WebGL surface.
        l,t,r,b=sweep
        if l < -1 or r>w+1 or b>canvas_height+1 or (t < -1 and kind!="think"):
            self.work_compact=True
        return side

    def play_with_cursor(self,now,px,py,wx,wy,w,h):
        bounds=self.avatar_bounds
        available=(self.prefs.get("cursor_play",False) and bounds and
                   self.activities.showing is None and self.walk.can_play_with_cursor() and
                   (bounds.get("pose")==self.walk.pose[0] or
                    self.walk.cursor_engaged and bounds.get("pose")=="walk" and self.walk.pose[0]=="still"))
        active=False
        if available:
            local=(px-wx,py-wy)
            hx,hy=bounds["head"]
            face=bounds.get("face") or (hx-w*.08,hy-h*.07,hx+w*.08,hy+h*.06)
            active=self.cursor_gesture.sample(now,*local,w,h,face)
            if active and bounds.get("pose") in ("still","sit"):
                gesture=self.cursor_gesture
                if gesture.touch_palm(now,*local,hx,bounds.get("palms")):
                    self.js("highFive",gesture.clap)
                    if gesture.clap:self.walk.social_until=now+1.40
                active=gesture.contact_at is None or now-gesture.contact_at < .23
            else:
                active=False
        else:
            self.cursor_gesture.reset(clear_series=not self.prefs.get("cursor_play",False))
        if active:
            hx,hy=bounds["head"]
            self.js("cursorPlay",max(-1,min(1,(px-wx-hx)/(w*.5))),max(-1,min(1,(hy+wy-py)/(h*.24))),1,self.cursor_gesture.hand_side)
        elif self.cursor_playing:
            self.js("cursorPlay",0,0,0)
        self.cursor_playing=active
        self.walk.cursor_engaged=self.cursor_gesture.near_since is not None

    def set_ledge_canvas(self,enabled,at=None):
        self.ledge_canvas=enabled
        w,h=self.avatar_size
        # The lower, transparent portion accommodates dangling feet. The native
        # window can stay stationary while WebGL animates through the support.
        width=perch_width(self.walk.support,w,h) if enabled else w
        height=h+round(h*self.ledge_extra) if enabled else h
        if at is not None and self.window.get_window():
            self.window.get_window().move_resize(*at,width,height)
        else:
            self.window.resize(width,height)
        self.js("viewport",h,w)

    def land_on_floor(self,x,y):
        # A separate Gtk resize and move lets Mutter clamp the move using the
        # tall seated canvas, producing a second visible teleport on correction.
        self.ledge_canvas=False
        w,h=self.avatar_size
        self.floor_target=(x,y,w,h)
        self.window.get_window().move_resize(*self.floor_target)
        now=time.monotonic()
        self.floor_retry=now+.15
        self.floor_deadline=now+.30
        self.js("viewport",h)

    def size_for_layout(self,areas):
        scale=self.prefs.get("avatar_scale",1.0)
        wide_dance=self.leisure.mode in DANCES and not self.walk.support and not self.walk.flight
        aspect=max(self.avatar_aspect,1.22) if wide_dance else self.avatar_aspect
        height=round(min(520*scale,min(min(h*.96,w*.96/aspect) for _,_,w,h in areas)))
        return round(aspect*height),height

    def frame_dance(self):
        # Extend the drawing surface in place. At a monitor edge, the renderer
        # compensates for asymmetric expansion as the first step blends in.
        x,y = self.window.get_position()
        w,h = self.avatar_size
        center = x+w/2
        area = containing(self.layout,center,y+h/2)
        self.avatar_size = width,height = self.size_for_layout(self.layout)
        new_x = round(max(area[0],min(center-width/2,area[0]+area[2]-width)))
        self.land_on_floor(new_x,y+h-height)
        return new_x+width/2-center

    def place_at_home(self,startup=False,keep_perch=False):
        areas=self.areas()
        if not areas:
            return
        self.floor_target=None
        self.layout=areas
        display=self.window.get_display()
        if startup:
            monitor=display.get_primary_monitor() or display.get_monitor(0)
        else:
            x,y=self.window.get_position(); w,h=self.window.get_size()
            monitor=display.get_monitor_at_point(x+w//2,y+h//2)
        a=monitor.get_workarea()
        if self.leisure.mode in DANCES and not self.leisure.departing and not self.walk.support:
            if not self.walk.flight:self.frame_dance()
            return
        if self.leisure.busy and self.leisure.mode not in DANCES:
            if not self.leisure.departing:
                self.leisure.departing=True
                self.leisure.arrive(time.monotonic())
            return
        width,height=self.size_for_layout(areas)
        old_w,old_h=self.avatar_size
        self.avatar_size=(width,height)
        if startup:self.window.set_default_size(width,height)
        if keep_perch and self.walk.phase=="sit" and self.walk.support:
            x,y=self.window.get_position()
            seats=self.walk.ledges(round(x+(old_w-width)/2),round(y+(old_h-height)/2),width,height)
            seat=next((c for c in seats if c[1:3]==self.walk.support[1:3]),None)
            if seat:
                self.walk.support=seat
                self.set_ledge_canvas(True)
                self.walk.align_to_ledge()
                self.walk.next_scan=time.monotonic()+.30
                return
        self.set_ledge_canvas(False)
        if self.workspace_entry:
            self.enter_workspace(*self.workspace_entry)
            return
        self.window.move(*self.walk.home((a.x,a.y,a.width,a.height),width,height))
        self.walk.reset(time.monotonic())

    def js(self,method,*args):
        if self.ready:
            if method=="audio":
                self.control.audio(args[0])
                if args[0]>.015 and self.activities.showing=="code" and self.prefs.get("chat_gestures",True):
                    self.activities.hold_until=max(self.activities.hold_until,time.monotonic()+1.5)
            if method=="work" and args[0] is None and self.work_displays:
                self.work_displays.hide()
            if method=="travel":
                self.motion_serial+=1
                args=(*args[:2],args[2] if len(args)>2 else False,self.motion_serial)
            self.render_commands.add(method,args)
            if not self.render_scheduled:
                self.render_scheduled=True
                GLib.idle_add(self.flush_render_commands)

    def flush_render_commands(self):
        batch=self.render_commands.take()
        if not batch or self.stop.is_set():
            self.render_scheduled=False
            return False
        source="for(const [name,args] of "+json.dumps(batch,allow_nan=False)+"){window.runa[name](...args)};void 0"
        self.web.evaluate_javascript(source,-1,None,None,None,self.rendered,None)
        return False

    def rendered(self,web,result,_):
        try:
            web.evaluate_javascript_finish(result)
        except GLib.Error as error:
            if not self.stop.is_set():print("Runa renderer:",error.message,file=sys.stderr,flush=True)
        self.flush_render_commands()

    def message(self,_manager,result):
        msg=json.loads(result.get_js_value().to_string())
        kind,data=msg["kind"],msg["data"]
        if kind=="avatarBounds":
            self.avatar_bounds=data
            aspect=data.get("preferredAspect",.74)
            if aspect>0 and aspect!=self.avatar_aspect:
                self.avatar_aspect=aspect
                self.place_at_home(keep_perch=True)
                return
            if self.ledge_canvas and data["pose"]=="sit":
                w,h=self.avatar_size
                if data["width"]==w and data["bottom"]>h*(1+self.ledge_extra)-2:
                    # The projection includes vertices outside the current canvas.
                    # Grow once with a small margin so fabric cannot cause resize jitter.
                    extra=min(2,(data["bottom"]+6)/h-1)
                    if extra>self.ledge_extra+.005:
                        self.ledge_extra=extra
                        self.set_ledge_canvas(True)
            return
        if kind in ("modelPrepared","modelActivated","modelFailed"):
            self.models.message(kind,data)
            if kind=="modelActivated":
                self.ledge_extra=.44
                self.avatar_bounds=None
                if self.ledge_canvas:self.set_ledge_canvas(True)
            return
        if kind=="workstationProjection":
            self.workstation_projection=data
            return
        if kind=="deskAttention":
            self.desk_attention=bool(data)
            return
        if kind=="thoughtMarks":
            if not self.workspace_entry and not self.playful_exit.phase:self.thought_marks.draw(data)
            return
        if kind in ("entryPrepared","entryFinished"):
            if self.workspace_entry and data==self.workspace_serial:
                if kind=="entryPrepared":self.entry_prepared=True
                else:
                    _,direction=self.workspace_entry
                    self.workspace_entry=None
                    self.walk.phase="rest"
                    self.walk.animate("still",direction)
                    self.walk.next_scan=time.monotonic()+.85
            return
        if kind=="workOperating":
            self.activities.operating(data)
            return
        if kind=="workStowed":
            self.activities.stowed()
            return
        if kind in ("seated","protested","stood","hidden","visible"):
            if type(data) is int and data!=self.motion_serial:return
            if self.leisure.departing or self.leisure.mode=="cinema":
                if kind=="hidden":self.leisure.arrive(time.monotonic())
                return
            self.walk.animation_event(kind,data)
            return
        if kind=="ready":
            self.ready=True;self.status="Codex · Model ready"
            self.models.restore()
            self.js("viewport",self.avatar_size[1])
            self.js("gain",self.prefs.get("mouth_gain",1.55))
            self.js("chatGestures",self.prefs.get("chat_gestures",True))
            if self.workspace_entry:self.enter_workspace(*self.workspace_entry)
            else:self.walk.reset(time.monotonic())
        elif kind=="error":self.status=str(data)
        print(kind,json.dumps(data,ensure_ascii=False),flush=True)

    def enqueue(self,kind,value):
        GLib.idle_add(self.js,kind,value)

    def walk_frame(self, _widget, _clock):
        if self.ready and self.layout:
            now=time.monotonic()
            if self.floor_target:
                geometry=(*self.window.get_position(),*self.window.get_size())
                # Mutter can round or constrain a requested position. Let the
                # next navigation frame continue from the actual allocation.
                confirmed=all(abs(actual-wanted)<=1 for actual,wanted in zip(geometry,self.floor_target))
                if not confirmed and now<self.floor_deadline:
                    if self.floor_retry is not None and now>=self.floor_retry:
                        self.window.get_window().move_resize(*self.floor_target)
                        self.floor_retry=None
                    return True
                self.floor_target=None
            if not self.workspace_entry:
                if self.playful_exit.advance(now):return True
                if self.leisure.mode in DANCES and not self.leisure.departing:
                    if self.walk.support or self.walk.flight or self.walk.warp_target:
                        self.walk.step(now)
                        if not (self.walk.support or self.walk.flight or self.walk.warp_target):
                            self.walk.reset(now)
                            self.js("danceFraming",self.frame_dance())
                elif self.leisure.busy:self.leisure.move_chair(now)
                else:self.walk.step(now)
        return True

    def tick(self):
        if not self.ready:return True
        now=time.monotonic()
        if now>=self.next_layout_check:
            self.next_layout_check=now+1
            if self.areas()!=self.layout:self.place_at_home()
        if self.playful_exit.phase:
            self.work_displays.hide()
            self.thought_marks.hide()
            return True
        self.activities.update(now)
        cards = self.activities.side_screens(now)
        if not self.workspace_entry and not self.leisure.busy:
            self.walk.fit_workstation(self.workstation_projection,[k for k,_ in cards],self.activities.showing != "code")
        if cards and not self.workspace_entry and not self.leisure.busy:
            projection = self.workstation_projection or {}
            center = projection.get("center")
            anchor = None
            if center:
                xs, ys = zip(*center)
                anchor = (min(xs), min(ys), max(xs)-min(xs), max(ys)-min(ys))
            self.work_displays.draw(cards, self.avatar_size, center=self.activities.showing != "code",
                                    anchor=anchor, quads=projection)
        else:
            self.work_displays.hide()
        if self.workspace_entry:
            self.begin_entry_when_visible(now)
            return True
        self.leisure.tick(now)
        if self.floor_target:return True
        if self.leisure.busy:
            if self.leisure.mode=="cinema" and not self.leisure.departing:
                pointer=self.window.get_display().get_default_seat().get_pointer()
                _,px,py=pointer.get_position()
                self.leisure.notice_pointer(now,px,py)
            return True
        display=self.window.get_display()
        _,px,py=display.get_default_seat().get_pointer().get_position()
        wx,wy=self.window.get_position();w,h=self.avatar_size
        phase=self.walk.phase
        shelf=None
        if self.activities.showing=="paint" and phase=="sit" and self.walk.pose[0]=="sit" and self.walk.support and self.walk.window_stack:
            owner=self.walk.support[1]
            area=containing(self.layout,wx+w/2,self.walk.support[3])
            shelf=brush_shelf(self.walk.window_stack.visible,owner,(wx,wy),(w,h),area)
        if shelf!=self.paint_shelf:
            self.paint_shelf=shelf
            self.js("paintShelf",shelf)
        # Only the conductor needs a physical destination. All floating
        # surfaces travel in the avatar's local frame throughout a route.
        positioned=self.activities.showing!="computer" or phase=="work_center"
        if self.activities.showing and positioned!=self.work_positioned:
            self.work_positioned=positioned
            self.js("workPositioned",positioned)
        self.activities.aim(px,py,wx,wy,w,h)
        self.play_with_cursor(now,px,py,wx,wy,w,h)
        look_x,look_y=wx+w*.5,wy+h*.31
        bounds=self.avatar_bounds
        if bounds and self.walk.pose and bounds.get("pose")==self.walk.pose[0]:
            face=bounds.get("face")
            hx,hy=((face[0]+face[2])/2,(face[1]+face[3])/2) if face else bounds["head"]
            look_x,look_y=wx+hx,wy+hy
        if self.ledge_canvas and self.walk.pose[0]=="sit":wy+=round(h*.44)
        if self.walk.cursor_engaged:
            self.walk.pointer=(px,py)
        else:
            self.walk.notice_cursor(now,px,py,wx,wy,w,h)
            self.walk.avoid(now,px,py,wx,wy,w,h)
        clamp=lambda a:max(-1,min(1,a))
        gaze=(round(clamp((px-look_x)/480),3),round(clamp((look_y-py)/350),3)) if self.prefs.get("gaze",True) else (0,0)
        if gaze!=self.gaze:
            self.gaze=gaze;self.js("gaze",*gaze)
        return True

    def renderer_terminated(self,_view,reason):
        if self.stop.is_set():
            return
        self.renderer_failed=True
        self.ready=False
        print("Runa renderer terminated:",reason.value_nick,file=sys.stderr,flush=True)
        self.quit()

    def do_shutdown(self):
        self.stop.set()
        if self.cinema_watch:self.cinema_watch.close()
        if self.walk.window_stack:self.walk.window_stack.close()
        if self.work_displays:self.work_displays.close()
        if self.thought_marks:self.thought_marks.close()
        if self.tray:self.tray.close()
        Gtk.Application.do_shutdown(self)

if __name__=="__main__":
    app=Companion()
    status=app.run(sys.argv)
    sys.exit(1 if app.renderer_failed else status)
