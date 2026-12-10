"""Incremental and filesystem-level cases for Codex rollout ingestion."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
from queue import Queue
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from work_events import _Lifetimes
from work_rollouts import _RolloutReader, watch_rollouts


def record(kind, timestamp, **fields):
    return json.dumps(
        {"timestamp": datetime.fromtimestamp(timestamp, timezone.utc).isoformat(),
         "type": "response_item", "payload": {"type": kind, **fields}},
        separators=(",", ":"),
    ).encode() + b'\n'


class RolloutReader(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.file = self.root / 'rollout-test.jsonl'
        self.start = time.time() - 10
        self.events = Mock()
        self.reader = _RolloutReader(self.events, threading.Event(), since=self.start)

    def line(self, ident, age=1, **extra):
        return record('function_call', self.start + age, call_id=ident, **extra)

    def append(self, chunk):
        with self.file.open('ab') as stream:
            stream.write(chunk)
        self.reader.read(self.file)

    def test_incomplete_large_line_advances_and_preserves_a_bounded_tail(self):
        raw = self.line('image', extra='X' * 900, savedPath='/tmp/preview.png')
        with patch('work_rollouts._MAX_LINE', 256), patch('work_rollouts._TAIL_SIZE', 80):
            self.append(raw[:295])
            cursor = self.reader.cursors[self.file]
            self.assertEqual(cursor.offset, 295)
            self.assertEqual(len(cursor.head), 256)
            self.events.record.assert_not_called()
            self.append(raw[295:-1])
            self.assertEqual(cursor.offset, len(raw)-1)
            self.assertEqual(len(cursor.head), 256)
            self.assertEqual(len(cursor.tail), 80)
            self.events.record.assert_not_called()
            self.append(raw[-1:] + self.line('next'))
        self.assertEqual(self.events.record.call_args_list[0].args, (self.file, raw[:256], raw[-80:]))
        self.assertEqual(self.events.record.call_args_list[1].args, (self.file, self.line('next'), None))
        self.assertEqual(cursor.offset, self.file.stat().st_size)
        self.assertFalse(cursor.head)

    def test_atomic_replacement_larger_than_original_discards_old_offset(self):
        self.append(self.line('first'))
        changed = self.line('second', extra='X' * 2048)
        replacement = self.file.with_suffix('.tmp')
        replacement.write_bytes(changed)
        os.replace(replacement, self.file)
        self.reader.read(self.file)
        self.events.clear.assert_called_once_with(self.file)
        self.events.record.assert_called_with(self.file, changed, None)

    def test_truncation_resets_the_partial_line(self):
        self.append(self.line('old', extra='X' * 900)[:-1])
        latest = self.line('new')
        self.file.write_bytes(latest)
        self.reader.read(self.file)
        self.events.clear.assert_called_once_with(self.file)
        self.events.record.assert_called_once_with(self.file, latest, None)

    def test_startup_reads_recent_writes_and_ignores_historical_records(self):
        old, latest = self.line('old', -1), self.line('new', 1)
        self.file.write_bytes(old + latest)
        self.reader.read(self.file, initial=True)
        self.events.record.assert_called_once_with(self.file, latest, None)
        self.reader.read(self.file)
        self.events.record.assert_called_once()

    def test_startup_skips_the_contents_of_an_unchanged_historical_file(self):
        self.file.write_bytes(self.line('old', 1))
        os.utime(self.file, (self.start - 1, self.start - 1))
        self.reader.read(self.file, initial=True)
        self.events.record.assert_not_called()
        self.append(self.line('new'))
        self.events.record.assert_called_once_with(self.file, self.line('new'), None)

    def test_invalid_tool_arguments_leave_the_next_record_observable(self):
        processed = []
        self.reader = _RolloutReader(_Lifetimes(lambda *args: processed.append(args)),
                                     threading.Event(), since=self.start)
        malformed = self.line('invalid', name='exec_command', arguments='[]')
        valid = self.line('valid', name='view_image', arguments='{"path":"/tmp/test.png"}')
        self.append(malformed + valid)
        self.assertEqual(processed[0], ('inspect_image', 'rollout-test/valid/inspect_image', True, None))


class InotifyDirectory(unittest.TestCase):
    def test_moving_a_subtree_finishes_open_calls_and_tracks_the_new_path(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old = root / '2026'
            old.mkdir()
            log = old / 'rollout-test.jsonl'
            stop, registration = threading.Event(), threading.Event()
            received = Queue()
            add_watch = _RolloutReader.read

            def announced(reader, path, initial=False):
                result = add_watch(reader, path, initial)
                if initial:
                    registration.set()
                return result

            log.touch()
            events = _Lifetimes(lambda *args: received.put(args))
            watcher = threading.Thread(target=watch_rollouts, args=(root, stop, events), daemon=True)
            with patch.object(_RolloutReader, 'read', announced):
                watcher.start()
                try:
                    self.assertTrue(registration.wait(2))
                    with log.open('ab') as stream:
                        stream.write(record('function_call', time.time(), call_id='photo',
                                            name='view_image', arguments='{}'))
                    self.assertEqual(received.get(timeout=2),
                                     ('inspect_image', 'rollout-test/photo/inspect_image', True, None))
                    new = old.rename(root / 'moved')
                    self.assertEqual(received.get(timeout=2),
                                     ('inspect_image', 'rollout-test/photo/inspect_image', False, None))
                    with (new / 'rollout-fresh.jsonl').open('wb') as stream:
                        stream.write(record('function_call', time.time(), call_id='next',
                                            name='view_image', arguments='{}'))
                    self.assertEqual(received.get(timeout=2),
                                     ('inspect_image', 'rollout-fresh/next/inspect_image', True, None))
                finally:
                    stop.set()
                    watcher.join(2)
                    self.assertFalse(watcher.is_alive())
