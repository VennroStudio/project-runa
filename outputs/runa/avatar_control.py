"""Serve call reminders over the local D-Bus without blocking GTK."""
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import sqlite3

from gi.repository import Gio, GLib

BUS = "local.vennro.RunaCodex"
INTERFACE = "local.vennro.Runa.Control"
PATH = "/local/vennro/Runa"
XML = f"""<node><interface name="{INTERFACE}"><method name="Call">
<arg name="request" type="s" direction="in"/><arg name="result" type="s" direction="out"/>
</method></interface></node>"""


class AvatarControl:
    def __init__(self,app):
        self.app=app
        self.worker=ThreadPoolExecutor(max_workers=1, thread_name_prefix="runa-reminders")
        self.connection=app.get_dbus_connection()
        self.interface=Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
        self.registration=self.connection.register_object(PATH,self.interface,self.call)

    def call(self,connection,sender,path,interface,method,args,invocation):
        future=self.worker.submit(self.handle,args.unpack()[0])
        future.add_done_callback(lambda completed: GLib.idle_add(self.respond,invocation,completed))

    def handle(self, payload):
        try:
            request=json.loads(payload)
            if not isinstance(request,dict):
                raise ValueError("Expected a JSON object")
            return self.command(request)
        except (ValueError,TypeError,KeyError,sqlite3.Error,OSError) as error:
            return {"ok":False,"reason":str(error)}

    @staticmethod
    def respond(invocation, completed):
        if completed.cancelled():
            result={"ok":False,"reason":"Runa is stopping"}
        else:
            try:
                result=completed.result()
            except Exception:
                logging.exception("Runa reminder request failed")
                result={"ok":False,"reason":"The reminder request failed"}
        invocation.return_value(GLib.Variant("(s)",(json.dumps(result,ensure_ascii=False),)))
        return GLib.SOURCE_REMOVE

    def close(self):
        self.connection.unregister_object(self.registration)
        self.worker.shutdown(wait=False, cancel_futures=True)

    def command(self,request):
        app=self.app
        op=request.get("op")
        if op=="schedule_voice_reminder":
            return app.reminders.schedule(request["thread_id"],request["delay_seconds"],request["text"])
        if op=="collect_voice_reminder":
            return app.reminders.collect(request["thread_id"],request["id"])
        if op=="cancel_voice_reminder":
            return app.reminders.cancel(request["thread_id"],request["id"])
        raise ValueError("Unknown avatar command")
