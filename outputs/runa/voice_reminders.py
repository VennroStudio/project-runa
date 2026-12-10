"""One-shot timers owned by Runa and collected by the plugin during the same call."""
from contextlib import closing
from pathlib import Path
import sqlite3
import time
import uuid

from voice_session import current_session


class VoiceReminders:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS reminders
                (id TEXT PRIMARY KEY, thread TEXT, session TEXT, due REAL, text TEXT)""")

    def connect(self):
        return sqlite3.connect(self.path,timeout=2)

    def schedule(self, thread, seconds, text):
        if not isinstance(thread,str) or not thread or type(seconds) is not int or seconds < 1:
            raise ValueError("Укажи текущий чат и задержку в секундах.")
        if not isinstance(text,str) or not text.strip() or len(text)>2000:
            raise ValueError("Укажи текст напоминания длиной до 2000 символов.")
        session = current_session(thread)
        if not session:
            raise ValueError("В этом чате сейчас нет активного голосового сеанса.")
        ident = uuid.uuid4().hex[:12]
        due = time.time() + seconds
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM reminders WHERE thread=? AND session IS NOT ?", (thread,session))
            db.execute("INSERT INTO reminders VALUES (?,?,?,?,?)",(ident,thread,session,due,text.strip()))
        return {"ok":True,"id":ident,"due":due}

    def cancel(self, thread, ident):
        with closing(self.connect()) as db, db:
            count = db.execute("DELETE FROM reminders WHERE thread=? AND id=?",(thread,ident)).rowcount
        return {"ok":bool(count),"cancelled":bool(count)}

    def collect(self, thread, ident):
        """Return a due reminder to its waiting voice turn exactly once."""
        session = current_session(thread)
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM reminders WHERE thread=? AND session IS NOT ?", (thread,session))
            row = db.execute("DELETE FROM reminders WHERE thread=? AND id=? AND session=? AND due<=? RETURNING text",
                             (thread,ident,session,time.time())).fetchone()
            if row:
                return {"ok":True,"state":"due","text":row[0]}
            pending = db.execute("SELECT due FROM reminders WHERE thread=? AND id=?", (thread,ident)).fetchone()
        if pending:
            return {"ok":True,"state":"waiting","due":pending[0]}
        return {"ok":True,"state":"inactive"}
