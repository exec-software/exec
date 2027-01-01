# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Read-only Python lock checks and explicit, isolated Linux environment creation."""

from contextlib import contextmanager
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile


# Deliberately accept a subset of pip's input language. Only reconstructed pins
# and digests reach the installer, never directives, interpolation or URLs.
_PIN = re.compile(
    r"([a-z0-9](?:[a-z0-9_.-]*[a-z0-9])?)=="
    r"(?:[0-9]+!)?[0-9]+(?:\.[0-9]+)*(?:(?:a|b|rc)[0-9]+)?"
    r"(?:\.post[0-9]+)?(?:\.dev[0-9]+)?(?:\+[a-z0-9]+(?:[._-][a-z0-9]+)*)?",
    re.ASCII | re.IGNORECASE,
)
_HASH = re.compile(r"--hash=sha256:[0-9a-fA-F]{64}")
_WHEEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.+-]*\.whl")
_MAX_LOCK = 4 * 1024 * 1024


def _lock(source):
    if len(source) > _MAX_LOCK:
        raise ValueError("Python requirements exceed the 4 MiB limit")
    try:
        lines = source.decode("utf-8").splitlines()
    except UnicodeError:
        raise ValueError("Python requirements must be UTF-8") from None
    names, pins, words = set(), [], []
    for number, line in enumerate(lines, 1):
        line = re.sub(r"(?:^|\s)#.*", "", line).strip()
        if not line:
            if words:
                raise ValueError(f"Broken Python lock continuation at line {number}")
            continue
        continued = line.endswith("\\")
        if continued:
            line = line[:-1].rstrip()
            if not line:
                raise ValueError(f"Empty Python lock continuation at line {number}")
        words.extend(line.split())
        if continued:
            continue
        pin = _PIN.fullmatch(words[0]) if len(words[0]) <= 1024 else None
        if not pin or len(words) < 2 or not all(_HASH.fullmatch(w) for w in words[1:]):
            raise ValueError(f"Expected a Python name==version and SHA-256 hashes at line {number}")
        name = re.sub("[-_.]+", "-", pin[1]).lower()
        if name in names:
            raise ValueError(f"Duplicate Python package at line {number}")
        names.add(name)
        pins.append(" ".join([words[0]] + [w.lower() for w in words[1:]]))
        words = []
    if words or not pins:
        raise ValueError("Empty or incomplete Python requirements")
    return ("\n".join(pins) + "\n").encode("ascii")


@contextmanager
def _open_local(root, name, *, directory=False):
    """Walk each component relative to an open directory, never through a link."""
    if (not isinstance(name, str) or name.startswith(("/", "-")) or
            any(c in name for c in ("\\", ":")) or not name.isprintable() or
            any(p in ("", ".", "..", ".git", ".exec", ".execute") for p in name.split("/"))):
        raise ValueError("Expected a relative Python input path within the project")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(root, flags | os.O_DIRECTORY)
    try:
        parts = name.split("/")
        for i, part in enumerate(parts):
            folder = directory or i < len(parts) - 1
            if not folder:
                _regular(os.stat(part, dir_fd=fd, follow_symlinks=False))
            new = os.open(part, flags | (os.O_DIRECTORY if folder else 0), dir_fd=fd)
            os.close(fd)
            fd = new
        if not directory:
            _regular(os.fstat(fd))
        yield fd
    finally:
        os.close(fd)


def _regular(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Python inputs must be regular files without links")


def _inputs(project, scratch=None):
    """Validate inputs and optionally stage a private copy for pip."""
    build, root = project.build, project.root
    if "pythonRequirements" not in build:
        raise ValueError("Python setup requires build.pythonRequirements")
    if not root.is_absolute() or root.resolve(strict=True) != root:
        raise ValueError("Expected a real Python project directory")
    with _open_local(root, build["pythonRequirements"]) as fd:
        with os.fdopen(fd, "rb", closefd=False) as source:
            lock = _lock(source.read(_MAX_LOCK + 1))
    if scratch is not None:
        (scratch / "requirements.lock").write_bytes(lock)
    if "pythonWheels" not in build:
        return
    if scratch is not None:
        (scratch / "wheels").mkdir(mode=0o700)
    with _open_local(root, build["pythonWheels"], directory=True) as directory:
        found = False
        for filename in os.listdir(directory):
            _regular(os.stat(filename, dir_fd=directory, follow_symlinks=False))
            if not _WHEEL.fullmatch(filename):
                continue
            found = True
            if scratch is not None:
                fd = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                             dir_fd=directory)
                with os.fdopen(fd, "rb") as source:
                    _regular(os.fstat(fd))
                    with (scratch / "wheels" / filename).open("xb") as target:
                        shutil.copyfileobj(source, target)
        if not found:
            raise ValueError("Python wheel directory contains no wheel files")


def validate_python(project) -> None:
    """Check optional lock and local wheel inputs without preparing anything."""
    if "pythonRequirements" not in project.build and "pythonWheels" not in project.build:
        return
    if os.name == "nt":
        raise ValueError("Python dependency recipes currently require Linux or WSL")
    try:
        _inputs(project)
    except (OSError, RuntimeError, UnicodeError):
        raise ValueError("Cannot safely read the Python project inputs") from None


def _run(args, scratch, failure):
    # A fresh HOME, no inherited proxies/index settings, and no pip config files.
    env = {"PATH": os.defpath, "HOME": str(scratch), "TMPDIR": str(scratch),
           "PIP_CONFIG_FILE": os.devnull}
    result = subprocess.run(args, env=env, cwd=scratch, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            timeout=300)
    if result.returncode:
        raise ValueError(failure)


def prepare_python(project, destination: Path) -> Path:
    """Create a new venv at the caller's managed destination. Never reuse it."""
    created = None
    try:
        if (not destination.is_absolute() or destination.name in ("", "..") or
                destination.parent.resolve(strict=True) != destination.parent):
            raise ValueError("Expected a real Python output parent directory")
        with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".djinn-python-") as tmp:
            scratch = Path(tmp)
            _inputs(project, scratch)
            # A venv embeds its absolute location in scripts, so build in place.
            try:
                destination.mkdir(mode=0o700)
            except FileExistsError:
                raise ValueError("Python environment destination already exists") from None
            created = destination.lstat()
            _run([sys.executable, "-I", "-B", "-m", "venv", "--copies", str(destination)],
                 scratch, "Failed to create the isolated Python environment")
            pip = [str(destination / "bin/python"), "-I", "-B", "-m", "pip",
                   "--isolated", "--disable-pip-version-check", "--no-input", "--no-cache-dir",
                   "install", "--only-binary=:all:", "--require-hashes", "--no-deps",
                   "--ignore-installed"]
            if "pythonWheels" in project.build:
                pip.extend(["--no-index", "--find-links", (scratch / "wheels").as_uri()])
            _run(pip + ["-r", str(scratch / "requirements.lock")], scratch,
                 "Failed to install locked Python wheels. Check hashes and wheel compatibility")
        created = None
        return destination
    except (OSError, RuntimeError, UnicodeError, subprocess.SubprocessError):
        raise ValueError("Cannot safely prepare the Python environment") from None
    finally:
        if created is not None:
            try:
                if os.path.samestat(created, destination.lstat()):
                    shutil.rmtree(destination)
            except FileNotFoundError:
                pass
            except OSError:
                raise ValueError("Failed to remove the incomplete Python environment") from None
