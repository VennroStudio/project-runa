"""Use Codex's call boundary index and resolve only the requested chat."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from voice_session import current_session


class CallBoundaries(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"CODEX_HOME": directory}))
        self.db = self.enterContext(closing(sqlite3.connect(Path(directory) / "thread_history_1.sqlite")))
        self.db.executescript("""
            CREATE TABLE thread_realtime_items (
                rollout_ordinal INTEGER PRIMARY KEY,
                thread_id TEXT,
                item_type TEXT,
                item_json TEXT
            );
            CREATE INDEX idx_boundary ON thread_realtime_items(thread_id, rollout_ordinal)
              WHERE item_type IN ('realtime_session_started', 'realtime_session_closed');
        """)

    def record(self, thread, kind, session):
        with self.db:
            self.db.execute(
                "INSERT INTO thread_realtime_items VALUES (NULL, ?, ?, ?)",
                (thread, kind, json.dumps({"realtime_session_id": session})),
            )

    def test_interleaved_and_superseded_sessions(self):
        self.record("one", "realtime_session_started", "first")
        self.record("one", "realtime_session_started", "second")
        self.record("two", "realtime_session_started", "third")
        self.record("one", "realtime_session_closed", "first")
        self.record("two", "realtime_session_closed", "third")
        self.assertEqual(current_session("one"), "second")
        self.assertIsNone(current_session("two"))
        self.record("one", "realtime_session_closed", "second")
        self.assertIsNone(current_session("one"))

    def test_never_reads_transcripts_other_chats_or_older_calls(self):
        self.record("one", "realtime_session_started", "test")
        with self.db:
            self.db.executemany("INSERT INTO thread_realtime_items VALUES (NULL, ?, ?, 'invalid json')", [
                ("one", "transcript_segment"), ("two", "realtime_session_started"),
            ])
        self.assertEqual(current_session("one"), "test")
        self.assertIsNone(current_session("missing"))
