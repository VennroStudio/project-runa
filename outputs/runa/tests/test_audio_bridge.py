"""Regression cases for playback stream selection, scheduling and audio framing."""

from contextlib import contextmanager, closing
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bridge
from companion import Companion


class Playback(unittest.TestCase):
    def test_idle_waits_and_split_topology_event_triggers_scan(self):
        stop = threading.Event()
        chunks = iter([
            (.25, b"Event 'new' on sink-"),
            (.3, b"input #12\n"),
            (.4, b"Event 'new' on client #13\n"),
            (3., None),
            (8.4, None),
        ])
        now = 0
        closed = False

        def read(*_):
            nonlocal now
            now, chunk = next(chunks)
            return chunk

        @contextmanager
        def pipe(*args, **kwargs):
            nonlocal closed
            self.assertEqual(kwargs["env"]["LC_ALL"], "C")
            try:
                yield None
            finally:
                closed = True

        with patch.object(bridge, "pulse_pipe", pipe), patch.object(bridge, "read_ready", read), \
                patch.object(bridge.time, "monotonic", lambda: now):
            with closing(bridge.playback_changes(stop)) as changes:
                next(changes)
                self.assertEqual(now, 0)
                next(changes)
                self.assertEqual(now, .3)
                next(changes)
                self.assertEqual(now, 8.4)
        self.assertTrue(closed)

    def test_monitor_selection_tracks_sink_migration(self):
        inputs = [{"index": 9, "sink": 1}, {"index": 24, "sink": 2}]
        sinks = [{"index": 1, "monitor_source": "first"}, {"index": 2, "monitor_source": "second"}]
        with patch.object(bridge, "codex_stream", side_effect=lambda stream: stream["index"] == 9), \
                patch.object(bridge, "pulse_list", side_effect=lambda kind: inputs if kind == "sink-inputs" else sinks):
            self.assertEqual(bridge.playback_targets(), {(9, "first")})
            inputs[0]["sink"] = 2
            self.assertEqual(bridge.playback_targets(), {(9, "second")})
            inputs[0]["sink"] = 3
            self.assertEqual(bridge.playback_targets(), set())

    def test_monitor_preserves_samples_split_across_reads(self):
        vowel = Mock()
        vowel.detect.return_value = .7
        out = Mock()
        from contextlib import nullcontext
        with patch.object(bridge, "pulse_pipe", return_value=nullcontext()), \
                patch.object(bridge, "RoundedVowel", return_value=vowel), \
                patch.object(bridge, "read_ready", side_effect=(b"\x00", b"\x10\x00", b"\x10", b"")):
            bridge.meter(9, "source", threading.Event(), out)
        self.assertEqual([call.args[0] for call in vowel.detect.call_args_list], [b"\x00\x10"] * 2)
        self.assertEqual(out.call_count, 2)
        self.assertAlmostEqual(out.call_args.args[0], (.125 - .003) * 6.5)

    def test_unresponsive_pulse_process_is_killed_and_reaped(self):
        process = Mock()
        process.wait.side_effect = [subprocess.TimeoutExpired("parec", .5), 0]
        from contextlib import nullcontext
        with patch.object(bridge.subprocess, "Popen", return_value=nullcontext(process)):
            with bridge.pulse_pipe(["parec"]):
                pass
        process.terminate.assert_called_once()
        process.kill.assert_called_once()
        self.assertEqual(process.wait.call_count, 2)

    def test_gtk_only_queues_one_audio_callback_for_a_burst(self):
        app = Mock()
        app.audio_lock = threading.Lock()
        app.pending_audio = None
        app.stop = threading.Event()
        with patch("companion.GLib.idle_add") as queue:
            Companion.enqueue(app, "audio", .12, 0.)
            Companion.enqueue(app, "audio", .72, .6)
            queue.assert_called_once_with(app.flush_audio)
            Companion.flush_audio(app)
            app.js.assert_called_once_with("audio", .72, .6)
            Companion.enqueue(app, "audio", 0., 0.)
            self.assertEqual(queue.call_count, 2)
