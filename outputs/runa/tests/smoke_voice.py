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
    db.execute('CREATE TABLE thread_realtime_items(thread_id TEXT,item_type TEXT,rollout_ordinal INTEGER PRIMARY KEY,item_json TEXT)')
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
            frames.append(msg["data"])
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
        names={tool.name for tool in (await session.list_tools()).tools}
        assert names=={"schedule_voice_reminder","wait_voice_reminder","cancel_voice_reminder"}
        with sqlite3.connect(history) as db:
            db.execute("INSERT INTO thread_realtime_items VALUES (?,?,?,?)",(
                "test","realtime_session_started",1,json.dumps({"realtime_session_id":"call"})))
        args={"thread_id":"test","delay_seconds":30,"text":"test"}
        response=await session.call_tool("schedule_voice_reminder",args)
        reminder=json.loads(response.content[0].text)
        assert reminder["ok"],reminder
        response=await session.call_tool("cancel_voice_reminder",{"thread_id":"test","id":reminder["id"]})
        assert json.loads(response.content[0].text)["ok"]

        for n in range(2):
            frames.clear()
            for frequency in [U,A,None]:
                for _ in range(15):
                    data=waveform(frequency,40) if frequency is not None else bytes(1280)
                    app.enqueue('audio',.23 if frequency is not None else 0,detector.detect(data))
                    c.GLib.idle_add(app.js,'probe')
                    await asyncio.sleep(.04)
            assert any(r["ouWeight"]>.9 and r["speaking"] for r in frames), "U never rounded"
            assert any(r["mouth"]>.7 and r["ouWeight"]<.1 for r in frames), "A never opened"
            assert not frames[-1]["mouth"] and not frames[-1]["speaking"], "mouth stuck"
            assert all("gesture" not in r and "replyFace" not in r for r in frames)
        print("PASS voice reminders and lip sync with no reply emotion commands",flush=True)
    success=True


def worker():
    try:
        asyncio.run(verify())
    finally:
        c.GLib.idle_add(app.quit)


Thread(target=worker,daemon=True).start()
app.run([sys.argv[0]])
sys.exit(0 if success else 1)
