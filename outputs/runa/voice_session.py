"""Read Codex call boundaries without reading messages or relying on audio levels."""

from contextlib import closing
import os
import sqlite3
from pathlib import Path


def active_sessions(db):
    sessions = {}
    events = db.execute("""
        SELECT thread_id,item_type,json_extract(item_json,'$.realtime_session_id')
        FROM thread_realtime_items
        WHERE item_type IN ('realtime_session_started','realtime_session_closed')
        ORDER BY thread_id,rollout_ordinal
    """)
    for thread, kind, session in events:
        if kind == "realtime_session_started":
            sessions[thread] = session
        elif thread in sessions and sessions[thread] == session:
            del sessions[thread]
    return sessions


def voice_active(db):
    return bool(active_sessions(db))


def current_session(thread):
    path = history_path()
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=.2)
    try:
        return active_sessions(db).get(thread)
    finally:
        db.close()


def history_path():
    return Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser().resolve() / "thread_history_1.sqlite"


def follow_voice_session(stop, changed):
    path = history_path()
    previous = None
    while not stop.is_set():
        db = None
        try:
            db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=.2)
            version = None
            while not stop.is_set():
                current = db.execute("PRAGMA data_version").fetchone()[0]
                if current != version:
                    active = voice_active(db)
                    if active != previous:
                        changed(active)
                        previous = active
                    version = current
                stop.wait(.35)
        except sqlite3.Error:
            stop.wait(1)
        finally:
            if db is not None:
                db.close()


def reply_boundaries(db, after, through):
    # Only role and call boundaries are needed. Never fetch the words.
    return db.execute("""
        SELECT thread_id,created_at_ms,
               CASE WHEN item_type='realtime_session_closed' THEN 'closed'
                    ELSE json_extract(item_json,'$.role') END
        FROM thread_realtime_items
        WHERE rowid>? AND rowid<=? AND
          (item_type='realtime_session_closed' OR
           (item_type='transcript_segment' AND json_extract(item_json,'$.role') IN ('user','assistant')))
        ORDER BY rowid
    """, (after, through))


def follow_reply_boundaries(stop, interrupt):
    """Report completed messages and closed calls in their original order."""
    cursor=None
    while not stop.is_set():
        try:
            with closing(sqlite3.connect(history_path().as_uri()+"?mode=ro",uri=True,timeout=.2)) as db:
                while not stop.is_set():
                    high=db.execute("SELECT coalesce(max(rowid),0) FROM thread_realtime_items").fetchone()[0]
                    if cursor is not None and high>cursor:
                        for thread,stamp,role in reply_boundaries(db,cursor,high):
                            interrupt(thread,stamp/1000,role)
                    cursor=high
                    stop.wait(.15)
        except sqlite3.Error:
            stop.wait(1)
