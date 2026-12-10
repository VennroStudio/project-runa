"""Follow live JSONL records without replaying Codex session history."""

import ctypes
from dataclasses import dataclass, field
from datetime import datetime
import os
import re
import select
import struct
import time


_CALL_TYPE = re.compile(rb'^\{"timestamp":"[^"]+",(?:"ordinal":\d+,)?"type":"(response_item|event_msg)","payload":\{"type":"([^"]+)"')
_MAX_LINE = 2_100_000


# Linux inotify only reports file paths. Subscribe once to the session date
# directories. Idle chats cost no per-chat polling and historical contents are
# skipped. Files held open by Codex may live in a previous day's directory.
_EVENT = struct.Struct('iIII')
_MOVED_FROM, _MOVED_TO, _CREATE, _DELETE = 0x40, 0x80, 0x100, 0x200
_DELETE_SELF, _MOVE_SELF, _OVERFLOW, _IGNORED = 0x400, 0x800, 0x4000, 0x8000
_WATCH = 0x2 | 0x8 | _MOVED_FROM | _MOVED_TO | _CREATE | _DELETE | _DELETE_SELF | _MOVE_SELF
_IN_DIR = 0x40000000
_TAIL_SIZE = 65536


@dataclass(slots=True)
class _RolloutCursor:
    identity: tuple[int, int]
    offset: int = 0
    head: bytearray = field(default_factory=bytearray)
    tail: bytes = b''


class _RolloutReader:
    """Keep a byte offset and bounded prefix/suffix for incomplete JSONL records."""

    def __init__(self, events, stop, since=None):
        self.events = events
        self.stop = stop
        self.since = time.time() if since is None else since
        self.cursors = {}

    def forget(self, path):
        if self.cursors.pop(path, None) is not None:
            self.events.clear(path)

    def read(self, path, initial=False):
        try:
            if initial:
                status = path.stat()
                if status.st_mtime < self.since:
                    self.cursors[path] = _RolloutCursor((status.st_dev, status.st_ino), status.st_size)
                    return
            with path.open('rb') as stream:
                status = os.fstat(stream.fileno())
                identity = status.st_dev, status.st_ino
                cursor = self.cursors.get(path)
                if cursor and (cursor.identity != identity or cursor.offset > status.st_size):
                    self.forget(path)
                    cursor = None
                if cursor is None:
                    cursor = self.cursors[path] = _RolloutCursor(identity)
                stream.seek(cursor.offset)
                while not self.stop.is_set() and (chunk := stream.readline(_MAX_LINE)):
                    cursor.offset = stream.tell()
                    remaining = _MAX_LINE - len(cursor.head)
                    cursor.head.extend(chunk[:remaining])
                    if len(chunk) > remaining:
                        prior = cursor.tail or cursor.head[-_TAIL_SIZE:]
                        excess = chunk[max(remaining, len(chunk) - _TAIL_SIZE):]
                        cursor.tail = bytes((prior + excess)[-_TAIL_SIZE:])
                    if not chunk.endswith(b'\n'):
                        continue
                    line, tail = bytes(cursor.head), cursor.tail or None
                    cursor.head.clear()
                    cursor.tail = b''
                    self.record(path, line, tail)
        except FileNotFoundError:
            self.forget(path)

    def record(self, path, line, tail):
        if not _CALL_TYPE.match(line[:160]):
            return
        try:
            stamp = datetime.fromisoformat(line[14:line.index(b'"', 14)].decode()).timestamp()
            if stamp >= self.since:
                self.events.record(path, line, tail)
        except (ValueError, KeyError, TypeError, RecursionError):
            # A malformed or incompatible record must not block later events.
            return


def watch_rollouts(root, stop, events):
    libc = ctypes.CDLL(None, use_errno=True)
    dirs = {}
    reader = _RolloutReader(events, stop)
    moves = {}

    def open_watcher():
        fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if fd < 0:
            raise OSError(ctypes.get_errno(), 'inotify_init1')
        return fd

    def register(directory, initial, seen=None):
        wd = libc.inotify_add_watch(fd, os.fsencode(directory), _WATCH)
        if wd < 0:
            return
        dirs[wd] = directory
        try:
            for path in directory.iterdir():
                if path.is_dir() and not path.is_symlink():
                    register(path, initial, seen)
                elif path.match('rollout-*.jsonl'):
                    if seen is not None:
                        seen.add(path)
                    reader.read(path, initial)
        except FileNotFoundError:
            return

    def forget_directory(directory):
        for wd, path in list(dirs.items()):
            if path.is_relative_to(directory):
                dirs.pop(wd)
                libc.inotify_rm_watch(fd, wd)
        previous = {path.relative_to(directory): cursor for path, cursor in reader.cursors.items()
                    if path.is_relative_to(directory)}
        for path in previous:
            reader.forget(directory / path)
        return previous

    fd = open_watcher()
    try:
        register(root, True)
        if not dirs:
            raise OSError('Missing Codex sessions directory')
        while not stop.is_set():
            now = time.monotonic()
            moves = {cookie: pair for cookie, pair in moves.items() if now - pair[0] < 2}
            events.expire(now)
            if not select.select([fd], [], [], .25)[0]:
                continue
            buf = os.read(fd, 65536)
            at = 0
            changed = set()
            while at < len(buf):
                wd, mask, cookie, length = _EVENT.unpack_from(buf, at)
                at += _EVENT.size
                name = os.fsdecode(buf[at:at + length].split(b'\0', 1)[0])
                at += length
                if mask & _OVERFLOW:
                    old_fd, fd = fd, None
                    os.close(old_fd)
                    fd = open_watcher()
                    dirs.clear()
                    moves.clear()
                    seen = set()
                    register(root, False, seen)
                    if not dirs:
                        raise OSError('Missing Codex sessions directory')
                    for missing in reader.cursors.keys() - seen:
                        reader.forget(missing)
                    # The rescan catches up by inode and offset. Subsequent
                    # events on the old descriptor can refer to obsolete paths.
                    changed.clear()
                    break
                parent = dirs.get(wd)
                if parent is None:
                    continue
                if mask & (_IGNORED | _DELETE_SELF | _MOVE_SELF):
                    if parent == root:
                        raise OSError('Codex sessions directory moved or removed')
                    forget_directory(parent)
                    continue
                path = parent / name
                if mask & _IN_DIR:
                    if mask & (_DELETE | _MOVED_FROM):
                        previous = forget_directory(path)
                        if cookie and previous:
                            moves[cookie] = now, previous
                    elif mask & (_MOVED_TO | _CREATE) and path.is_dir() and not path.is_symlink():
                        move = moves.pop(cookie, None)
                        if move:
                            for relative, cursor in move[1].items():
                                reader.cursors.setdefault(path / relative, cursor)
                        register(path, False)
                elif path.match('rollout-*.jsonl'):
                    if mask & (_DELETE | _MOVED_FROM):
                        changed.discard(path)
                        reader.forget(path)
                    else:
                        changed.add(path)
            for path in changed:
                reader.read(path)
    finally:
        if fd is not None:
            os.close(fd)
        events.clear()
