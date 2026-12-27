# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Validate native Forge objects before presenting their contents to Djinn's scanner."""

import ctypes
from datetime import datetime
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

try:
    import yaml
    from yaml import events
except ImportError:
    if __name__ == "__main__":
        sys.exit("djinn: PyYAML is required to read Forge objects")
    raise


LIMIT = 16 * 1024 * 1024
KINDS = {b"b": "blob", b"t": "tree", b"c": "commit"}
HEX = re.compile(r"[0-9a-f]{64}")
ERROR = "djinn: invalid or unreadable Forge object"


def require(ok):
    if not ok:
        raise ValueError(ERROR)


def object_digest(path):
    """Return the full digest. Forge repeats the two-character prefix in the filename."""
    parts = Path(path).parts
    require(".." not in parts and len(parts) >= 4 and parts[-4:-2] == (".exec", "objects"))
    require(HEX.fullmatch(parts[-1]) and parts[-2] == parts[-1][:2])
    return parts[-1]


def _file_bytes(path, digest):
    require(object_digest(path) == digest)
    path = Path(path).absolute()
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    parent = os.open("/", flags)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, flags, dir_fd=parent)
            os.close(parent)
            parent = child
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    finally:
        os.close(parent)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_size < LIMIT)
        data = stream.read(info.st_size + 1)
        require(len(data) == info.st_size)
        return data


def _git_bytes(oid):
    require(re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", oid))
    env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")
    command = ["git", "--no-replace-objects", "cat-file"]
    # Check the full OID, type and size before fetching the immutable content.
    header = subprocess.run(
        [*command, "--batch-check"], input=oid.encode() + b"\n", env=env,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15, check=True,
    ).stdout.split()
    require(len(header) == 3 and header[:2] == [oid.encode(), b"blob"])
    size = int(header[2])
    require(0 < size < LIMIT)
    data = subprocess.run(
        [*command, "blob", oid], env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15, check=True,
    ).stdout
    require(len(data) == size)
    return data


def _decompress(frame, size):
    # Native Forge writes a single zstd frame. Reject trailing bytes and concatenated frames.
    require(frame.startswith(b"\x28\xb5\x2f\xfd"))
    lib = ctypes.CDLL("libzstd.so.1")
    pointer, count = ctypes.c_void_p, ctypes.c_size_t
    lib.ZSTD_findFrameCompressedSize.argtypes = [pointer, count]
    lib.ZSTD_findFrameCompressedSize.restype = count
    require(lib.ZSTD_findFrameCompressedSize(frame, len(frame)) == len(frame))
    lib.ZSTD_decompress.argtypes = [pointer, count, pointer, count]
    lib.ZSTD_decompress.restype = count
    output = ctypes.create_string_buffer(size)
    require(lib.ZSTD_decompress(output, size, frame, len(frame)) == size)
    return output.raw


def _metadata(raw):
    # Parse a small subset of YAML events, never constructing tagged Python objects.
    # Keep strings like "on", "no" and RFC 3339 timestamps intact across YAML dialects.
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    parser = iter(yaml.parse(raw.decode("utf-8"), Loader=loader))
    require(isinstance(next(parser), events.StreamStartEvent))
    require(isinstance(next(parser), events.DocumentStartEvent))

    def value(event, depth):
        require(depth <= 4)
        require(not getattr(event, "anchor", None) and not getattr(event, "tag", None))
        if isinstance(event, events.ScalarEvent):
            require("\x00" not in event.value)
            return None if not event.style and event.value == "null" else event.value
        if isinstance(event, events.SequenceStartEvent):
            items = []
            while not isinstance(item := next(parser), events.SequenceEndEvent):
                require(len(items) < 1024)
                items.append(value(item, depth + 1))
            return items
        require(isinstance(event, events.MappingStartEvent))
        record = {}
        while not isinstance(key := next(parser), events.MappingEndEvent):
            require(isinstance(key, events.ScalarEvent) and len(record) < 65536)
            name = value(key, depth + 1)
            require(isinstance(name, str) and name not in record)
            record[name] = value(next(parser), depth + 1)
        return record

    result = value(next(parser), 0)
    require(isinstance(next(parser), events.DocumentEndEvent))
    require(isinstance(next(parser), events.StreamEndEvent))
    return result


def _fields(record, *names):
    require(isinstance(record, dict) and record.keys() == set(names))


def _digest(value):
    require(isinstance(value, str) and HEX.fullmatch(value))


def _tree(tree):
    _fields(tree, "entries")
    require(isinstance(tree["entries"], dict))
    modes = {"tree": {"16384"}, "blob": {"33188", "33261"}}
    for name, entry in tree["entries"].items():
        _fields(entry, "name", "object_id", "object_type", "mode")
        require(name and name.lower() not in (".", "..", ".git", ".exec") and name == entry["name"])
        require(not any(c in name for c in "/\\\r\n") and len(name.encode("utf-8")) <= 255)
        _digest(entry["object_id"])
        kind, mode = entry["object_type"], entry["mode"]
        require(isinstance(kind, str) and isinstance(mode, str) and mode in modes.get(kind, ()))
        entry["mode"] = int(mode)


def _commit(commit):
    _fields(commit, "tree", "parents", "author", "committer", "message", "ai_metadata")
    _digest(commit["tree"])
    require(isinstance(commit["parents"], list) and isinstance(commit["message"], str)
            and commit["message"].strip())
    for parent in commit["parents"]:
        _digest(parent)
    require(len(set(commit["parents"])) == len(commit["parents"]))
    for person in (commit["author"], commit["committer"]):
        _fields(person, "name", "email", "timestamp")
        require(all(isinstance(component, str) for component in person.values()))
        for field in ("name", "email"):
            require(person[field].strip() and not re.search(r"[\x00-\x1f\x7f-\x9f]", person[field]))
        stamp = person["timestamp"]
        require(re.fullmatch(r"[0-9]{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?Z", stamp, re.ASCII))
        # Match history's portable calendar range. Validate the date independently
        # of the fractional precision, which differs across Python versions.
        datetime.fromisoformat(stamp[:19])
    ai = commit["ai_metadata"]
    if ai is not None:
        _fields(ai, "model", "prompt", "session_id")
        require(all(v is None or isinstance(v, str) for v in ai.values()))


def _mime_type(data):
    """Match the 0.1 and 0.2 native blob classification, including the signature order."""
    for header, mime in ((b"\x89PNG", "image/png"), (b"\xff\xd8\xff", "image/jpeg"),
                         (b"GIF8", "image/gif"), (b"%PDF", "application/pdf"),
                         ((b"{", b"["), "application/json"), (b"<?xml", "application/xml")):
        if data.startswith(header):
            return mime
    if not data or re.search(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", data):
        return "application/octet-stream"
    return "text/plain"


def _blob(raw):
    # serde_yaml sometimes quotes hex that looks numeric. Enforce the complete blob
    # representation because the scanner receives only the decoded payload.
    match = re.fullmatch(
        rb"""data: (['"]?)([0-9a-f]*)\1\nmime_type: (application/octet-stream|text/plain|"""
        rb"""image/(?:png|jpeg|gif)|application/(?:pdf|json|xml))\nsize: (0|[1-9][0-9]{0,7})\n""",
        raw,
    )
    require(match is not None)
    size = int(match[4])
    require(size < LIMIT and len(match[2]) == 2 * size and (size or match[1]))
    data = bytes.fromhex(match[2].decode("ascii"))
    mime = match[3].decode("ascii")
    require(mime == _mime_type(data))
    return {"data": data, "mime_type": mime, "size": size}


def _decode(data, digest):
    _digest(digest)
    require(5 < len(data) < LIMIT and data[:1] in KINDS)
    kind = KINDS[data[:1]]
    size = int.from_bytes(data[1:5], "little")
    # Hex doubles the source byte count in the compressed YAML representation.
    require(0 < size < (2 * LIMIT + 256 if kind == "blob" else LIMIT))
    raw = _decompress(data[5:], size)
    require(hashlib.sha256(raw).hexdigest() == digest)
    if kind == "blob":
        obj = _blob(raw)
    else:
        obj = _metadata(raw)
        (_tree if kind == "tree" else _commit)(obj)
    return kind, obj, raw


def read_object(data: bytes, digest: str) -> tuple[str, dict]:
    """Check the envelope, address and schema. Blob data is returned as bytes."""
    try:
        kind, obj, _ = _decode(data, digest)
        return kind, obj
    except (yaml.YAMLError, UnicodeError, StopIteration):
        raise ValueError(ERROR) from None


def read_path(path, digest):
    return read_object(_file_bytes(path, digest), digest)


def verify_index(root):
    """Prove that the staged main tip has a self-contained native object graph."""
    os.chdir(root)
    env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")
    raw = subprocess.run(
        ["git", "--no-replace-objects", "ls-files", "--stage", "-z", "--", ".exec"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env=env, timeout=30, check=True,
    ).stdout
    require(len(raw) < LIMIT and raw.endswith(b"\0"))
    objects = {}
    refs = {}
    for item in raw[:-1].split(b"\0"):
        attrs, path = item.decode("ascii").split("\t", 1)
        mode, oid, stage = attrs.split()
        require(stage == "0" and mode == "100644")
        if path in (".exec/refs/HEAD", ".exec/refs/heads/main"):
            refs[path] = _git_bytes(oid)
        else:
            digest = object_digest(path)
            require(path == f".exec/objects/{digest[:2]}/{digest}")
            objects[digest] = oid
    require(refs.get(".exec/refs/HEAD") == b"ref: heads/main\n")
    tip = refs.get(".exec/refs/heads/main", b"")
    require(re.fullmatch(rb"[a-f0-9]{64}\n", tip))
    pending = [(tip[:-1].decode("ascii"), "commit")]
    seen = {}
    while pending:
        digest, expected = pending.pop()
        if digest in seen:
            require(seen[digest] == expected)
            continue
        require(digest in objects)
        kind, record = read_object(_git_bytes(objects[digest]), digest)
        require(kind == expected)
        seen[digest] = kind
        if kind == "commit":
            pending.append((record["tree"], "tree"))
            pending.extend((parent, "commit") for parent in record["parents"])
        elif kind == "tree":
            pending.extend((entry["object_id"], entry["object_type"])
                           for entry in record["entries"].values())
        require(len(pending) <= 100000)
    # Give unreferenced staging debris no route into the public object store.
    require(seen.keys() == objects.keys())


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--verify-index":
        return verify_index(sys.argv[2])
    require(len(sys.argv) == 3 or (len(sys.argv) == 4 and sys.argv[3] == "--git"))
    source, digest = sys.argv[1:3]
    data = _git_bytes(source) if len(sys.argv) == 4 else _file_bytes(source, digest)
    kind, obj, raw = _decode(data, digest)
    sys.stdout.buffer.write(obj["data"] if kind == "blob" else raw)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, yaml.YAMLError, StopIteration, subprocess.SubprocessError):
        sys.exit(ERROR)
