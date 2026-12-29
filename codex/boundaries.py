"""Volatile ordering barriers for control calls. This module can only veto.

The first observed event can be a cancellation, before any ticket exists.
Each running stdio server subscribes to opaque cancellation notices in its
own private FIFO. The OS keeps pipe contents in memory. If Codex starts a
menu's control server mid-turn, a live pre-turn listener must attest
to the submission and uninterrupted ordering. A ticket is still required.
"""
from collections import deque
from contextlib import contextmanager
import errno
import os
import re
import secrets
import select
import stat
import struct
import time

from capture import digest, valid

MAX_AGE = 120
_END, _RESET, _SUBMIT, _CHECK = range(4)
_RECORD = struct.Struct('!32s32sQB')
_recent = deque()
_reader = None
_overflow = 0


def _now():
    return time.time_ns() // 1_000_000


def _pipes(base):
    # Stable across per-tool temporary directories. No chat data in this directory.
    return base.parent / 'Library' / 'Caches' / 'Alog' / 'listeners'


def _trusted(folder):
    return (folder.is_dir() and not folder.is_symlink()
            and folder.stat().st_uid == os.getuid() and not folder.stat().st_mode & 0o077)


def _writers(folder, *, cleanup=False):
    """Connect only to live listeners. Only startup reaps dead endpoints."""
    for path in folder.iterdir():
        try:
            if not re.fullmatch('[a-f0-9]{32}', path.name) or not stat.S_ISFIFO(path.lstat().st_mode):
                continue
            fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        except OSError as exc:
            if exc.errno == errno.ENXIO and cleanup:
                path.unlink(missing_ok=True)
            if exc.errno in (errno.ENOENT, errno.ENXIO):
                continue
            raise
        try:
            if stat.S_ISFIFO(os.fstat(fd).st_mode):
                yield path, fd
        finally:
            os.close(fd)


def _subscribe(folder):
    # Publish only after opening, so another listener cannot reap this pipe.
    name = secrets.token_hex(16)
    staging = folder / ('.' + name)
    path = folder / name
    os.mkfifo(staging, 0o600)
    try:
        fd = os.open(staging, os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW)
        try:
            staging.rename(path)
            return fd, path, _now()
        except BaseException:
            os.close(fd)
            raise
    finally:
        staging.unlink(missing_ok=True)


@contextmanager
def listen(base):
    global _reader
    folder = _pipes(base)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not _trusted(folder):
        raise PermissionError('控制通道目录权限不符')
    for _ in _writers(folder, cleanup=True):
        pass
    _reader = _subscribe(folder)
    try:
        yield
    finally:
        fd, path, _ = _reader
        _reader = None
        path.unlink(missing_ok=True)
        os.close(fd)


def _remember(record):
    global _overflow
    if len(_recent) >= 4096:
        _overflow = max(_overflow, _recent.popleft()[2])
    _recent.append(record)


def _key(base, sid):
    return bytes.fromhex(digest(str(base), sid))


def observe(base, sid, turn, event):
    """An ordinary submission or session end supersedes all older turns."""
    mode = _END
    if event == 'command':
        mode = _SUBMIT
    elif event in ('UserPromptSubmit', 'SessionEnd') or not valid(turn):
        mode = _RESET
    record = (_key(base, sid), bytes.fromhex(digest(turn)) if valid(turn) else bytes(32),
              _now(), mode)
    _remember(record)
    folder = _pipes(base)
    if not _trusted(folder):
        return
    # Each notice fits in PIPE_BUF. No message text or command is transmitted.
    for path, fd in _writers(folder):
        try:
            os.write(fd, _RECORD.pack(*record))
        except BlockingIOError:
            # Invalidate the observation window. The reader will reopen it.
            path.unlink(missing_ok=True)
        except BrokenPipeError:
            pass


def _prune():
    cutoff = _now() - MAX_AGE * 1000
    while _recent and _recent[0][2] < cutoff:
        _recent.popleft()
    return cutoff


def _drain():
    global _reader
    fd,path,_ = _reader
    if not path.exists():
        _reader = _subscribe(path.parent)
        os.close(fd)
    while True:
        try:
            raw = os.read(_reader[0], _RECORD.size)
        except BlockingIOError:
            break
        if len(raw) != _RECORD.size:
            raise OSError('控制通道记录无效')
        notice = _RECORD.unpack(raw)
        if notice[3] == _CHECK:
            _answer(*notice[:3])
        else:
            _remember(notice)
    _prune()


def lines(stream):
    """Drain notices even while waiting for a new JSON-RPC request."""
    pending = b''
    fd = stream.fileno()
    while True:
        readable, _, _ = select.select([fd, _reader[0]], [], [], 30)
        _drain()
        if fd in readable:
            chunk = os.read(fd, 65536)
            if not chunk:
                if pending:
                    yield pending
                return
            *complete, pending = (pending + chunk).split(b'\n')
            yield from complete


def in_window(started):
    if started is None:
        return _reader is None
    return type(started) is int and 0 <= _now() - started <= MAX_AGE * 1000


def ready(started):
    return in_window(started) and (_reader is None or (started > _reader[2] and _reader[1].exists()))


def _vetoed(key, tag, started):
    cutoff = _prune()
    if _overflow >= cutoff and (started is None or started <= _overflow):
        return True
    for owner, previous, stamp, mode in reversed(_recent):
        if owner != key:
            continue
        if mode == _SUBMIT:
            # Only compare a different turn. Its clock must establish that it
            # began after this submission, even when that ticket is gone.
            if tag != previous and started is not None and started <= stamp:
                return True
        elif tag == previous or (mode == _RESET and (started is None or started <= stamp)):
            return True
    return False


def _reply_path(key, tag, started):
    # Private, transient rendezvous for exactly one ticket, under its command lock.
    return _reader[1].parent / ('.check-' + digest(key.hex(),tag.hex(),started))


def _answer(key, tag, started):
    if not ready(started) or _vetoed(key,tag,started):
        return
    if not any(owner == key and previous == tag and mode == _SUBMIT and stamp >= started
               for owner, previous, stamp, mode in reversed(_recent)):
        return
    try:
        fd = os.open(_reply_path(key,tag,started), os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        try:
            if stat.S_ISFIFO(os.fstat(fd).st_mode):
                os.write(fd, b'1')
        finally:
            os.close(fd)
    except OSError:
        # The requesting process may have already closed the one-use pipe.
        pass


def _witness(key, tag, started):
    path = _reply_path(key,tag,started)
    os.mkfifo(path,0o600)
    try:
        fd = os.open(path,os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW)
        try:
            for destination, peer in _writers(path.parent):
                if destination != _reader[1]:
                    try:
                        os.write(peer,_RECORD.pack(key,tag,started,_CHECK))
                    except (BlockingIOError,BrokenPipeError):
                        continue
            return bool(select.select([fd],[],[],.25)[0]) and os.read(fd,1)==b'1'
        finally:
            os.close(fd)
    finally:
        path.unlink(missing_ok=True)


def cancelled(base, sid, turn, started, *, allow_witness=False):
    if _reader:
        _drain()
    key, tag = _key(base, sid), bytes.fromhex(digest(turn))
    if _vetoed(key,tag,started):
        return True
    if ready(started):
        return False
    if not (allow_witness and _reader and in_window(started) and _reader[1].exists()):
        return True
    # A peer only covers the time before this process subscribed. Recheck local
    # vetoes after the handoff, including events arriving during the round trip.
    original = _reader
    if not _witness(key,tag,started):
        return True
    _drain()
    return _reader != original or not in_window(started) or _vetoed(key,tag,started)
