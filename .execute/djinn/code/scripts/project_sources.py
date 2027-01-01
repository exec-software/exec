# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Select reproducible, Git-indexed sources for Djinn project packages."""

import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess


_MODES = {b"100644": 0o644, b"100755": 0o755}
_GENERATED = {"build", "dist", "target", "node_modules", "__pycache__", "cmakefiles"}
_PRIVATE = {"records.djn", "credentials.json", "secrets.nildata", "id_rsa", "id_ed25519",
            "id_dsa", "id_ecdsa"}
_SUFFIXES = (".key", ".pem", ".p12", ".pfx", ".keystore", ".jks", ".unsealed", ".nycrash",
             ".pyc", ".pyo", ".o", ".obj", ".a", ".so", ".dylib", ".dll", ".exe", ".swp", "~",
             ".zip", ".whl", ".tar", ".tar.gz", ".tgz", ".tar.xz", ".tar.zst", ".7z",
             ".safetensors", ".gguf", ".onnx", ".ckpt", ".pt", ".pth", ".pkl", ".pickle")


def source_name(name):
    if (not isinstance(name, str) or not name or not name.isprintable() or "\\" in name
            or re.match(r"[a-zA-Z]:", name)
            or any(not part or part.startswith(".") or part.lower() in _GENERATED
                   for part in name.split("/"))):
        raise ValueError("invalid, hidden or generated source package path")
    if name.lower().endswith(_SUFFIXES) or name.rsplit("/", 1)[-1].lower() in _PRIVATE:
        raise ValueError("private or generated source package member")
    return name


def _git(root, *args):
    # Ignore inherited repository overrides, user config and external monitors.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="",
               GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0")
    transport = ["git"]
    if os.name == "nt":
        from vcs_git import Refused, windows_git
        try:
            transport = [windows_git(), "--no-replace-objects"]
        except Refused:
            raise ValueError("source packaging requires Git for Windows") from None
    result = subprocess.run(
        [*transport, "-c", "core.fsmonitor=false", "--literal-pathspecs", *args, "--", "."],
        cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    if result.returncode:
        raise ValueError("source packaging requires a readable Git index")
    return result.stdout


def _blob_hash(length, size):
    digest = hashlib.new("sha1" if length == 40 else "sha256", usedforsecurity=False)
    digest.update(f"blob {size}\0".encode("ascii"))
    return digest


_EMPTY_BLOBS = {_blob_hash(length, 0).hexdigest() for length in (40, 64)}


def _check_empty_entries(root, empty):
    # ls-files represents intent-to-add entries with the empty blob ID, even
    # though Git would omit them from a commit. Compare only cached metadata.
    def changes(visibility):
        rows = _git(root, "diff", "--cached", "--relative", "--name-status", "-z",
                    "--no-renames", "--no-ext-diff", "--no-textconv", "--ignore-submodules=all",
                    f"--ita-{visibility}-in-index").split(b"\0")
        return {name: status for status, name in zip(rows[::2], rows[1::2]) if name in empty}

    if changes("visible") != changes("invisible"):
        raise ValueError("source package inputs must be fully staged")


def _index(root, identity, requested):
    # Git emits paths relative to cwd, even for a project below a monorepo
    # root. Match exact path components in one pass, including overlaps.
    entries, found, empty = {}, set(), set()
    data = _git(root, "ls-files", "--stage", "-z")
    for row in data.split(b"\0"):
        if not row:
            continue
        header, _, raw = row.partition(b"\t")
        name = os.fsdecode(raw)
        selected = name in identity
        prefix = name
        while prefix:
            if prefix in requested:
                found.add(prefix)
                selected = True
            prefix = prefix.rpartition("/")[0]
        if not selected:
            continue
        source_name(name)
        mode, oid, stage = header.split()
        if stage != b"0" or name in entries:
            raise ValueError("unmerged source package input")
        if mode not in _MODES:
            raise ValueError("source packages require regular files, without links or submodules")
        oid = oid.decode("ascii")
        entries[name] = (_MODES[mode], oid)
        if oid in _EMPTY_BLOBS:
            empty.add(raw)
    if not identity.issubset(entries) or requested != found:
        raise ValueError("missing, empty or untracked source package input")
    if empty:
        _check_empty_entries(root, empty)
    return entries


def _digest_source(path, oid_length):
    if os.name == "nt":
        from windows_files import regular_file
        with regular_file(path) as fd:
            return _digest_fd(fd, oid_length)
    # Pin each parent without following links. Reject special files before
    # opening, then check that the opened descriptor still names that file.
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    parent = os.open(path.anchor, flags | os.O_DIRECTORY)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=parent)
            os.close(parent)
            parent = child
        info = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("source package input is not a regular file")
        fd = os.open(path.name, flags, dir_fd=parent)
    finally:
        os.close(parent)
    try:
        return _digest_fd(fd, oid_length, info)
    finally:
        os.close(fd)


def _digest_fd(fd, oid_length, info=None):
    with os.fdopen(fd, "rb", closefd=False) as stream:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or (info is not None and not os.path.samestat(info, before)):
            raise ValueError("source package input changed while opening")
        digest = _blob_hash(oid_length, before.st_size)
        remaining = before.st_size
        while remaining:
            chunk = stream.read(min(remaining, 1024 * 1024))
            if not chunk:
                raise ValueError("source package input changed while reading")
            digest.update(chunk)
            remaining -= len(chunk)
        after = os.fstat(fd)
        if (before.st_size, before.st_ctime_ns) != (after.st_size, after.st_ctime_ns):
            raise ValueError("source package input changed while reading")
        return digest.hexdigest()


def verify_blob(path: Path, oid: str) -> None:
    """Check exact on-disk bytes, independent of clean filters, attributes or stat caches."""
    if not isinstance(oid, str) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", oid):
        raise ValueError("invalid Git blob identifier")
    try:
        if ".." in path.parts or _digest_source(path.absolute(), len(oid)) != oid:
            raise ValueError("source package bytes differ from the Git index")
    except (OSError, UnicodeError):
        raise ValueError("cannot read a source package input safely") from None


def source_inputs(project):
    """Yield (absolute path, project-relative path, archive mode, Git blob ID) in path order."""
    root = project.root
    paths = project.build.get("packageFiles")
    if not isinstance(paths, list) or not paths or not project.identity:
        raise ValueError("source packages require identity files and build.packageFiles")
    requested = {source_name(name) for name in paths}
    identity = set()
    for file in project.identity:
        path = root / file
        if not path.is_relative_to(root):
            raise ValueError("source package identity must be inside its project")
        identity.add(source_name(path.relative_to(root).as_posix()))
    try:
        if not root.is_absolute() or root.resolve(strict=True) != root or not root.is_dir():
            raise ValueError("source packages require a project directory without links")
        entries = _index(root, identity, requested)
    except (OSError, RuntimeError, UnicodeError):
        raise ValueError("cannot read the project directory or Git index safely") from None
    for name in sorted(entries):
        mode, oid = entries[name]
        path = root / name
        verify_blob(path, oid)
        yield path, Path(name), mode, oid
