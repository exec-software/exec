# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
"""Pinned Windows source inputs for the project scanner and package verifier."""

from contextlib import contextmanager, ExitStack
import ctypes
from ctypes import wintypes
import msvcrt
import os
from pathlib import Path
import re
import stat


_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_create = _kernel.CreateFileW
_create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
_create.restype = wintypes.HANDLE
_type = _kernel.GetFileType
_type.argtypes = (wintypes.HANDLE,)
_type.restype = wintypes.DWORD
_info = _kernel.GetFileInformationByHandleEx
_info.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
_info.restype = wintypes.BOOL
_close = _kernel.CloseHandle
_close.argtypes = (wintypes.HANDLE,)
_close.restype = wintypes.BOOL
_INVALID = wintypes.HANDLE(-1).value
_GENERIC_READ = 0x80000000
_SHARE_READ = 1
_OPEN_EXISTING = 3
_BACKUP_SEMANTICS = 0x02000000
_OPEN_REPARSE_POINT = 0x00200000
_FILE_TYPE_DISK = 1
_ATTRIBUTE_TAG_INFO = 9


def component(name):
    # Avoid DOS device names, alternate streams and ambiguous Win32 aliases.
    reserved = os.path.isreserved(name) if hasattr(os.path, "isreserved") else Path(name).is_reserved()
    if (not name or name.endswith((" ", ".")) or reserved
            or any(c in name for c in "\0:/\\")):
        raise ValueError("invalid Windows source path")


@contextmanager
def _pin(path, *, folder):
    # Open the entry itself. Deny delete sharing so the pinned prefix cannot
    # be renamed while descendant paths are resolved. Deny concurrent writes.
    handle = _create("\\\\?\\" + str(path), _GENERIC_READ, _SHARE_READ, None, _OPEN_EXISTING,
                     _BACKUP_SEMANTICS | _OPEN_REPARSE_POINT, None)
    if handle == _INVALID:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        # FILE_ATTRIBUTE_TAG_INFO consists of two DWORDs, attributes and tag.
        fields = (wintypes.DWORD * 2)()
        if not _info(handle, _ATTRIBUTE_TAG_INFO, fields, ctypes.sizeof(fields)):
            raise ctypes.WinError(ctypes.get_last_error())
        if (_type(handle) != _FILE_TYPE_DISK or fields[0] & (stat.FILE_ATTRIBUTE_REPARSE_POINT
                                                            | stat.FILE_ATTRIBUTE_DEVICE)
                or bool(fields[0] & stat.FILE_ATTRIBUTE_DIRECTORY) != folder):
            raise ValueError("expected an ordinary Windows source entry without reparse points")
        if folder:
            yield path
        else:
            fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
            handle = None  # The descriptor owns the handle now.
            try:
                yield fd
            finally:
                os.close(fd)
    finally:
        if handle is not None:
            _close(handle)


@contextmanager
def directory(path):
    """Hold the drive root and every directory open through the final read."""
    path = Path(path).absolute()
    if not re.fullmatch(r"[A-Za-z]:\\", path.anchor):
        raise ValueError("expected a drive-qualified Windows source path")
    with ExitStack() as pins:
        parent = pins.enter_context(_pin(Path(path.anchor), folder=True))
        for name in path.parts[1:]:
            parent = pins.enter_context(child(parent, name, folder=True))
        yield parent


def child(parent, name, *, folder=False):
    """Open one name beneath a directory already pinned by the caller."""
    component(name)
    return _pin(parent / name, folder=folder)


@contextmanager
def regular_file(path):
    """Borrow a binary descriptor with the parent chain pinned for its lifetime."""
    with directory(path.parent) as parent, child(parent, path.name) as fd:
        yield fd
