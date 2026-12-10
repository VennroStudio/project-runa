"""Regression cases for overlapping Codex rollouts and the scene arbiter."""
from pathlib import Path
import json
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from work_events import _Lifetimes
from work_scenes import WorkScenes


class Results(unittest.TestCase):
    def test_viewer_file_uri_arrives_after_the_wrapper(self):
        from work_events import _side_detail
        self.event("room", "item_completed", "t",
                   item=dict(type="ImageView", id="v", path="file:///tmp/%D0%9E%20%2B%201.png"))
        token="room/item:v/inspect_image"
        self.assertEqual(self.events, [("inspect_image",token,True,None),
            ("side_detail",token,False,{"path":"/tmp/О + 1.png"}),
            ("inspect_image",token,False,None)])
        for uri in ("file://remote/path.png","file:///tmp/a%00.png","file:photo.png","https://host/a.png"):
            self.assertFalse(_side_detail("inspect_image",dict(path=uri)))
        raw="/tmp/%20+1.png"
        self.assertEqual(_side_detail("inspect_image",dict(path=raw)),dict(path=raw))

    def test_inspected_image_remains_on_the_desk_after_instant_view(self):
        s=WorkScenes(Mock(ready=True))
        with patch("work_scenes.time.monotonic",return_value=10):
            s.event("inspect_image","room/view",True)
            s.event("side_detail","room/view",False,{"path":"/tmp/photo.png"})
            s.event("inspect_image","room/view",False)
            s.operating("inspect_image")
            self.assertEqual(s.preferred(17)[0],"inspect_image")
            self.assertEqual(s.side_screens(17),(("inspect_image",{"path":"/tmp/photo.png"}),))
            self.assertIsNone(s.preferred(19)[0])

    def test_folder_prefix_and_pipe_preserve_the_action_without_exposing_queries(self):
        from work_events import _shell_caption
        for command, label in [
            ('cd repo && rg --files | head', 'Finding files'),
            ('cd repo; cat src/scene.js | tail', 'Reading · scene.js'),
            ('cd repo && python3 -m unittest discover', 'Running tests'),
            ('rg -n "private.py"', 'Searching code'),
            ("cd repo; echo 'do not show this'", 'Running command'),
            ('cd repo && npm run build', 'Building project'),
        ]:
            self.assertEqual(_shell_caption(command,False),label)

    def test_shared_sessions_only(self):
        from tempfile import TemporaryDirectory
        from work_events import _reasoning_homes
        with TemporaryDirectory() as root:
            base,work,other=[Path(root)/n for n in ('.codex','.codex-work','.codex-other')]
            for home in (base,work,other):
                home.mkdir()
                (home/'logs_2.sqlite').touch()
            (base/'sessions').mkdir()
            (other/'sessions').mkdir()
            (work/'sessions').symlink_to(base/'sessions')
            self.assertEqual(list(_reasoning_homes(base)),[base,work])
            self.assertEqual(list(_reasoning_homes(work)),[work,base])

    def test_completed_thought_coalesces_with_live_event_and_keeps_code(self):
        owner='10000000-0000-0000-0000-000000000001'
        path='rollout-2026-12-10T00-00-00-'+owner
        self.event(path,'task_started','t')
        self.event(path,'item_completed','t',item=dict(type='Reasoning',id='a'))
        token=path+'/t/thought'
        self.assertEqual(self.events,[('thought_beat',token,True,None)])
        app=Mock(ready=True)
        scenes=WorkScenes(app)
        with patch('work_scenes.time.monotonic',return_value=10) as now:
            scenes.event('code_turn',path+'/t/typing',True,'Editing')
            scenes.operating('code')
            scenes.event('think',owner+'/live/think',True)
            self.assertEqual(scenes.layers,(True,False))
            scenes.event(*self.events[0])
            self.assertNotIn(token,scenes.calls)
            scenes.event('think',owner+'/live/think',False)
            scenes.event(*self.events[0])
            self.assertNotIn(token,scenes.calls)
            now.return_value=13
            scenes.event(*self.events[0])
            self.assertEqual(scenes.layers,(True,False))
            scenes.update(15)
            self.assertEqual(scenes.layers,(False,False))
            self.assertEqual(scenes.showing,'code')
            self.assertFalse(any(c.args[:2]==('work',None) for c in app.js.call_args_list))

    def setUp(self):
        self.events = []
        self.watch = _Lifetimes(lambda *args: self.events.append(args))

    def event(self, path, typ, turn, **fields):
        p = dict(type=typ, turn_id=turn, **fields)
        raw = json.dumps(dict(timestamp="2026-12-09T12:00:00Z", type="event_msg", payload=p),
                         separators=(",", ":")).encode()
        self.watch.record(Path(path), raw)

    def command(self, path, ident, cmd, status, code, typ="item_completed", output=""):
        # Actual CommandExecution keys and ordering from desktop rollout.
        self.event(path, typ, "t", item=dict(type="CommandExecution", id=ident, process_id=None,
                   command=["/bin/bash", "-lc", cmd], cwd="/tmp", parsed_cmd=[], source="agent",
                   status=status, aggregated_output=output, exit_code=code, duration=None))


    def outcomes(self):
        return [(token.split('/')[0], target) for kind, token, _, target in self.events if kind == "test_result"]

    def test_concurrent_chats_and_replayed_events(self):
        for path in ["a", "b"]:
            self.event(path, "task_started", "t")
        self.command("a","first","python3 -m unittest discover","completed",0)
        self.command("b","first","npm test","completed",0,output="Tests: 2 passed")
        self.command("a","second","pytest -q","failed",1)
        self.assertEqual(self.outcomes(), [])
        for path in ["a","b","a"]:
            self.event(path,"task_complete","t")
        self.command("b","first","npm test","completed",0,output="Tests: 2 passed")
        self.event("b","task_complete","t")
        self.assertEqual(self.outcomes(), [("a","failure"),("b","success")])

    def test_late_terminal_event_cannot_clear_a_newer_turn(self):
        self.event('a','task_started','t')
        self.command('a','first','pytest','completed',0,output='1 passed in 0.1s')
        self.event('a','task_complete','older-turn')
        self.event('a','task_complete','t')
        self.assertEqual(self.outcomes(), [('a','success')])

    def test_interrupted_and_missing_exit(self):
        self.command("a","first","go test ./...","running",None,"item_started")
        self.event("a","turn_aborted","t")
        self.command("b","first","node --test","completed",None)
        self.event("b","task_complete","t")
        self.assertEqual(self.outcomes(), [("a","cancelled"),("b","unknown")])

    def test_empty_script_or_empty_collection_finishes_quietly(self):
        for path,command,output in [('a','npm test','nothing to do'),
                                    ('b','python3 -m unittest','Ran 0 tests in 0s\nOK'),
                                    ('c','cargo test','test result: ok. 0 passed; 0 failed')]:
            self.command(path,'x',command,'completed',0,output=output)
            self.event(path,'task_complete','t')
        self.assertEqual(self.outcomes(), [('a','unknown'),('b','unknown'),('c','unknown')])

    def test_real_runner_summaries(self):
        cases=[('pytest -q','4 passed in 0.21s'),('go test ./...','ok  example/internal  0.21s'),
               ('node --test','ℹ tests 3\nℹ pass 3'),('cargo test','test result: ok. 2 passed; 0 failed'),
               ('python3 -m unittest discover','Ran 4 tests in 0.001s\n\nOK')]
        for i,(command,output) in enumerate(cases):
            self.command(str(i),'x',command,'completed',0,output=output)
            self.event(str(i),'task_complete','t')
        self.assertEqual(self.outcomes(), [(str(i),'success') for i in range(len(cases))])

    def test_desktop_target_requires_an_absolute_actual_command(self):
        for command in ["echo 'xdotool mousemove 550 80'","xdotool mousemove_relative 550 80",
                        "xdotool mousemove --window 123 550 80","xdotool mousemove --sync 1550 80 click 1"]:
            self.command('a',command.split()[0],command,'completed',0)
        observed=[(start,target) for kind,_,start,target in self.events if kind=='computer']
        self.assertEqual(observed, [(True,(1550,80)), (False,(1550,80))])

    def test_file_edits_and_masked_exit_are_never_success(self):
        for i,cmd in enumerate(["echo pytest","printf ok > thing.py","pytest || true",
                                "pytest | tail -2","npm run build","pytest --version","cargo test --no-run"]):
            self.command("a",str(i),cmd,"completed",0)
        self.event("a","task_complete","t")
        self.assertTrue(all(target != "success" for _,target in self.outcomes()))

    def test_abort_after_pass_and_skipped_suites_never_celebrate(self):
        for path, output in [('a','Ran 3 tests in 0.2s\nOK (skipped=3)'),
                             ('b','Ran 3 tests in 0.2s\nOK (skipped=1)')]:
            self.command(path,'tests','python3 -m unittest','completed',0,output=output)
            self.event(path,'task_complete','t')
        self.command('c','tests','pytest','completed',0,output='2 passed')
        self.event('c','turn_aborted','t')
        self.assertEqual(self.outcomes(), [('a','unknown'),('b','success'),('c','cancelled')])

    def test_search_only_emits_documented_hits_or_confirmed_empty(self):
        for ident, action, results in [('x','search',[dict(type='text_result',url='https://example.test/')]),
                                      ('y','search',[]), ('z','openPage',[]),
                                      ('err','search',[dict(type='error',message='Network error')])]:
            self.event('a','task_started',ident)
            self.event('a','item_completed',ident,item=dict(type='Extension',kind='web.search',id=ident,
                       query='anything',action=dict(type=action),results=results))
            self.event('a','task_complete',ident)
        self.assertEqual([(token,outcome) for kind,token,_,outcome in self.events if kind=='search_result'],
                         [('a/x/x','found'),('a/y/y','empty')])

    def test_ten_searches_share_one_book_and_compatible_thought_layer(self):
        app=Mock(ready=True)
        app.work_portal_side.return_value=1
        scenes=WorkScenes(app)
        self.watch=_Lifetimes(scenes.event)
        chat='68edb150-122a-4629-86ec-4dc046a91a1e'
        owner='rollout-2026-12-10T01-00-00-'+chat
        with patch('work_scenes.time.monotonic') as clock:
            clock.return_value=1
            self.event(owner,'task_started','t')
            for n in range(10):
                clock.return_value=2+20*n
                item=dict(type='Extension',kind='web.search',id=str(n),action=dict(type='search'),results=[])
                self.event(owner,'item_started','t',item=item)
                scenes.operating('research')
                self.event(owner,'item_completed','t',item=item)
                scenes.event('think',chat+'/reason/think',True)
                scenes.update(clock.return_value+15)
                self.assertEqual((scenes.showing,scenes.layers),('research',(True,False)))
                scenes.event('think',chat+'/reason/think',False)
            self.assertEqual([c.args for c in app.js.call_args_list if c.args[0]=='work'],
                             [('work','research',owner,1,False)])
            self.event(owner,'task_complete','t')
            scenes.update(200)
            self.assertEqual(app.js.call_args.args,('work',None))
            self.assertEqual([c.args for c in app.js.call_args_list if c.args[0]=='workFinish'],
                             [('workFinish','empty')])
            scenes.stowed()
            self.assertIsNone(scenes.preferred(201)[0])

    def test_keyboard_keeps_both_overlays_until_their_own_events_end(self):
        app=Mock(ready=True)
        app.work_portal_side.return_value=1
        scenes=WorkScenes(app)
        self.watch=_Lifetimes(scenes.event)
        with patch('work_scenes.time.monotonic',return_value=1):
            self.event('a','task_started','t')
            self.event('a','item_started','t',item=dict(type='FileChange',id='edit',changes=[]))
            scenes.operating('code')
            scenes.event('think','other/1/think',True)
            self.assertEqual(scenes.layers,(False,False))
            item=dict(type='Extension',kind='web.search',id='lookup',action=dict(type='search'),results=[])
            self.event('a','item_started','t',item=item)
            scenes.event('think','a/r/think',True)
            self.assertEqual(scenes.layers,(True,True))
            self.event('a','item_completed','t',item=item)
            self.assertEqual(scenes.layers,(True,False))
            scenes.event('think','a/r/think',False)
            self.assertEqual(scenes.layers,(False,False))
            self.assertEqual([c.args for c in app.js.call_args_list if c.args[0]=='work'],
                             [('work','code','a',1,False)])
            self.event('a','turn_aborted','t')
            self.assertFalse(scenes.outcomes)

    def test_matching_prop_finishes_after_it_is_ready_and_abort_ends_the_gesture(self):
        app=Mock(ready=True)
        app.work_portal_side.return_value=1
        scenes=WorkScenes(app)
        with patch("work_scenes.time.monotonic", return_value=2):
            scenes.event('search_result','a/t/x',False,'found')
            app.js.assert_called_with('work','research','a',1,False)
            scenes.operating('research')
            scenes.update(2.4)
            app.js.assert_called_with('workFinish','found')
            scenes.event('work_interrupted','a/t',False)
            self.assertEqual(app.js.call_args.args,('work',None))
            scenes.stowed()
            scenes.update(12)
        self.assertEqual(sum(call.args==('workFinish','found') for call in app.js.call_args_list),1)

    def test_parallel_result_waits_for_matching_context_and_prop(self):
        app=Mock(ready=True)
        app.work_portal_side.return_value=-1
        scenes=WorkScenes(app)
        with patch('work_scenes.time.monotonic',return_value=5):
            scenes.event('paint','b/brush/paint',True)
            scenes.operating('paint')
            scenes.event('test_result','a/t/tests',False,'success')
            scenes.event('code','c/edit/code',True)
            scenes.event('paint','b/brush/paint',False)
            scenes.stowed()
            scenes.update(5)
            scenes.operating('code')
            scenes.update(5.5)
            self.assertNotIn(('workFinish','success'),[c.args for c in app.js.call_args_list])
            scenes.event('code','c/edit/code',False)
        scenes.update(10)
        scenes.stowed()
        scenes.update(11)
        app.js.assert_called_with('work','code','a',-1,False)
        scenes.operating('code')
        scenes.update(11.5)
        app.js.assert_called_with('workFinish','success')

    def test_keyboard_stays_out_across_ten_edits_and_reasoning(self):
        app=Mock(ready=True)
        app.work_portal_side.return_value=1
        scenes=WorkScenes(app)
        self.watch=_Lifetimes(scenes.event)
        with patch('work_scenes.time.monotonic') as clock:
            clock.return_value=1
            self.event('a','task_started','t')
            for n in range(10):
                clock.return_value=2+20*n
                item=dict(type='FileChange',id=str(n),changes=[{'path':f'/src/part{n}.js'}])
                for event in ('item_started','item_completed'):
                    self.event('a',event,'t',item=item)
                scenes.operating('code')
                scenes.event('think','a/r/think',True)
                scenes.update(clock.return_value+15)
                scenes.event('think','a/r/think',False)
            self.command('a','read','cat /tmp/helper.py','completed',0)
            self.event('a','task_complete','older-turn')
            scenes.update(200)
            self.assertEqual(scenes.showing,'code')
            self.assertEqual([c.args for c in app.js.call_args_list if c.args[0]=='work'],
                             [('work','code','a',1,False)])
            self.assertIn(('workCaption','Reading · helper.py','a/t/typing'),[c.args for c in app.js.call_args_list])
            self.event('a','turn_aborted','t')
            scenes.update(210)
            self.assertEqual(app.js.call_args.args,('work',None))
            scenes.stowed()
            self.command('a','late','cat /tmp/helper.py','completed',0)
            scenes.update(212)
            self.assertIsNone(scenes.showing)

    def test_project_and_file_log_targets(self):
        from tempfile import TemporaryDirectory
        from work_events import _wrapped_activity
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'package.json').write_text('{"name":"SkyLab"}')
            source='await tools.exec_command({cmd:"cat src/A.js src/b.js"}); await tools.exec_command({cmd:"npm run build"});'
            _,captions,_=_wrapped_activity(source,True,tmp)
            self.assertEqual(captions,['Reading · A.js','Reading · b.js','Building project · SkyLab'])
            self.event('a','item_started','t',item=dict(type='CommandExecution',id='build',process_id=None,
                       command=['/bin/bash','-lc','npm run build'],cwd=tmp,status='running'))
            self.assertTrue(any(event[3]=='Building project · SkyLab' for event in self.events))
        self.event('a','item_started','t',item=dict(type='FileChange',id='edit',changes=[
                   {'path':'src/A.js'},{'path':'src/b.js'}]))
        self.assertEqual([e[3] for e in self.events if e[0]=='code_turn'][-2:],['Editing · A.js','Editing · b.js'])

    def test_shell_edits_show_the_file_that_was_written(self):
        from work_events import _shell_caption
        for cmd in ("sed -i s/a/b/ 'src/my file.js'", "tee 'src/my file.js'",
                    "echo ok > 'src/my file.js'",
                    "python3 - <<'PYTHON'\nfrom pathlib import Path\np=Path('src/my file.js')\np.write_text('foo')\np=Path('other.py')\nPYTHON"):
            self.assertEqual(_shell_caption(cmd,False),'Editing · my file.js')

    def test_preview_keeps_existing_kinds_and_exposes_four_outcomes(self):
        from avatar_control import AvatarControl
        control=AvatarControl.__new__(AvatarControl)
        app=control.app=Mock(ready=True)
        control.pending=control.started=control.reply_face=None
        app.walk.pose=('still',1)
        for kind in ('research','code','computer','paint','inspect_image','think'):
            self.assertTrue(control.command({'op':'preview','name':kind})['ok'])
            app.activities.event.assert_called_with(kind,'local-preview',True,lifetime=75 if kind=='computer' else 7)
        for outcome in ('failure','cancelled','unknown'):
            self.assertIn(outcome,control.command({'op':'list'})['activities'])
            self.assertTrue(control.command({'op':'preview','name':outcome})['ok'])
            app.js.assert_called_with('workResult',outcome)
        for value in ('success','found','empty'):
            self.assertIn(value,control.command({'op':'list'})['activities'])
            self.assertTrue(control.command({'op':'preview','name':value})['ok'])
            kind,token,started,outcome=app.activities.event.call_args.args
            self.assertEqual(kind,'test_result' if value=='success' else 'search_result')
            self.assertTrue(token.startswith('local-preview/'))
            self.assertFalse(started)
            self.assertEqual(outcome,value)

    def test_one_paint_scene_stows_after_last_generation(self):
        app=Mock(ready=True)
        app.work_portal_side.return_value=-1
        scenes=WorkScenes(app)
        with patch("work_scenes.time.monotonic",return_value=10):
            scenes.event("paint","a/1/paint",True)
            scenes.operating("paint")
            scenes.event("paint","a/2/paint",True)
            scenes.event("paint","a/1/paint",False)
            scenes.update(15)
            self.assertEqual([a.args for a in app.js.call_args_list],[("work","paint","a",-1,False)])
        with patch("work_scenes.time.monotonic",return_value=16):
            scenes.event("paint","a/2/paint",False)
            scenes.event("paint","a/2/paint",False)
        scenes.update(18)
        self.assertEqual([a.args for a in app.js.call_args_list][-1],("work",None))

if __name__=="__main__":
    unittest.main()
