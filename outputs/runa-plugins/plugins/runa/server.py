#!/usr/bin/python3
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from gi.repository import Gio, GLib

def call_avatar(op,**args):
    try:
        # Stdio hosts may start plugins with a minimal environment.
        if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            socket=Path(os.environ.get("XDG_RUNTIME_DIR",f"/run/user/{os.getuid()}"))/"bus"
            if socket.is_socket():os.environ["DBUS_SESSION_BUS_ADDRESS"]="unix:path="+str(socket)
        bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
        result=bus.call_sync("local.vennro.RunaCodex","/local/vennro/Runa","local.vennro.Runa.Control",
                             "Call",GLib.Variant("(s)",(json.dumps({"op":op,**args}),)),
                             GLib.VariantType.new("(s)"),Gio.DBusCallFlags.NO_AUTO_START,1500,None)
        return json.loads(result.unpack()[0])
    except GLib.Error as err:
        return {"ok":False,"reason":"Runa desktop unavailable","detail":err.message}


async def wait_reminder(thread_id,ident):
    # Return regularly so the caller can renew its wait within the tool timeout.
    deadline=time.monotonic()+20
    while True:
        result=await asyncio.to_thread(call_avatar,"collect_voice_reminder",thread_id=thread_id,id=ident)
        remaining=deadline-time.monotonic()
        if result.get("state")!="waiting" or remaining<=0:
            return result
        delay=min(2,max(.05,result["due"]-time.time()))
        await asyncio.sleep(min(delay,remaining))


def ensure_desktop():
    """One idempotent start on plugin connection, never on every utterance."""
    unit = 'runa-desktop.service'
    config = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home()/'.config')
    if not (config/'systemd/user'/unit).is_file():
        return
    if not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        return
    try:
        subprocess.run(['systemctl', '--user', '--no-block', 'start', unit],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       check=True, timeout=2)
    except (OSError, subprocess.SubprocessError) as exc:
        print('Runa desktop startup failed:', exc, file=sys.stderr)


def main():
    ensure_desktop()
    sys.path.insert(0,str(Path.home()/".local/share/runa-codex/mcp-runtime"))
    from mcp.server.fastmcp import FastMCP
    defaults=Path(__file__).resolve().parent/"skills/conversation/references/conversation-defaults.md"
    server=FastMCP("Runa",instructions=defaults.read_text(encoding="utf-8"))

    @server.tool()
    def schedule_voice_reminder(thread_id:str, delay_seconds:int, text:str) -> dict:
        """Speak the exact reminder in the current active Codex call after delay_seconds.
        Use the current Codex conversation ID. Closing the call expires the reminder."""
        return call_avatar("schedule_voice_reminder",thread_id=thread_id,delay_seconds=delay_seconds,text=text)

    @server.tool()
    async def wait_voice_reminder(thread_id:str, id:str) -> dict:
        """Wait for a Runa timer. Repeat on waiting, speak text on due, finish silently on inactive."""
        return await wait_reminder(thread_id,id)

    @server.tool()
    def cancel_voice_reminder(thread_id:str, id:str) -> dict:
        """Cancel a pending reminder in this chat using its returned id."""
        return call_avatar("cancel_voice_reminder",thread_id=thread_id,id=id)

    server.run(transport="stdio")


if __name__=="__main__":
    if len(sys.argv)==4 and sys.argv[1]=="wait":
        print(json.dumps(asyncio.run(wait_reminder(sys.argv[2],sys.argv[3])),ensure_ascii=False))
    else:
        main()
