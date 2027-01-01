# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
"""Keep a single encrypted catalogue and its separate, passphrase-wrapped unlock key."""

from contextlib import contextmanager, ExitStack
import fcntl
import os
from pathlib import Path
import re
import stat
import struct

from cryptography.exceptions import InvalidTag, UnsupportedAlgorithm
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

from notes import Refused, directory_fd, read_file, wrapping_cipher, write_new
from vm_inputs import outside_checkout


RECORDS = "records.djn"
MAX_VALUE = 1024**2
_MAX_TOTAL = 8 * MAX_VALUE
_MAX_TAGS = 64
_KEY_MAGIC = b"DJINNBK1"
_DATA_MAGIC = b"DJINNBR1"
_KEY_HEADER = struct.Struct(">8s16s12s")
_DATA_HEADER = struct.Struct(">8s12s")
_ROW = struct.Struct(">BI")
_KEY_SIZE = _KEY_HEADER.size + 32 + 16
_FILE_LIMIT = _DATA_HEADER.size + _MAX_TOTAL + _MAX_TAGS * (_ROW.size + 40) + 16


def valid_tag(tag: str) -> bool:
    return isinstance(tag, str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", tag) is not None


@contextmanager
def _diagnostics():
    """Keep private filenames, decrypted data and library errors out of diagnostics."""
    try:
        yield
    except OSError:
        raise OSError("cannot access private vault files") from None
    except (Refused, InvalidTag, UnsupportedAlgorithm, ValueError, struct.error, MemoryError):
        raise ValueError("invalid vault settings, unlock key, passphrase or records") from None


def _outside(path):
    if not outside_checkout(path):
        raise ValueError
    for parent in (path, *path.parents):
        if os.path.lexists(parent / ".execute") or any(parent.glob("djinn.*.nildata")):
            raise ValueError
        marker = parent / ".exec"
        try:
            if not stat.S_ISDIR(marker.lstat().st_mode) or "refs" in os.listdir(marker):
                raise ValueError
        except FileNotFoundError:
            continue


def _private_dir(stack, path, *, create=False):
    create_from = None
    if create:
        # Check the existing prefix before creating even an empty key directory.
        for part in (*reversed(path.parents), path):
            try:
                if not stat.S_ISDIR(part.lstat().st_mode):
                    raise ValueError
            except FileNotFoundError:
                _outside(part.parent)
                create_from = part
                break
    fd = stack.enter_context(directory_fd(path, create_from=create_from))
    info = os.fstat(fd)
    if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise ValueError
    _outside(path)
    return fd


def _directories(stack, folder, key, phrase, *, write, create=False):
    if not isinstance(phrase, bytes) or not 12 <= len(phrase) <= 1024:
        raise ValueError
    if ".." in folder.parts + key.parts:
        raise ValueError
    folder, key = (Path("/" + os.path.abspath(p).lstrip("/")) for p in (folder, key))
    if (not key.name or {".git", ".exec"} & set(folder.parts + key.parts)
            or folder.is_relative_to(key.parent) or key.parent.is_relative_to(folder)):
        raise ValueError
    catalogue = _private_dir(stack, folder)
    # The directory stays locked across replacement of the records inode.
    fcntl.flock(catalogue, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
    if create and RECORDS in os.listdir(catalogue):
        raise ValueError
    keys = _private_dir(stack, key.parent, create=create)
    if os.path.samestat(os.fstat(keys), os.fstat(catalogue)):
        raise ValueError
    return catalogue, keys


def _read(directory, name, limit):
    info = os.stat(name, dir_fd=directory, follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600:
        raise ValueError
    return read_file(directory, name, limit, private=True)


def _encode(records):
    if len(records) > _MAX_TAGS:
        raise ValueError
    total = 0
    rows = []
    for tag, value in records.items():
        if not valid_tag(tag) or not isinstance(value, bytes) or not 0 < len(value) <= MAX_VALUE:
            raise ValueError
        total += len(value)
        if total > _MAX_TOTAL:
            raise ValueError
        rows.extend((_ROW.pack(len(tag), len(value)), tag.encode("ascii"), value))
    return b"".join(rows)


def _decode(data):
    records = {}
    offset = 0
    while offset < len(data):
        name_size, size = _ROW.unpack_from(data, offset)
        offset += _ROW.size
        middle = offset + name_size
        end = middle + size
        tag = data[offset:middle].decode("ascii")
        if end > len(data) or tag in records or len(records) >= _MAX_TAGS:
            raise ValueError
        records[tag] = data[middle:end]
        offset = end
    # Apply exactly the same limits to imported catalogues and local writes.
    _encode(records)
    return records


def _seal(cipher, wrapped, records):
    nonce = os.urandom(12)
    header = _DATA_HEADER.pack(_DATA_MAGIC, nonce)
    # Bind the exact unlock file without putting a key identifier in the backup.
    return header + cipher.encrypt(nonce, _encode(records), header + wrapped)


def initialize(folder: Path, key: Path, phrase: bytes):
    """Create a new pair without replacing either half of an existing one."""
    with _diagnostics(), ExitStack() as stack:
        catalogue, keys = _directories(stack, folder, key, phrase, write=True, create=True)
        salt, nonce = os.urandom(16), os.urandom(12)
        header = _KEY_HEADER.pack(_KEY_MAGIC, salt, nonce)
        raw = ChaCha20Poly1305.generate_key()
        wrapped = header + wrapping_cipher(phrase, salt).encrypt(nonce, raw, header)
        data = _seal(ChaCha20Poly1305(raw), wrapped, {})
        # Publish the key first so a crash cannot leave an unrecoverable backup.
        write_new(keys, key.name, wrapped)
        write_new(catalogue, RECORDS, data)


def _replace(directory, data):
    pending = "." + os.urandom(16).hex()
    write_new(directory, pending, data)
    try:
        os.replace(pending, RECORDS, src_dir_fd=directory, dst_dir_fd=directory)
        os.fsync(directory)
    finally:
        try:
            os.unlink(pending, dir_fd=directory)
        except FileNotFoundError:
            pass


@contextmanager
def opened(folder: Path, key: Path, phrase: bytes, *, write=False):
    """Unlock for this operation. Only a successful writable operation commits changes."""
    with ExitStack() as stack:
        with _diagnostics():
            catalogue, keys = _directories(stack, folder, key, phrase, write=write)
            wrapped = _read(keys, key.name, _KEY_SIZE)
            data = _read(catalogue, RECORDS, _FILE_LIMIT)
            magic, salt, nonce = _KEY_HEADER.unpack_from(wrapped)
            kind, iv = _DATA_HEADER.unpack_from(data)
            if magic != _KEY_MAGIC or len(wrapped) != _KEY_SIZE or kind != _DATA_MAGIC:
                raise ValueError
            raw = wrapping_cipher(phrase, salt).decrypt(
                nonce, wrapped[_KEY_HEADER.size:], wrapped[:_KEY_HEADER.size])
            cipher = ChaCha20Poly1305(raw)
            records = _decode(cipher.decrypt(
                iv, data[_DATA_HEADER.size:], data[:_DATA_HEADER.size] + wrapped))
        yield records
        if write:
            with _diagnostics():
                # A backup synchronizer may have changed files outside our advisory lock.
                if (_read(keys, key.name, _KEY_SIZE) != wrapped
                        or _read(catalogue, RECORDS, _FILE_LIMIT) != data):
                    raise ValueError
                _replace(catalogue, _seal(cipher, wrapped, records))
