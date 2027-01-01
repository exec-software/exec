# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
"""Read project VM recipes and prepare private, digest-checked inputs."""

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

from cmake_audit import LOCAL_VAULT_HEADERS, audit_arguments, audit_file
from cmake_driver import Project, canon, require, run
from project_sources import source_inputs, source_name, verify_blob


_NAME = r"[a-z][a-z0-9-]{0,47}"
_PIN = r"[0-9a-f]{64}"
_COMMON = {"os", "arch", "memoryMiB", "cpus", "firmware", "accel", "timeout"}
_DISK = {"image", "media", "bytes", "readyEvent", "sdk"}
_LINUX = {"kernel", "busybox", "tools", "libraries", "sources", "check"}
_MAX_IMAGE = 64 * 1024**3
_MAX_PAYLOAD = 512 * 1024**2


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def validate(recipe):
    require(isinstance(recipe, dict), "expected a VM profile object")
    disk = "image" in recipe
    require(recipe.keys() <= _COMMON | (_DISK if disk else _LINUX),
            "unsupported VM field or mixed image and Linux recipe")
    require(matches(_NAME, recipe.get("os")) and recipe.get("arch") == "x86_64",
            "declare a guest OS and x86_64 architecture")
    config = {"memoryMiB": 1024, "cpus": 2, "accel": "auto", "timeout": 90,
              "firmware": "auto" if disk else "bios", **recipe}
    for key, low, high in (("memoryMiB", 64 if disk else 512, 16384),
                           ("cpus", 1, 8), ("timeout", 1, 300)):
        value = config[key]
        require(type(value) is int and low <= value <= high,
                f"{key} must be a whole number between {low} and {high}")
    require(config["accel"] in ("auto", "kvm", "tcg"), "invalid VM acceleration")
    if disk:
        require(matches(_PIN, config["image"]), "image requires a lowercase SHA-256 digest")
        require(config["firmware"] in ("auto", "bios", "uefi"), "invalid guest firmware")
        if "bytes" in config:
            require(type(config["bytes"]) is int and 0 < config["bytes"] <= _MAX_IMAGE,
                    "invalid image byte count")
        if "media" in config:
            require(config["media"] in ("raw", "qcow2", "iso"), "unsupported image format")
        if "readyEvent" in config:
            require(matches(r"[a-z0-9_.-]{1,80}", config["readyEvent"]),
                    "invalid serial readiness event")
        if "sdk" in config:
            require(matches(r"[a-zA-Z0-9][a-zA-Z0-9._+-]{0,79}", config["sdk"]),
                    "invalid SDK label")
        return config

    require(config["os"] == "linux" and config["firmware"] == "bios",
            "assembled guests require Linux and BIOS")
    for key in ("kernel", "busybox"):
        require(matches(_PIN, config.get(key)), f"{key} requires a lowercase SHA-256 digest")
    for field in ("tools", "libraries"):
        files = config.get(field, {})
        require(isinstance(files, dict) and len(files) <= 64, f"expected up to 64 pinned {field}")
        for name, pin in files.items():
            require(matches(r"[a-zA-Z0-9][a-zA-Z0-9_+.-]{0,63}", name) and matches(_PIN, pin),
                    f"expected a filename and SHA-256 digest for each entry in {field}")
    paths = config.get("sources", [])
    require(isinstance(paths, list) and len(paths) <= 256, "expected a source path array")
    for path in paths:
        source_name(path)
    check = config.get("check", [])
    require(isinstance(check, list) and len(check) <= 128 and
            all(isinstance(arg, str) and arg.isprintable() and len(arg) <= 4096 for arg in check),
            "expected a guest check argument array")
    if "check" in config:
        require(check and check[0], "guest check requires an executable")
        audit_arguments(check)
    config.update(readyEvent="djinn.ready", media="iso")
    return config


def project_profiles(bundle, root):
    doc = canon(root)
    stamp = doc.lstat()
    audit_file(doc)
    data = json.loads(run([bundle, "__cmake-data", doc.name], root, capture=True))
    current = doc.lstat()
    require(os.path.samestat(stamp, current) and stamp.st_ctime_ns == current.st_ctime_ns,
            "project manifest changed during validation")
    require(isinstance(data, dict) and data.get("schema") == "djinn.project.v1"
            and matches(r"[a-z0-9]+(?:-[a-z0-9]+)*", data.get("name"))
            and doc.name == f'djinn.{data["name"]}.nildata', "invalid project identity")
    profiles = data.get("vm", {})
    require(isinstance(profiles, dict) and all(matches(_NAME, name) for name in profiles),
            "expected a vm object keyed by short lowercase profile names")
    audit_arguments(profiles)
    return doc, {name: validate(value) for name, value in profiles.items()}


def outside_checkout(path):
    """Refuse ordinary and linked worktrees, bare stores and inaccessible metadata."""
    for parent in (path, *path.parents):
        marker = parent / ".git"
        try:
            info = marker.lstat()
        except FileNotFoundError:
            if (parent / "HEAD").is_file() and (parent / "objects").is_dir():
                return False
            continue
        # Some hosts have an unrelated ~/.git directory. A worktree marker
        # file, a link, or a repository metadata directory is never acceptable.
        if not stat.S_ISDIR(info.st_mode):
            return False
        if {"HEAD", "config", "objects", "refs", "commondir"} & set(os.listdir(marker)):
            return False
    return True


def store():
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    folder = base / "djinn/vm"
    require(folder.is_absolute() and folder.resolve() == folder,
            "use an absolute local data directory without links")
    require(outside_checkout(folder),
            "choose a VM data directory outside Git")
    folder.mkdir(mode=0o700, exist_ok=True, parents=True)
    info = folder.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
            and not info.st_mode & 0o077, "VM input store must be private to its owner")
    return folder


def digest(path, target=None, limit=_MAX_IMAGE):
    """Hash exactly the bytes copied from a single regular file, including sparse holes."""
    normalized = Path(os.path.abspath(path))
    require(path.resolve(strict=True) == normalized, "VM inputs cannot traverse links")
    path = normalized
    require(stat.S_ISREG(path.lstat().st_mode), "expected a regular VM input")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(fd)
        require(stat.S_ISREG(before.st_mode) and 0 <= before.st_size <= limit,
                "expected a regular VM input within the size limit")
        sha = hashlib.sha256()
        length = 0
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            if not length and chunk.startswith(LOCAL_VAULT_HEADERS):
                raise ValueError("local keys and vault files cannot enter a VM")
            length += len(chunk)
            require(length <= before.st_size, "VM input grew while reading")
            sha.update(chunk)
            if target is not None:
                if chunk.count(0) == len(chunk):
                    target.seek(len(chunk), os.SEEK_CUR)
                else:
                    target.write(chunk)
        if target is not None:
            target.truncate(length)
        require(length == before.st_size and before.st_ctime_ns == os.fstat(fd).st_ctime_ns,
                "VM input changed while reading")
    return sha.hexdigest()


def import_file(path):
    folder = store()
    with tempfile.NamedTemporaryFile(dir=folder) as pending:
        pin = digest(path.absolute(), pending)
        pending.flush()
        require(pending.tell(), "empty VM input")
        try:
            os.link(pending.name, folder / pin)
        except FileExistsError:
            require(digest(folder / pin) == pin, "existing VM input differs from its digest")
        return {"sha256": pin, "bytes": pending.tell()}


def prepare(config, doc, work):
    folder = store()
    remaining = _MAX_PAYLOAD

    def copy(pin, filename):
        nonlocal remaining
        src, dest = folder / pin, work / filename
        require(src.is_file(), f"missing local VM input {pin}. Use djinn vm import FILE")
        with dest.open("xb") as output:
            limit = _MAX_IMAGE if "image" in config else remaining
            require(digest(src, output, limit) == pin, "VM input differs from its digest")
            remaining -= output.tell()
        return dest

    if "image" in config:
        image = copy(config["image"], "base.img")
        require(config.get("bytes", image.stat().st_size) == image.stat().st_size,
                "incorrect image byte count")
        return image

    from vm_linux import build_iso
    kernel = copy(config["kernel"], "kernel")
    busybox = copy(config["busybox"], "busybox")

    def files(field):
        return {name: copy(pin, f"{field}-{name}") for name, pin in config.get(field, {}).items()}

    tools = files("tools")
    libraries = files("libraries")
    sources = {}
    if config.get("sources"):
        project = Project(doc.parent, "", "", {"packageFiles": config["sources"]}, (doc.name,))
        for path, relative, mode, oid in source_inputs(project):
            if path == doc and doc.name not in config["sources"]:
                continue
            require(len(sources) < 4096, "too many VM source files")
            target = work / "sources" / relative
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with target.open("xb") as output:
                digest(path, output, remaining)
                remaining -= output.tell()
            verify_blob(target, oid)
            audit_file(target)
            target.chmod(mode & 0o700)
            sources[relative.as_posix()] = target
    return build_iso(work, kernel, busybox, tools, sources, config.get("check", []), libraries)
