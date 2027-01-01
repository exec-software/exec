# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Bounded local Home results. Neither commands, paths nor tool output are stored."""

from contextlib import contextmanager
import hashlib
import heapq
import json
import os
from pathlib import Path
import re
import stat
import time

if os.name != "nt":
    import fcntl


_LIMIT = 20
_FIELDS = {"action", "result", "revision", "clean", "stamp", "duration", "code", "findings"}
_ERRORS = (OSError, ValueError, TypeError, RuntimeError)
_STAMP_MAX = 253370764799999  # Keep one year of slack for local timezone conversion.
_LEGACY_MIN = 946684800000  # A managed CI receipt always postdates 2000-01-01 UTC.
_CI_NAME = re.compile(r"ci-(0|[1-9][0-9]{0,14})\.nildata")
_CI = re.compile(
    rb'schema is "execute\.audit\.v1"\nevent is "ci"\n'
    rb'project is "[a-z0-9][a-z0-9-]*"\n'
    rb'(?:version is "v[0-9][a-zA-Z0-9.+-]*"\n)?'
    rb'exitCode is (0|[1-9][0-9]{0,2})\nstamp is "([0-9]+)"\n?'
)


def _number(value, maximum):
    return type(value) is int and 0 <= value <= maximum


def _valid(event):
    if type(event) is not dict or event.keys() != _FIELDS:
        return False
    if not (type(event["action"]) is str and event["action"] in ("ci", "build", "check", "audit")
            and type(event["result"]) is str and event["result"] in ("passed", "failed", "incomplete")
            and type(event["revision"]) is str
            and re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})?", event["revision"])
            and type(event["clean"]) is bool and (not event["clean"] or event["revision"])
            and _number(event["stamp"], _STAMP_MAX)
            and _number(event["duration"], _STAMP_MAX)
            and _number(event["code"], 255)):
        return False
    passed = event["result"] == "passed"
    if passed != (event["code"] == 0):
        return False
    count = event["findings"]
    if event["action"] != "audit":
        return count is None
    if count is None:
        return event["result"] == "incomplete"
    return _number(count, 2147483647) and (event["result"] == "incomplete" or passed == (count == 0))


@contextmanager
def _directory(path, *, external=False, create=False, default_home=None):
    """Pin each component. Do not follow links or create private state inside Git."""
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("expected an absolute directory")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        current = Path("/")
        for part in path.parts[1:]:
            current /= part
            if create:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            if external:
                try:
                    os.stat(".git", dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    continue
                # Some desktops place an empty .git directory at HOME as a
                # discovery boundary. It contains no repository metadata.
                # Only recognize this at HOME on the default state path.
                if current == default_home:
                    marker = os.open(".git", flags, dir_fd=fd)
                    try:
                        with os.scandir(marker) as entries:
                            if os.fstat(marker).st_uid == os.geteuid() and next(entries, None) is None:
                                continue
                    finally:
                        os.close(marker)
                raise ValueError("history must stay outside Git")
        yield fd
    finally:
        os.close(fd)


def _read(fd, name, limit, *, private=False):
    if not stat.S_ISREG(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode):
        raise ValueError("not a regular file")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=fd), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            raise ValueError("invalid history file")
        if private and (info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o600):
            raise ValueError("history file must be private")
        data = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
        if len(data) != info.st_size or info.st_ctime_ns != after.st_ctime_ns:
            raise ValueError("history changed during read")
        return data


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate field")
    return obj


def _store(root, event=None):
    configured = Path(os.environ.get("XDG_STATE_HOME", ""))
    if not configured.is_absolute() and "HOME" in os.environ and not Path(os.environ["HOME"]).is_absolute():
        raise ValueError("invalid home directory")
    default_home = None if configured.is_absolute() else Path.home()
    state = default_home / ".local/state" if default_home else configured
    folder = state / "djinn/home"
    if folder.is_relative_to(root):
        raise ValueError("state inside checkout")
    name = hashlib.sha256(os.fsencode(root)).hexdigest() + ".json"
    with _directory(folder, external=True, create=event is not None, default_home=default_home) as fd:
        info = os.fstat(fd)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError("history directory must be private")
        fcntl.flock(fd, fcntl.LOCK_EX if event else fcntl.LOCK_SH)
        try:
            raw = _read(fd, name, 8192, private=True)
        except FileNotFoundError:
            events = []
        else:
            events = json.loads(raw.decode("ascii"), object_pairs_hook=_unique)
            if type(events) is not list or len(events) > _LIMIT or not all(map(_valid, events)):
                raise ValueError("invalid history")
        if event is None:
            return events
        events.insert(0, event)
        events.sort(key=lambda row: row["stamp"], reverse=True)
        data = json.dumps(events[:_LIMIT], separators=(",", ":")).encode("ascii")
        temporary = "." + os.urandom(16).hex()
        handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=fd)
        try:
            with os.fdopen(handle, "wb") as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, name, src_dir_fd=fd, dst_dir_fd=fd)
            os.fsync(fd)
        finally:
            try:
                os.unlink(temporary, dir_fd=fd)
            except FileNotFoundError:
                pass


def record(root: Path, event: dict) -> bool:
    """Save a completed invocation only. Legacy reads never populate the private file."""
    if os.name == "nt":
        return False
    try:
        if not _valid(event):
            return False
        with _directory(root):
            _store(root, event.copy())
        return True
    except _ERRORS:
        return False


def _legacy(root, runs):
    # A Home-managed CI invocation also emits its normal runtime receipt.
    # Match one receipt per run, newest first, within the observed invocation.
    captured = [run for run in runs if run["action"] == "ci"]
    folder = root / ".execute/djinn-runtime/audits"
    with _directory(folder) as fd, os.scandir(fd) as entries:
        stamps = (int(match[1]) for entry in entries if (match := _CI_NAME.fullmatch(entry.name)))
        now = time.time_ns() // 1000000
        plausible = (stamp for stamp in stamps if _LEGACY_MIN <= stamp <= now)
        for stamp in heapq.nlargest(2 * _LIMIT, plausible):
            try:
                raw = _read(fd, f"ci-{stamp}.nildata", 2048)
            except _ERRORS:
                continue
            match = _CI.fullmatch(raw)
            if not match or match[2] != str(stamp).encode("ascii") or int(match[1]) > 255:
                continue
            code = int(match[1])
            duplicate = next((run for run in captured if run["code"] == code
                              and run["stamp"] - run["duration"] <= stamp <= run["stamp"]), None)
            if duplicate:
                captured.remove(duplicate)
                continue
            yield dict(action="ci", result="failed" if code else "passed", revision="",
                       clean=False, stamp=stamp, duration=None, code=code, findings=None)


def history(root: Path) -> list[dict]:
    """Newest first. Legacy CI receipts do not attest to any Git revision."""
    # Do not store private run history without the owner-only file guarantees.
    if os.name == "nt":
        return []
    try:
        with _directory(root):
            runs = _store(root)
    except _ERRORS:
        runs = []
    try:
        runs.extend(_legacy(root, runs))
    except _ERRORS:
        pass
    return sorted(runs, key=lambda row: row["stamp"], reverse=True)[:_LIMIT]
