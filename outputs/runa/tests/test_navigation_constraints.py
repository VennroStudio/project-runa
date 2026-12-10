"""Navigation reaches a stable pose using the position the X11 manager grants."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from roaming import Walk, monitor_path


LEFT=(0,0,1080,1920)
RIGHT=(1080,553,1920,1052)
SIZE=(308,416)


class Window:
    def __init__(self,pos,constrain):
        self.pos=pos
        self.constrain=constrain
        self.moves=[]

    def get_position(self):
        return self.pos

    def move(self,x,y):
        self.moves.append((x,y))
        self.pos=self.constrain(x,y)


class Desktop:
    def __init__(self,pos=(100,1504),constrain=lambda x,y:(x,y)):
        self.window=Window(pos,constrain)
        self.events=[]
        self.app=SimpleNamespace(window=self.window,layout=[LEFT,RIGHT],prefs={},avatar_size=SIZE,
                                 ledge_canvas=False,land_on_floor=self.window.move,
                                 set_ledge_canvas=lambda value:setattr(self.app,'ledge_canvas',value),
                                 js=lambda *args:self.events.append(args))
        self.walk=Walk(self.app)
        self.walk.ledges=lambda *_:[]
        self.time=self.walk.last

    def frames(self,n,cursor=None):
        for _ in range(n):
            self.time+=.05
            w=self.walk
            if cursor:
                w.notice_cursor(self.time,*cursor,*self.window.pos,*SIZE)
            w.step(self.time)
            # Deliver the renderer's completion message after the movement request.
            event={'warp_out':'hidden','warp_in':'visible','rise':'stood','sit_annoyed':'protested'}.get(w.pose[0])
            if event:w.animation_event(event,True)

    def travel_count(self,pose):
        return sum(event[:2]==('travel',pose) for event in self.events)


class Constraints(unittest.TestCase):
    def test_monitor_removed_before_crossing_cancels_the_transition(self):
        desk=Desktop()
        walk=desk.walk
        walk.phase="annoyed"
        walk.animate("annoyed",1)
        walk.destination=RIGHT
        walk.wait_until=desk.time
        desk.app.layout=[LEFT]

        desk.frames(1)

        self.assertEqual(walk.phase,"rest")
        self.assertEqual(walk.pose[0],"still")
        self.assertIsNone(walk.destination)
        self.assertFalse(walk.route)
        self.assertFalse(walk.request_peek(1500,800,*desk.window.pos,*SIZE))

    def test_monitor_route_prefers_connected_legs_around_an_empty_corner(self):
        start=(0,0,1000,700)
        turn=(1000,0,1000,700)
        end=(1000,700,1000,700)
        self.assertEqual(monitor_path([start,end,turn],start,end),[start,turn,end])
        self.assertEqual(monitor_path([start,turn],start,end),[])

    def test_requested_peek_reaches_neighbor_with_cursor_still_on_source(self):
        for seated in (False,True):
            desk=Desktop(pos=(250,485) if seated else (250,1504))
            walk=desk.walk
            if seated:
                seat=(0,5,-1,900,250,0,LEFT)
                walk.support=seat
                walk.ledges=lambda *_:[seat]
                walk.phase="sit"
                walk.animate("sit",1)
            cursor=(100,300)
            walk.pointer=cursor
            self.assertTrue(walk.request_peek(*cursor,*desk.window.pos,*SIZE))
            self.assertEqual(walk.destination,RIGHT)
            for _ in range(600):
                desk.frames(1,cursor)
                if walk.phase=="peek":break
            self.assertEqual(walk.phase,"peek")
            desk.frames(20,cursor)
            self.assertEqual(walk.phase,"peek")
            desk.frames(45,cursor)
            self.assertFalse(walk.manual_peek)
            self.assertEqual(walk.phase,"peek_goodbye")

    def test_returning_cursor_relaxes_after_the_actual_standing_or_seated_protest(self):
        for seated in (False,True):
            for protested in (False,True):
                desk=Desktop(pos=(250,485) if seated else (250,1504))
                w=desk.walk
                if seated:
                    seat=(0,5,-1,900,250,0,LEFT)
                    w.support=seat
                    w.ledges=lambda *_:[seat]
                    w.phase="sit"
                    w.animate("sit",1)
                w.cursor_area=LEFT
                w.notice_cursor(desk.time,1500,800,*desk.window.pos,*SIZE)
                w.step(desk.time+(1.8 if protested else .5))
                self.assertEqual(w.phase,("seated_annoyed" if seated else "annoyed") if protested else "notice")
                now=desk.time+(2.2 if protested else .6)
                w.notice_cursor(now,250,300,*desk.window.pos,*SIZE)
                w.notice_cursor(now+.1,252,304,*desk.window.pos,*SIZE)
                self.assertEqual(desk.events.count(("reconcile",)),int(protested))
                if protested:
                    pos=desk.window.pos
                    w.step(now+.5)
                    self.assertEqual((w.pose[0],desk.window.pos),("sit" if seated else "still",pos))

    def test_return_during_rise_waits_for_the_seat_and_cancels_if_the_pointer_leaves(self):
        for leaves in (False,True):
            desk=Desktop(pos=(250,485))
            w=desk.walk
            seat=(0,5,-1,900,250,0,LEFT)
            w.support=seat
            w.ledges=lambda *_:[seat]
            w.phase="sit"
            w.animate("sit",1)
            w.cursor_area=LEFT
            w.notice_cursor(desk.time,1500,800,*desk.window.pos,*SIZE)
            w.step(desk.time+2)
            w.animation_event("protested",True)
            w.notice_cursor(desk.time+2.3,250,300,*desk.window.pos,*SIZE)
            w.animation_event("stood",True)
            self.assertEqual((w.phase,desk.events.count(("reconcile",))),("landing",0))
            if leaves:w.notice_cursor(desk.time+2.5,1500,800,*desk.window.pos,*SIZE)
            w.animation_event("seated",True)
            w.animation_event("seated",True)
            self.assertEqual(desk.events.count(("reconcile",)),0 if leaves else 1)

    def test_cursor_holds_the_ground_position_then_resumes_same_route(self):
        desk=Desktop()
        walk=desk.walk
        walk.phase="return"
        walk.route.append((430,1504))
        desk.frames(4)
        self.assertEqual(walk.pose[0],"walk")
        position=desk.window.pos
        walk.cursor_engaged=True
        desk.frames(16)
        self.assertEqual(desk.window.pos,position)
        self.assertEqual(walk.pose[0],"still")
        self.assertEqual(list(walk.route),[(430,1504)])
        walk.cursor_engaged=False
        desk.frames(8)
        self.assertGreater(desk.window.pos[0],position[0])

    def test_hand_target_stays_on_same_desktop_edge_as_overlay_moves(self):
        desk=Desktop()
        walk=desk.walk
        walk.grip_edge=(1080,1605)
        for x,y in ((772,1504),(860,1459),(903,1468),(923,1372)):
            walk.send_grip_frame(1,.27,0,.53,x,y)
            name,prepare,t,impact,row,peak,column=desk.events[-1]
            self.assertEqual(name,'jumpFrame')
            self.assertAlmostEqual(x+column*SIZE[0],1080)
            self.assertAlmostEqual(y+row*SIZE[1],1605)

    def test_upward_peek_takes_off_fully_inside_source_monitor(self):
        from roaming import Jump, crossing
        for width,height in ((269,364),(308,416)):
            for source,destination in ((LEFT,RIGHT),((1080,0,1080,1920),(-840,553,1920,1052))):
                approach,after,pose,direction=crossing(source,destination,width,height,look=True)
                self.assertEqual(pose,'peek_hold')
                x,y=approach[0]
                self.assertGreaterEqual(x,source[0])
                self.assertLessEqual(x+width,source[0]+source[2])
                self.assertIsInstance(approach[-1],Jump)
                self.assertEqual(approach[-1].motion,'catch_edge')
                self.assertGreater(direction*(approach[-1].x-x),0)

    def test_computer_moves_once_per_requested_monitor_despite_offset(self):
        for offset in (1,8):
            with self.subTest(offset=offset):
                desk=Desktop(constrain=lambda x,y:(x+offset,y))
                desk.walk.set_work('computer',(96,96))
                desk.frames(240)
                self.assertEqual((desk.walk.phase,desk.window.pos[1]),('work_center',1504))
                self.assertAlmostEqual(desk.window.pos[0],386,delta=2*offset)
                self.assertTrue(desk.travel_count('walk'))
                self.assertTrue(all(y==1504 for _,y in desk.window.moves))
                desk.walk.set_work('computer',(1500,850))
                desk.frames(520)
                self.assertEqual((desk.walk.phase,desk.window.pos[1]),('work_center',1189))
                self.assertAlmostEqual(desk.window.pos[0],1886,delta=2*offset)
                self.assertEqual(desk.travel_count('warp_out'),0)
                count=len(desk.window.moves)
                desk.walk.set_work('computer',(1700,920))
                desk.frames(60)
                self.assertEqual(len(desk.window.moves),count)

    def test_conductor_steps_down_from_seat_then_walks_to_floor_center(self):
        desk=Desktop(pos=(130,485))
        seat=(0,5,-1,900,130,0,LEFT)
        desk.walk.support=seat
        desk.walk.ledges=lambda *_:[seat]
        desk.walk.phase="sit"
        desk.walk.animate("sit",1)
        desk.walk.set_work("computer",(200,400))
        desk.frames(260)
        self.assertEqual(desk.travel_count("dismount"),1)
        self.assertEqual(desk.travel_count("warp_out"),0)
        self.assertGreater(desk.travel_count("walk"),0)
        self.assertEqual(desk.walk.phase,"work_center")
        self.assertEqual(desk.window.pos[1],1504)

    def test_route_settles_at_clamped_home_without_restarting(self):
        desk=Desktop(constrain=lambda x,y:(min(764,x),y))
        desk.walk.cursor_area=LEFT
        desk.frames(240)
        sent=len(desk.window.moves)
        desk.frames(60)
        self.assertEqual((desk.walk.phase,desk.walk.pose[0],desk.window.pos),('rest','still',(764,1504)))
        self.assertEqual(len(desk.window.moves),sent)

    def test_typing_preserves_the_next_stride_and_the_monitor_crossing(self):
        desk=Desktop(pos=(250,1504))
        walk=desk.walk
        walk.cursor_area=RIGHT
        walk.destination=RIGHT
        walk.approach_cursor(LEFT,desk.window.pos[0],*SIZE)
        desk.frames(4)
        self.assertEqual(walk.pose,('walk',1))
        previous=desk.window.pos
        route=list(walk.route)
        landing=list(walk.after_peek)
        events=len(desk.events)
        walk.set_work('code')
        desk.frames(1,(1500,800))
        self.assertEqual((walk.phase,list(walk.route),list(walk.after_peek),walk.destination),
                         ('approach_seam',route,landing,RIGHT))
        self.assertGreater(desk.window.pos[0],previous[0])
        self.assertTrue(any(event[0]=='walkDistance' for event in desk.events[events:]))
        self.assertFalse(any(event[0]=='travel' for event in desk.events[events:]))
        desk.frames(450,(1500,800))
        self.assertEqual(desk.travel_count('catch_edge'),1)
        self.assertEqual(desk.travel_count('vault'),1)
        self.assertGreaterEqual(desk.window.pos[0],RIGHT[0])
        self.assertEqual(walk.work_kind,'code')
        home_x,home_y=walk.home(RIGHT,*SIZE)
        self.assertLessEqual(abs(desk.window.pos[0]-home_x),1)
        self.assertEqual(desk.window.pos[1],home_y)

    def test_portable_work_allows_a_new_monitor_request_from_rest(self):
        for activity in ('code','research','inspect_image','paint','think'):
            with self.subTest(activity=activity):
                self.check_work_crossing(activity)

    def check_work_crossing(self,activity):
        desk=Desktop()
        walk=desk.walk
        walk.cursor_area=LEFT
        walk.set_work(activity)
        desk.frames(3)
        desk.frames(450,(1500,800))
        self.assertGreaterEqual(desk.window.pos[0],RIGHT[0])
        self.assertEqual(desk.travel_count('vault'),1)
        self.assertEqual(walk.work_kind,activity)

    def test_work_adjust_stops_at_permitted_position(self):
        desk=Desktop(constrain=lambda x,y:(min(250,x),y))
        desk.walk.set_work('research')
        desk.walk.work_shift=258
        desk.frames(120)
        self.assertEqual((desk.walk.phase,desk.walk.work_shift,desk.window.pos),('rest',None,(250,1504)))

    def test_slide_settles_and_follows_subsequent_moves_of_the_same_ledge(self):
        desk=Desktop(pos=(220,485),constrain=lambda x,y:(min(250,x),y))
        seat=[0,5,-1,900,258,0,LEFT]
        w=desk.walk
        w.support=seat
        w.ledges=lambda *_:[seat]
        w.phase='ledge_slide'
        w.animate('sit',1)
        desk.frames(100)
        self.assertEqual((w.phase,desk.window.pos),('sit',(250,485)))
        sent=len(desk.window.moves)
        desk.frames(30)
        self.assertEqual(len(desk.window.moves),sent)
        seat[3:5]=930,140
        desk.frames(20)
        self.assertEqual(desk.window.pos,(140,515))

    def test_vertical_portal_returns_to_clamped_top_home_only_once(self):
        desk=Desktop(pos=(772,1504),constrain=lambda x,y:(x,max(8,y)))
        desk.app.prefs['rest_corner']='top-right'
        desk.walk.cursor_area=LEFT
        desk.frames(80)
        self.assertEqual((desk.walk.phase,desk.window.pos),('rest',(772,8)))
        self.assertEqual(desk.travel_count('warp_out'),1)

    def test_perch_without_vertical_contact_dismounts_once(self):
        desk=Desktop(pos=(250,493),constrain=lambda x,y:(x,max(493,y)))
        w=desk.walk
        w.support=(0,5,-1,900,250,0,LEFT)
        seat=w.support
        w.ledges=lambda *_:[seat]
        w.phase='sit'
        w.animate('sit',1)
        for _ in range(240):
            desk.frames(1,(50,50))
        self.assertEqual(w.phase,'rest')
        self.assertIsNone(w.support)
        self.assertEqual(desk.window.pos[1],1504)
        self.assertEqual(desk.travel_count('dismount'),1)

    def test_gripped_crossing_lands_on_requested_monitor_or_returns_visibly(self):
        for cancel in (False,True):
            with self.subTest(cancel=cancel):
                desk=Desktop(pos=(772,1504))
                desk.walk.cursor_area=LEFT
                right=(1500,1200)
                for _ in range(240):
                    desk.frames(1,right)
                    if desk.walk.phase=='peek' and desk.walk.pose[0]=='peek_hold':break
                self.assertEqual((desk.walk.phase,desk.walk.pose[0]),('peek','peek_hold'))
                desk.frames(400,(110,110) if cancel else right)
                wanted=(772,1504) if cancel else (2692,1189)
                self.assertEqual(desk.walk.phase,'rest')
                self.assertTrue(all(abs(a-b)<=1 for a,b in zip(desk.window.pos,wanted)),desk.window.pos)
                self.assertEqual(desk.travel_count('vault'),int(not cancel))
                self.assertEqual(desk.events.count(('waveGoodbye',)),int(cancel))
                if cancel:self.assertTrue(any(e[:2]==('travel','jump') for e in desk.events))

    def test_wave_finishes_on_the_same_spot_before_walking_back(self):
        for direction in (1,-1):
            screens=[(0,0,1100,800),(1100,0,1100,800)]
            src,dest=screens[::direction]
            floor=800-SIZE[1]
            desk=Desktop(pos=(src[0]+350,floor))
            desk.app.layout=screens
            walk=desk.walk
            walk.cursor_area=src
            there=(dest[0]+550,100)
            for _ in range(240):
                desk.frames(1,there)
                if walk.phase=='peek':break
            self.assertEqual(walk.phase,'peek')
            position=desk.window.pos
            here=(src[0]+550,100)
            desk.frames(20,here)
            self.assertEqual((walk.phase,desk.window.pos),('peek_goodbye',position))
            self.assertEqual(desk.events.count(('waveGoodbye',)),1)
            desk.frames(260,here)
            self.assertEqual((walk.phase,desk.window.pos),('rest',(src[0]+src[2]-SIZE[0],floor)))
