#!/usr/bin/python3
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Literal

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
        if result.get("state")!="waiting" or time.monotonic()>=deadline:
            return result
        await asyncio.sleep(min(2,max(.05,result["due"]-time.time()),deadline-time.monotonic()))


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
    from pydantic import BaseModel, Field

    class EmotionalBeat(BaseModel):
        emotion: Literal["agree","pleased","amused","annoyed","sad","surprised","oh","ou","oops","startled","relaxed","wink_left","wink_right","smile","neutral"]
        at_seconds: float = Field(ge=0, le=15, description="Approximate seconds from the first audible sound of this reply")
    defaults=Path(__file__).resolve().parent/"skills/conversation/references/conversation-defaults.md"
    server=FastMCP("Runa",instructions=defaults.read_text(encoding="utf-8"))

    @server.tool()
    def list_animations() -> dict:
        """List gestures, movements and current pose. looking_up_from_code reports the rendered attention pose while the terminal stays visible."""
        return call_avatar("list")

    @server.tool()
    def play_expression(name:Literal["agree","pleased","amused","annoyed","sad","surprised","oh","ou","oops","startled","relaxed","wink_left","wink_right","smile","neutral","glance","hair"],
                        timing:Literal["now","next_voice"]="now") -> dict:
        """Start a Runa gesture now, or arm it for the next audible Codex phrase (12 second expiry)."""
        return call_avatar("gesture",name=name,timing=timing)

    @server.tool()
    def set_reply_face(name:Literal["neutral","smile","pleased","sad","annoyed","surprised","relaxed","closed","closed_left","closed_right","oh","ou","aa","ih","ee","happy","angry","smiling"],
                       thread_id:str|None=None) -> dict:
        """Select one face before speaking. It lasts through pauses until the message ends.
        Use neutral for conversation, smile for thanks, sad for mistakes or failures.
        Use oh for mild surprise with calm eyes, surprised for wide-eyed surprise.
        Smiling, happy, angry, closed, closed_left, closed_right and all five VRoid
        vowel shapes (aa, ih, ou, ee, oh) are selectable. No spoken cue or timer is needed."""
        return call_avatar("reply_face",name=name,thread_id=thread_id or os.environ.get("CODEX_THREAD_ID"))

    @server.tool()
    def express_reply(cues:list[EmotionalBeat], thread_id:str|None=None) -> dict:
        """For explicit gesture sequences only, direct 1–4 beats in increasing time order. Prefer set_reply_face for speech.
        This controls motion only. Pair amused with a brief voiced laugh in the reply, smile with a soft smile, pleased with full joy.
        Choose them from your intent. Use 0 for its opening, or delay the first beat for a neutral opening.
        Use ou only for an explicitly requested vowel. A single face at zero selects it for the message. Use oh for the voiced O vowel by itself, surprised for wide-eyed surprise, oops for sheepish mistakes, startled only for fright.
        Supply the current chat ID when available. New direction replaces any previous unplayed beats."""
        return call_avatar("reply",cues=[cue.model_dump() for cue in cues],
                           thread_id=thread_id or os.environ.get("CODEX_THREAD_ID"))

    @server.tool()
    def perform_movement(name:Literal["walk","jump","sit","dismount","peek","playful_exit","rest","dance","dance_swing"]) -> dict:
        """Request a desktop movement. The avatar checks the real ledge, floor and monitors."""
        return call_avatar("move",name=name)

    @server.tool()
    def preview_activity(name:Literal["research","code","computer","paint","inspect_image","think",
                                      "found","empty","success","failure","cancelled","unknown"],
                         alongside:list[Literal["think","research","paint","inspect_image"]]|None=None) -> dict:
        """Demonstrate a work scene. With code, alongside may include concurrent thought, research and image work."""
        return call_avatar("preview",name=name,alongside=alongside)

    @server.tool()
    def configure_conversation(enabled:bool) -> dict:
        """Persist the user's choice to enable or mute Runa's conversation gestures."""
        return call_avatar("configure",enabled=enabled)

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
