"""Read the active voice call for one chat from Codex's local history."""

from contextlib import closing
import os
from pathlib import Path
import sqlite3


def current_session(thread):
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser().resolve()
    history = (home / "thread_history_1.sqlite").as_uri()
    with closing(sqlite3.connect(history + "?mode=ro", uri=True, timeout=.2)) as db:
        events = db.execute("""
            SELECT item_type, json_extract(item_json, '$.realtime_session_id')
            FROM thread_realtime_items
            WHERE thread_id = ?
              AND item_type IN ('realtime_session_started', 'realtime_session_closed')
            ORDER BY rollout_ordinal DESC
        """, (thread,))
        closed = set()
        for kind, session in events:
            if kind == "realtime_session_started":
                # Starting a new call supersedes any older call in the chat.
                return session if session not in closed else None
            closed.add(session)
    return None
