"""Exercise the real VRM, MCP server and GUI on a private display and bus.

Run via RUNA_PRIVATE_DISPLAY=1 xvfb-run -a dbus-run-session -- /usr/bin/python3 tests/smoke_voice.py.
Optional arguments: desktop app directory, plugin directory. Nothing is played.
"""
import asyncio
import json
import os
from pathlib import Path
import sys
import sqlite3
import tempfile
from threading import Thread, Event
import time
from types import SimpleNamespace

HERE = Path(__file__).resolve().parents[1]
ROOT = Path(sys.argv[1]).resolve() if len(sys.argv)>1 else HERE
PLUGIN = Path(sys.argv[2]).resolve() if len(sys.argv)>2 else HERE.parent/'runa-plugins/plugins/runa'
if not os.environ.get("RUNA_PRIVATE_DISPLAY") or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
    raise SystemExit("Use RUNA_PRIVATE_DISPLAY=1 with xvfb-run and dbus-run-session")
private = tempfile.TemporaryDirectory()
os.environ["XDG_CONFIG_HOME"] = private.name
sys.path[:0] = [str(ROOT), str(Path.home()/'.local/share/runa-codex/mcp-runtime')]
os.environ["CODEX_HOME"] = private.name
history=Path(private.name)/'thread_history_1.sqlite'
with sqlite3.connect(history) as db:
    db.execute('CREATE TABLE thread_realtime_items(thread_id TEXT,item_type TEXT,created_at_ms INTEGER,item_json TEXT)')
db.close()
import companion as c
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_rounded_vowel import waveform, U, A, RoundedVowel

c.CONFIG.parent.mkdir(exist_ok=True)
c.CONFIG.write_text(json.dumps(dict(avatar_scale=2,auto_cinema=False,auto_music=False)))
c.follow_audio = c.follow_work = lambda *a: None
c.Tray = lambda *_: SimpleNamespace(close=lambda: None)
ready = Event()
frames = []


class TestApp(c.Companion):
    def message(self, manager, result):
        msg=json.loads(result.get_js_value().to_string())
        if msg["kind"]=="probe":
            frames.append((time.monotonic(),self.rendered_face if hasattr(self,"rendered_face") else None,msg["data"]))
            return
        super().message(manager,result)
        if msg["kind"]=="ready":
            ready.set()


app=TestApp()
success=False


async def verify():
    global success
    assert ready.wait(45), "VRM did not load"
    detector=RoundedVowel()
    server=StdioServerParameters(command='/usr/bin/python3',args=[str(PLUGIN/'server.py')],
        env={**os.environ,'XDG_CONFIG_HOME':private.name})
    async with stdio_client(server) as (read,write), ClientSession(read,write) as session:
        hello=await session.initialize()
        guide=(PLUGIN/'skills/conversation/references/conversation-defaults.md').read_text()
        assert hello.instructions==guide, 'MCP and session defaults diverged'
        tools=(await session.list_tools()).tools
        choices=next(t for t in tools if t.name=='set_reply_face').inputSchema['properties']['name']['enum']
        scenarios=[line.split('|')[2].strip() for line in guide.splitlines() if line.startswith('| ')][1:]
        assert len(set(scenarios))==14 and set(scenarios)<=set(choices)
        async def call(name,args):
            response=await session.call_tool(name,args)
            data=json.loads(response.content[0].text)
            assert data['ok'],data
            return data
        assert (await call('list_animations',{}))['ready']
        for directed in (False, True, True, False):
            if directed:
                cues=[dict(emotion=e,at_seconds=t) for t,e in
                      [(0,'ou'),(.4,'oops'),(1.6,'ou'),(2.,'oops')]]
                assert (await call('express_reply',{'cues':cues}))['beats']==4
            start=time.monotonic()
            for i in range(100):
                phase=i%40
                # Directed trials use an open sound to stress suppression of AA.
                sound=U if not directed and phase<10 else A
                voiced=i<80 and (phase<14 or 18<=phase<22 or 24<=phase<31)
                data=waveform(sound,40) if voiced else bytes(1280)
                app.enqueue('audio',.23 if voiced else 0,detector.detect(data))
                c.GLib.idle_add(app.js,'probe')
                await asyncio.sleep(max(0,start+(i+1)*.04-time.monotonic()))
            def interval(lo,hi):
                return [(face,r) for stamp,face,r in frames if lo<=stamp-start<hi]
            for t in (0,1.6):
                rounded=interval(t+.10,t+.42)
                assert any(f=='ou' and r['lipWeight']<.02 and r['speaking'] for f,r in rounded), (directed,t,'U missing',[(f,r.get('lipWeight')) for f,r in rounded])
                assert any(r['lipWeight']>.4 for _,r in interval(t+.46,t+.63)), (directed,t,'late speech')
                if directed:
                    assert any(f=='sad' and r['gesture']=='oops' and r['lipWeight']>.4
                               for f,r in interval(t+.9,t+1.25)),(directed,t,'Sad with speech missing')
            assert any(not r['lipWeight'] and not r['ouWeight'] for _,r in interval(3.4,3.93)), 'mouth stuck'
            print('PASS two U releases, voiced words and closure, directed:',directed,flush=True)
        presets=dict(smile='relaxed',annoyed='angry',pleased='happy',closed='blink',
                     closed_right='blinkRight',closed_left='blinkLeft')
        assert set(scenarios)<=set((await call('list_animations',{}))['reply_faces'])
        for choice in scenarios:
            expected=presets.get(choice,choice)
            await call('set_reply_face',dict(name=choice,thread_id='test'))
            await asyncio.sleep(.25)
            observed=(await call('list_animations',{}))['rendered_face']
            assert observed==expected,(choice,observed)
        await call('set_reply_face',dict(name='sad',thread_id='test'))
        await asyncio.sleep(.4)
        assert (await call('list_animations',{}))['rendered_face']=='sad'
        start=time.monotonic()
        for i in range(170):
            if i==44:c.GLib.idle_add(app.js,'workResult','success')
            app.enqueue('audio',0 if 52<=i<115 else .17, i%5==0)
            c.GLib.idle_add(app.js,'probe')
            await asyncio.sleep(.04)
        samples=[(face,r) for stamp,face,r in frames if stamp>=start]
        assert len(samples)>80 and all(f=='sad' for f,r in samples)
        assert any(r['lipWeight']>.3 for f,r in samples[-15:]) and any(not r['lipWeight'] for f,r in samples)
        with sqlite3.connect(history) as db:
            db.execute("INSERT INTO thread_realtime_items VALUES (?,?,?,?)",('test','transcript_segment',int(time.time()*1000),json.dumps(dict(role='assistant'))))
        db.close()
        await asyncio.sleep(.5)
        assert (await call('list_animations',{}))['reply_face'] is None
        print('PASS VRoid faces, Sad throughout voice, pause and success, released on message end',len(samples),flush=True)
    success=True


def worker():
    try:
        asyncio.run(verify())
    finally:
        c.GLib.idle_add(app.quit)


Thread(target=worker,daemon=True).start()
app.run([sys.argv[0]])
sys.exit(0 if success else 1)
