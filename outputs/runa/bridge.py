"""Follow Codex playback levels without recording audio."""

import array
from contextlib import closing, contextmanager
import json
import math
import os
from pathlib import Path
import select
import subprocess
import threading
import time

from rounded_vowel import RoundedVowel

ROOT = Path(__file__).resolve().parent
PACTL = ROOT / "bin/pactl"
PULSE_EVENTS = (b" on sink-input #", b" on sink #", b" on server #")


def pulse_list(kind):
    result = subprocess.run(
        [PACTL, "-f", "json", "list", kind], capture_output=True, timeout=2, check=True
    )
    return json.loads(result.stdout)


@contextmanager
def pulse_pipe(command, **options):
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **options) as process:
        try:
            yield process.stdout
        finally:
            process.terminate()
            try:
                process.wait(timeout=.5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def read_ready(pipe, size):
    if select.select([pipe], [], [], .2)[0]:
        return os.read(pipe.fileno(), size)
    return None


def playback_changes(stop, rescan=None):
    """Scan on Pulse topology changes, with a slow reconciliation as a backstop."""
    while not stop.is_set():
        try:
            with pulse_pipe([PACTL, "subscribe"], env={**os.environ, "LC_ALL": "C"}) as pipe:
                yield
                # Scan again after the asynchronous subscription has connected.
                deadline = time.monotonic() + .65
                pending = b""
                while not stop.is_set():
                    data = read_ready(pipe, 4096)
                    if data == b"":
                        break
                    if data:
                        *events, pending = (pending + data).split(b"\n")
                        if any(kind in event for event in events for kind in PULSE_EVENTS):
                            deadline = 0
                    now = time.monotonic()
                    if rescan is not None and rescan.is_set():
                        rescan.clear()
                        deadline = min(deadline, now + .65)
                    if now >= deadline:
                        yield
                        deadline = time.monotonic() + 8
        except OSError:
            yield
        stop.wait(.65)


def codex_stream(stream):
    props = stream.get("properties", {})
    pid = str(props.get("application.process.id", ""))
    if not pid.isdecimal():
        return False
    try:
        exe = Path(f"/proc/{pid}/exe").resolve(strict=True)
    except OSError:
        return False
    return exe.name.lower() in {"chatgpt", "codex"} and str(exe).startswith("/usr/lib/chatgpt/")


def playback_targets():
    streams = [stream for stream in pulse_list("sink-inputs") if codex_stream(stream)]
    if not streams:
        return set()
    monitors = {sink["index"]: sink.get("monitor_source") for sink in pulse_list("sinks")}
    return {(stream["index"], monitors[stream["sink"]]) for stream in streams
            if monitors.get(stream["sink"])}


def meter(index, monitor, cancelled, on_level):
    try:
        vowel = RoundedVowel()
    except (ImportError, OSError, ValueError, RuntimeError) as error:
        print("Vowel analysis unavailable:", error, flush=True)
        vowel = None
    # Monitor this playback stream only.
    command = [ROOT / "bin/parec", f"--monitor-stream={index}", f"--device={monitor}",
               "--raw", "--format=s16le", "--channels=1", "--rate=16000", "--latency-msec=40"]
    with pulse_pipe(command) as pipe:
        unfinished = b""
        while not cancelled.is_set():
            data = read_ready(pipe, 1600)
            if data is None:
                continue
            if not data:
                break
            pcm = unfinished + data
            end = len(pcm) & ~1
            unfinished = pcm[end:]
            if not end:
                continue
            pcm = pcm[:end]
            samples = array.array("h", pcm)
            rms = math.sqrt(sum(v * v for v in samples) / len(samples)) / 32768
            rounded = 0.
            if vowel is not None:
                try:
                    rounded = vowel.detect(pcm)
                except (ValueError, RuntimeError, ArithmeticError) as error:
                    print("Vowel analysis stopped:", error, flush=True)
                    vowel = None
            if not cancelled.is_set():
                on_level(min(1., max(0., (rms - .003) * 6.5)), rounded)


def follow_audio(stop, send):
    active = {}
    levels = {}
    lock = threading.Lock()
    rescan = threading.Event()

    def sample(key, level, rounded):
        with lock:
            now = time.monotonic()
            levels[key] = (now, level, rounded)
            value, shape = max(((v, u) for t, v, u in levels.values() if now - t < .15), default=(0., 0.))
            send("audio", value, shape)

    def retire(key):
        cancel, worker = active.pop(key)
        cancel.set()
        worker.join(timeout=1)
        with lock:
            levels.pop(key, None)

    def monitor(key, cancel):
        try:
            meter(*key, cancel, lambda value, shape: sample(key, value, shape))
        except OSError as error:
            print("Pulse monitor unavailable:", error, flush=True)
        finally:
            if not cancel.is_set():
                rescan.set()

    try:
        with closing(playback_changes(stop, rescan)) as changes:
            for _ in changes:
                try:
                    targets = playback_targets()
                except (OSError, ValueError, subprocess.SubprocessError):
                    continue
                for key, (_, worker) in list(active.items()):
                    if key not in targets or not worker.is_alive():
                        retire(key)
                for key in targets - active.keys():
                    cancel = threading.Event()
                    worker = threading.Thread(target=monitor, args=(key, cancel), daemon=True)
                    active[key] = (cancel, worker)
                    worker.start()
    finally:
        for key in list(active):
            retire(key)
