"""Timer persistence, call isolation, cancellation and speech routing."""
import asyncio
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import voice_reminders as v


class VoiceReminders(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root=Path(directory.name)
        env=patch.dict(os.environ, {"CODEX_HOME":directory.name,"XDG_RUNTIME_DIR":directory.name})
        env.start()
        self.addCleanup(env.stop)
        self.db=sqlite3.connect(self.root/"thread_history_1.sqlite")
        self.addCleanup(self.db.close)
        self.db.execute("""CREATE TABLE thread_realtime_items (
            rollout_ordinal INTEGER PRIMARY KEY,thread_id TEXT,item_type TEXT,item_json TEXT)""")
        self.record("started","first")
        self.path=self.root/"reminders.sqlite"
        self.timer=v.VoiceReminders(self.path)
    def record(self,kind,session):
        self.db.execute("INSERT INTO thread_realtime_items VALUES (NULL,?,?,?)",
                        ("here","realtime_session_"+kind,json.dumps(dict(realtime_session_id=session))))
        self.db.commit()

    def expire(self):
        with sqlite3.connect(self.path) as db:db.execute("UPDATE reminders SET due=0")

    async def test_persistent_delivery_only_once_and_only_when_due(self):
        ident=self.timer.schedule("here",60,"Пора проверить сборку.")["id"]
        self.assertEqual(self.timer.collect("here",ident)["state"],"waiting")
        self.expire()
        reopened=v.VoiceReminders(self.path)
        results=await asyncio.gather(*(asyncio.to_thread(reopened.collect,"here",ident) for _ in range(2)))
        self.assertCountEqual([r["state"] for r in results],["inactive","due"])
        self.assertEqual(next(r["text"] for r in results if r["state"]=="due"),"Пора проверить сборку.")

    async def test_ended_call_and_replacement_expire(self):
        ident=self.timer.schedule("here",1,"old")["id"]
        self.record("closed","first")
        with self.assertRaises(ValueError):self.timer.schedule("here",1,"closed")
        self.record("started","second")
        self.expire()
        self.assertEqual(self.timer.collect("here",ident)["state"],"inactive")

    async def test_cancel_is_scoped_to_chat(self):
        job=self.timer.schedule("here",1,"cancel")
        self.assertFalse(self.timer.cancel("different",job["id"])["ok"])
        self.assertTrue(self.timer.cancel("here",job["id"])["ok"])
        self.expire()
        self.assertEqual(self.timer.collect("here",job["id"])["state"],"inactive")
        with self.assertRaises(ValueError):self.timer.schedule("different",1,"wrong chat")

    async def test_unrepresentable_delay_is_rejected_before_writing(self):
        with self.assertRaisesRegex(ValueError, "Слишком большая"):
            self.timer.schedule("here", 10 ** 1000, "test")
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM reminders").fetchone()[0], 0)
