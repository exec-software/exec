# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
"""Deliver one opaque value to an operator-approved Linux operation.

A dedicated native handler embeds the NUL-terminated string DJINN_VAULT_CONSUMER_V1
in a loadable segment. A string appended to an existing program does not qualify.
That declaration distinguishes the stdin-only contract from an ordinary utility.
The operator reviews the program and its dependencies. The marker is not a sandbox.
Approval pins the exact executable bytes. The handler must read stdin through EOF,
finish in the foreground and signal success with exit status zero.
"""

from contextlib import contextmanager, suppress
import fcntl
import hashlib
import math
import mmap
import os
from pathlib import Path
import resource
import select
import signal
import stat
import struct
import subprocess
import sys
import time

from vm_inputs import outside_checkout


_MARKER = b"DJINN_VAULT_CONSUMER_V1\0"
_SYSTEM = ("/usr/bin", "/usr/local/bin", "/usr/libexec", "/usr/local/libexec", "/opt")
_LIMIT = 64 * 1024 * 1024
_SEALS = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL


def _require(condition):
    if not condition:
        raise ValueError("expected a dedicated vault consumer in a trusted location")


def _handler(data):
    """Check the native ELF entry point and locate the declaration in the loaded image."""
    with open("/proc/self/exe", "rb") as host:
        native = host.read(20)
    _require(data[:7] == native[:7] and data[18:20] == native[18:20]
             and int.from_bytes(data[16:18], sys.byteorder) in (2, 3))
    wide = native[4] == 2
    layout = struct.Struct("=IIQQQQQQ" if wide else "=IIIIIIII")
    entry, table = struct.unpack_from("=QQ" if wide else "=II", data, 24)
    width, count = struct.unpack_from("=HH", data, 54 if wide else 42)
    _require(entry and width == layout.size and 0 < count <= 1024
             and table + count * width <= len(data))
    runnable = marked = False
    mapped = 0
    for index in range(count):
        segment = layout.unpack_from(data, table + index * width)
        if segment[0] != 1:  # PT_LOAD
            continue
        if wide:
            _, flags, offset, address, _, length, _, _ = segment
        else:
            _, offset, address, _, length, _, flags, _ = segment
        mapped += length
        _require(offset + length <= len(data) and mapped <= 2 * len(data))
        if flags & 1 and address <= entry < address + length:
            runnable = True
        if not marked and data.find(_MARKER, offset, offset + length) >= 0:
            marked = True
    _require(runnable and marked)


def _source(path, project):
    """Pin each ancestor and refuse even intermediate links and writable shared locations."""
    _require(sys.platform == "linux" and path.anchor == "/" and ".." not in path.parts
             and project.is_absolute() and project.resolve(strict=True) == project
             and project.is_dir() and not path.is_relative_to(project))
    uid = os.geteuid()
    system = any(path.is_relative_to(root) for root in _SYSTEM)
    owner = 0 if system else uid
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_PATH
    directory = os.open("/", flags)
    try:
        current = Path("/")
        for part in path.parent.parts[1:]:
            current /= part
            child = os.open(part, flags, dir_fd=directory)
            os.close(directory)
            directory = child
            info = os.fstat(directory)
            sticky = (current in (Path("/tmp"), Path("/var/tmp")) and info.st_uid == 0
                      and info.st_mode & stat.S_ISVTX)
            _require(info.st_uid in (0, owner) and (sticky or not info.st_mode & 0o022))
            try:
                forge = os.open(".exec", flags, dir_fd=directory)
            except FileNotFoundError:
                continue
            try:
                os.stat("refs", dir_fd=forge, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                _require(False)
            finally:
                os.close(forge)
        parent = os.fstat(directory)
        _require(parent.st_uid == owner
                 and (system or stat.S_IMODE(parent.st_mode) in (0o500, 0o700)))
        _require(outside_checkout(path.parent))
        fd = os.open(path.name, os.O_PATH | os.O_NOFOLLOW, dir_fd=directory)
        try:
            info = os.fstat(fd)
            link = f"/proc/self/fd/{fd}"
            _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == owner
                     and not info.st_mode & 0o6022 and os.access(link, os.X_OK, effective_ids=True)
                     and 64 <= info.st_size <= _LIMIT)
            return open(link, "rb", buffering=0), info
        finally:
            os.close(fd)
    finally:
        os.close(directory)


@contextmanager
def _snapshot(path, project):
    """Seal an anonymous copy of the program before identifying or executing it."""
    source, before = _source(path, project)
    with source:
        flags = os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING | getattr(os, "MFD_EXEC", 0)
        with os.fdopen(os.memfd_create("djinn-consumer", flags), "wb") as image:
            remaining = before.st_size
            while remaining:
                block = source.read(min(remaining, 1024 * 1024))
                _require(block)
                image.write(block)
                remaining -= len(block)
            image.flush()
            _require(os.fstat(source.fileno()).st_ctime_ns == before.st_ctime_ns)
            fd = image.fileno()
            os.fchmod(fd, 0o500)
            fcntl.fcntl(fd, fcntl.F_ADD_SEALS, _SEALS)
            with mmap.mmap(fd, 0, access=mmap.ACCESS_READ) as data:
                _handler(data)
                digest = hashlib.sha256(data).hexdigest()
            yield fd, digest


def prepare(path: Path, project: Path) -> str:
    """Return the handler digest for the operator's approval display."""
    try:
        with _snapshot(path, project) as (_, digest):
            return digest
    except (OSError, ValueError, RuntimeError, AttributeError, TypeError):
        raise ValueError("vault consumer is unavailable or untrusted") from None


def _deliver(child, reader, writer, payload, deadline):
    # Keep the reader until exit. A successful early exit with unread input is a failure.
    with os.fdopen(os.pidfd_open(child.pid), "rb", buffering=0) as exited:
        watch = select.poll()
        watch.register(exited, select.POLLIN)
        os.set_blocking(writer.fileno(), False)
        watch.register(writer, select.POLLOUT)
        pending = memoryview(payload)
        while (left := deadline - time.monotonic()) > 0:
            for fd, events in watch.poll(math.ceil(left * 1000)):
                if fd == exited.fileno():
                    return not pending and not reader.read(1)
                if events != select.POLLOUT:
                    return False
                pending = pending[os.write(fd, pending[:select.PIPE_BUF]):]
                if not pending:
                    watch.unregister(writer)
                    writer.close()
    return False


def _invoke(fd, payload, deadline):
    # The broker is single-threaded. Set the hard core limit before exec and keep
    # the snapshot descriptor open only until the kernel loads the program.
    def restrict():
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        os.set_inheritable(fd, False)

    read_fd, write_fd = os.pipe()
    with os.fdopen(read_fd, "rb", buffering=0) as reader, os.fdopen(write_fd, "wb") as writer:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        child = subprocess.Popen(
            ["djinn-vault-consumer"], executable=f"/proc/self/fd/{fd}", pass_fds=(fd,),
            stdin=reader, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            cwd="/", env={}, start_new_session=True, preexec_fn=restrict, umask=0o077,
        )
        try:
            delivered = _deliver(child, reader, writer, payload,
                                 deadline - min(0.1, remaining / 10))
        finally:
            # The leader has not been reaped, so its process group cannot have been reused.
            with suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
            code = child.wait(timeout=max(0, deadline - time.monotonic()))
        return delivered and code == 0


def invoke(path: Path, project: Path, expected: str, payload: bytes, timeout: float) -> bool:
    """Revalidate approval and return only a completion bit. No child text reaches the caller."""
    if (type(payload) is not bytes or not 0 < len(payload) <= 1048576
            or type(timeout) not in (int, float) or not 0 < timeout <= 30):
        raise ValueError("invalid vault consumer input or deadline")
    deadline = time.monotonic() + timeout
    try:
        with _snapshot(path, project) as (fd, digest):
            if type(expected) is not str or digest != expected:
                raise ValueError
            return _invoke(fd, payload, deadline)
    except (OSError, ValueError, RuntimeError, AttributeError, TypeError,
            subprocess.SubprocessError):
        raise ValueError("vault consumer changed or unavailable") from None
