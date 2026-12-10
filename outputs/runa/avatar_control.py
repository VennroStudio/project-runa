"""Local avatar commands shared by the desktop and its Codex plugin."""
import json
import math
import sqlite3
import time
from collections import deque

from gi.repository import Gio, GLib
from leisure import DANCES
from roaming import Jump, clamp, containing, preferred_seat
from work_scenes import KINDS, OUTCOMES, SEARCH_OUTCOMES

BUS = "local.vennro.RunaCodex"
INTERFACE = "local.vennro.Runa.Control"
PATH = "/local/vennro/Runa"
EMOTIONS = ("agree","pleased","amused","annoyed","sad","surprised","oh","ou","oops","startled","relaxed","wink_left","wink_right","smile","neutral")
REPLY_FACES = ("neutral","smile","pleased","sad","annoyed","surprised","relaxed","closed","closed_left","closed_right","oh","ou","aa","ih","ee","happy","angry","smiling")
GESTURES = EMOTIONS + ("glance","hair")
MOVES = ("walk","jump","sit","dismount","peek","playful_exit","rest",*DANCES)
XML = f"""<node><interface name="{INTERFACE}"><method name="Call">
<arg name="request" type="s" direction="in"/><arg name="result" type="s" direction="out"/>
</method></interface></node>"""


class AvatarControl:
    def __init__(self,app):
        self.app=app
        self.pending=deque()
        self.onset=None
        self.armed_at=0.0
        self.arm_deadline=0.0
        self.need_pause=False
        self.reply_face=None
        self.reply_thread=None
        self.last_sound=-100.0
        self.started=None
        self.interface=Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
        self.registration=app.get_dbus_connection().register_object(PATH,self.interface,self.call)

    def call(self,connection,sender,path,interface,method,args,invocation):
        try:
            request=json.loads(args.unpack()[0])
            result=self.command(request)
        except (ValueError,TypeError,KeyError,AttributeError,sqlite3.Error,OSError) as error:
            result={"ok":False,"reason":str(error)}
        invocation.return_value(GLib.Variant("(s)",(json.dumps(result,ensure_ascii=False),)))

    def select_face(self,face,thread=None):
        if face not in REPLY_FACES:raise ValueError("Unknown reply face")
        self.interrupt_reply()
        self.reply_thread=thread
        self.armed_at=time.time()
        self.need_pause=time.monotonic()-self.last_sound<.22
        self.reply_face={"smiling":"smile","happy":"pleased","angry":"annoyed"}.get(face,face)
        self.app.js("replyFace",self.reply_face)

    def arm(self, cues, thread=None):
        self.interrupt_reply()
        now=time.monotonic()
        self.pending=deque(cues)
        self.onset=None
        self.armed_at=time.time()
        self.arm_deadline=now+12
        self.need_pause=now-self.last_sound<.22
        self.reply_thread=thread

    def interrupt_reply(self, thread=None, stamp=None, role="user"):
        if thread and self.reply_thread and thread!=self.reply_thread:return
        if stamp is not None and stamp<self.armed_at:return
        # Do not let the previous assistant segment clear a freshly selected
        # face before this reply has started, or cancel independent gestures.
        if role=="assistant" and (self.reply_face is None or self.onset is None):return
        if self.reply_face is not None:
            self.reply_face=None
            self.app.js("replyFace",None)
        self.pending=deque()
        self.onset=None

    def audio(self,level):
        now=time.monotonic()
        gap=now-self.last_sound
        if self.reply_face is not None:
            # Message boundaries own the lifetime, including silent pauses.
            if gap>.22:self.need_pause=False
            if level>.015:
                if self.onset is None and not self.need_pause:self.onset=now
                self.last_sound=now
            return
        if self.onset is not None and gap>1.3:
            self.interrupt_reply()
        elif self.pending and self.onset is None and now>self.arm_deadline:
            self.interrupt_reply()
        if level<=.02:return
        if self.pending:
            if self.onset is None and (not self.need_pause or gap>.22):
                self.onset=now
            if self.onset is not None:
                gesture=None
                while self.pending and self.pending[0][0]<=now-self.onset:
                    _,gesture=self.pending.popleft()
                if gesture:self.play(gesture)
        self.last_sound=now

    def has_voice_direction(self):
        if self.reply_face is not None:return True
        now=time.monotonic()
        if self.onset is not None:return now-self.last_sound<=1.3
        return bool(self.pending) and now<=self.arm_deadline

    def play(self,gesture):
        self.started=(gesture,time.monotonic())
        if gesture=="ou" and self.onset is not None and self.pending:
            offset,following=self.pending[0]
            delay=offset-(self.started[1]-self.onset)
            if following in ("oops","sad") and 0<delay<=1.6:
                self.app.voice_expression(gesture,"plugin",delay)
                return
        self.app.voice_expression(gesture,"plugin")

    def command(self,request):
        app=self.app
        op=request.get("op")
        if op=="schedule_voice_reminder":
            return app.reminders.schedule(request["thread_id"],request["delay_seconds"],request["text"])
        if op=="collect_voice_reminder":
            return app.reminders.collect(request["thread_id"],request["id"])
        if op=="cancel_voice_reminder":
            return app.reminders.cancel(request["thread_id"],request["id"])
        if op=="list":
            return {"ok":True,"ready":app.ready,"gestures":GESTURES,"reply_faces":REPLY_FACES,"movements":MOVES,
                    "looking_up_from_code":app.desk_attention is True,
                    "reply_face":self.reply_face,
                    "rendered_face":getattr(app,"rendered_face",None),
                    "activities":KINDS+OUTCOMES+SEARCH_OUTCOMES,"activity":app.activities.showing,"activity_stage":app.activities.stage,
                    "phase":app.leisure.mode if app.leisure.mode in DANCES and not app.leisure.departing else app.walk.phase,"pose":app.walk.pose,"enabled":app.prefs.get("chat_gestures",True),
                    "pending":self.pending[0][1] if self.pending and self.has_voice_direction() else None,
                    "last_gesture":self.started[0] if self.started else None}
        if op=="configure":
            value=request.get("enabled")
            if type(value) is not bool:raise ValueError("enabled must be a boolean")
            app.set_preference("chat_gestures",value)
            if not value:self.interrupt_reply()
            return {"ok":True,"enabled":value}
        if not app.ready:return {"ok":False,"reason":"Runa is loading"}
        name=request.get("name")
        if op=="preview" and (name in SEARCH_OUTCOMES or name=="success"):
            kind="test_result" if name=="success" else "search_result"
            app.activities.event(kind,f"local-preview/{time.monotonic_ns()}/result",False,name)
            return {"ok":True,"activity":name}
        if op=="preview" and name in OUTCOMES:
            app.js("workResult",name)
            return {"ok":True,"activity":name}
        if op=="preview" and name in KINDS:
            alongside = request.get("alongside") or []
            if not isinstance(alongside, list) or any(k not in ("think","research","paint","inspect_image") for k in alongside):
                raise ValueError("Invalid secondary work activity")
            if alongside and name != "code":
                raise ValueError("Combined previews require a code scene")
            lifetime = 14 if alongside else 7
            if name == "computer":
                # Allow time to arrive. Once positioned, show several complete gestures.
                lifetime = 32 if app.activities.showing == name and app.activities.has_operated else 75
            app.activities.event(name,"local-preview",True,lifetime=lifetime)
            for extra in dict.fromkeys(alongside):
                app.activities.event(extra,"local-preview/"+extra,True,lifetime=lifetime)
            return {"ok":True,"activity":name}
        if op=="reply_face":
            if not app.prefs.get("chat_gestures",True):
                return {"ok":False,"reason":"Conversation gestures disabled"}
            self.select_face(name,request.get("thread_id"))
            return {"ok":True,"status":"selected for this reply","face":name}
        if op=="reply":
            if not app.prefs.get("chat_gestures",True):
                return {"ok":False,"reason":"Conversation gestures disabled"}
            cues=request.get("cues")
            if not isinstance(cues,list) or not 1<=len(cues)<=4:
                raise ValueError("Expected one to four emotional beats")
            plan=[]
            for cue in cues:
                if not isinstance(cue,dict):raise ValueError("Expected a cue object")
                delay=cue.get("at_seconds")
                emotion=cue.get("emotion")
                if emotion not in EMOTIONS:raise ValueError("Unknown conversation emotion")
                if (type(delay) not in (int,float) or not math.isfinite(delay) or not 0<=delay<=15
                        or (plan and delay<=plan[-1][0])):
                    raise ValueError("Offsets must increase and be between 0 and 15 seconds")
                plan.append((delay,emotion))
            # Compatibility for an already connected MCP client.
            if len(plan)==1 and plan[0][0]==0 and plan[0][1] in REPLY_FACES:
                self.select_face(plan[0][1],request.get("thread_id"))
                return {"ok":True,"status":"selected for this reply","face":plan[0][1],"beats":1}
            self.arm(plan,request.get("thread_id"))
            return {"ok":True,"status":"armed for Codex playback","beats":len(plan)}
        if op=="gesture" and name in GESTURES:
            if not app.prefs.get("chat_gestures",True):return {"ok":False,"reason":"Conversation gestures disabled"}
            if name in ("glance","hair") and app.walk.pose[0]!="still":
                return {"ok":False,"reason":"This standing gesture requires idle posture"}
            timing=request.get("timing","now")
            if timing=="next_voice":
                self.arm([(0,name)],request.get("thread_id"))
                return {"ok":True,"status":"armed for next Codex playback onset"}
            if timing!="now":raise ValueError("Unknown timing")
            self.interrupt_reply()
            self.play(name)
            return {"ok":True,"status":"started"}
        if op=="move" and name in MOVES:return self.move(name)
        raise ValueError("Unknown avatar command")

    def move(self,name):
        app=self.app
        walk=app.walk
        if name=="playful_exit":
            if not app.prefs.get("chat_gestures",True):return {"ok":False,"reason":"Conversation gestures disabled"}
            return app.playful_exit.start(time.monotonic())
        if getattr(app,"playful_exit",None) and app.playful_exit.phase:
            if name=="rest":
                app.playful_exit.stop()
                return {"ok":True,"status":"stopped"}
            return {"ok":False,"reason":"Runa is playing peekaboo"}
        if name in DANCES:
            if app.leisure.movie_point and app.prefs.get("auto_cinema",True) and not app.leisure.movie_dismissed:
                return {"ok":False,"reason":"Cinema mode is active"}
            started=app.leisure.request(name)
            return {"ok":True,"status":"started","movement":name} if started else {"ok":False,"reason":"Desktop not ready"}
        if app.leisure.busy or (name=="rest" and app.leisure.paused_dance):
            if name=="rest":
                app.leisure.stop()
                return {"ok":True,"status":"returning"}
            return {"ok":False,"reason":"Finish the current performance first"}
        if not app.layout or app.floor_target or walk.flight or (walk.phase not in ("sit","rest") and not (walk.phase=="work_rest" and (name=="peek" or (name=="walk" and walk.work_kind=="code")))):
            return {"ok":False,"reason":"Runa is transitioning"}
        x,y=app.window.get_position()
        w,h=app.avatar_size
        area=containing(app.layout,x+w/2,y+h/2)
        if name=="peek":
            _,px,py=app.window.get_display().get_default_seat().get_pointer().get_position()
            if not walk.request_peek(px,py,x,y,w,h):
                return {"ok":False,"reason":"No neighboring display available"}
        elif name=="sit":
            if walk.phase=="sit":return {"ok":True,"status":"already seated"}
            choices=walk.ledges(x,y,w,h)
            if not choices:return {"ok":False,"reason":"No exposed ledge with enough room"}
            walk.support=preferred_seat(choices)
            walk.ledge_shift=walk.step_aside=0
            walk.phase="warp_ledge"
        elif name=="rest" or (name in ("dismount","jump") and walk.support):
            if walk.support:walk.leave_ledge()
            else:walk.return_home(area,x,w,h)
        elif name=="dismount" or walk.support:
            return {"ok":False,"reason":"Requires a different supporting surface"}
        elif name=="jump":
            walk.phase="return"
            walk.route=deque(walk.home_route(area,x,w,h))
            walk.start_jump(Jump(x,area[1]+area[3]-h,walk.direction),x,y,h)
        else:
            if y!=area[1]+area[3]-h:return {"ok":False,"reason":"Walking requires the floor"}
            direction=1 if x+w/2<area[0]+area[2]/2 else -1
            dest=round(clamp(x+direction*h*.7,area[0],area[0]+area[2]-w))
            walk.route=deque([(dest,y),*walk.home_route(area,dest,w,h)])
            walk.phase="return"
        return {"ok":True,"status":"started","movement":name}
