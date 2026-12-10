"""Call boundaries are independent of speech, transcript, and overlapping chats."""
import json
import os
from pathlib import Path
from queue import Queue
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from voice_session import follow_voice_session,voice_active,reply_boundaries


class CallBoundaries(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        home=patch.dict(os.environ, {"CODEX_HOME":directory.name})
        home.start()
        self.addCleanup(home.stop)
        self.db=sqlite3.connect(Path(directory.name)/"thread_history_1.sqlite")
        self.addCleanup(self.db.close)
        self.db.execute("""CREATE TABLE thread_realtime_items (
            rollout_ordinal INTEGER PRIMARY KEY,thread_id TEXT,item_type TEXT,item_json TEXT)""")

    def record(self,thread,kind,session):
        self.db.execute("INSERT INTO thread_realtime_items VALUES (NULL,?,?,?)",
                        (thread,kind,json.dumps({"realtime_session_id":session})))
        self.db.commit()

    def test_reply_boundaries_include_role_and_call_closure(self):
        self.db.execute("ALTER TABLE thread_realtime_items ADD COLUMN created_at_ms INTEGER")
        for thread,kind,role,stamp in [('old','transcript_segment','user',10),
                   ('one','transcript_segment','assistant',11),('one','transcript_segment','user',12),
                   ('two','realtime_session_closed',None,13),('two','realtime_session_started',None,14)]:
            self.db.execute("INSERT INTO thread_realtime_items VALUES (NULL,?,?,?,?)",
                            (thread,kind,json.dumps({'role':role}),stamp))
        self.assertEqual(list(reply_boundaries(self.db,1,5)),[('one',11,'assistant'),('one',12,'user'),('two',13,'closed')])

    def test_interleaved_and_superseded_sessions(self):
        for thread,kind,session,expected in [
            ('one','started','first',True),('one','started','second',True),
            ('two','started','third',True),('one','closed','first',True),
            ('two','closed','third',True),('one','closed','second',False)
        ]:
            self.record(thread,'realtime_session_'+kind,session)
            self.assertEqual(voice_active(self.db),expected)

    def test_observer_attaches_midcall_and_ignores_intermediate_utterances(self):
        self.record('one','realtime_session_started','first')
        changes=Queue()
        stop=threading.Event()
        thread=threading.Thread(target=follow_voice_session,args=(stop,changes.put))
        thread.start()
        try:
            self.assertIs(changes.get(timeout=3),True)
            self.record('one','realtime_transcript','first')
            self.record('one','realtime_session_closed','first')
            self.assertIs(changes.get(timeout=3),False)
            self.record('one','realtime_session_started','second')
            self.assertIs(changes.get(timeout=3),True)
        finally:
            stop.set()
            thread.join(3)
            self.assertFalse(thread.is_alive())
