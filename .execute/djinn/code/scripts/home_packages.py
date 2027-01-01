# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Inventory expected local package outputs and request one explicit Djinn package."""

from contextlib import ExitStack
import os
from pathlib import Path
import stat
import subprocess

from home_projects import map_projects, report
from home_release import prefetch, release
from vcs_git import git_env


_BASE = Path(".execute/djinn-void/packages")
_SOURCES = ("project", "project-unit", "cmake-unit")
_STATES = ("present", "missing", "partial", "unsafe", "unsupported", "unavailable")
_DECLARATION_ERRORS = {
    "invalid": "Review the project manifest and version files.",
    "mismatch": "The manifest and file versions disagree.",
    "unavailable": "Project information is unavailable.",
}


def _entry(fd, name, directory):
    try:
        if os.name == "nt":
            from windows_files import child
            with child(fd, name, folder=directory) as entry:
                info = os.lstat(entry) if directory else os.fstat(entry)
        else:
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return None
    if directory:
        valid = stat.S_ISDIR(info.st_mode)
    else:
        valid = stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    if not valid:
        raise ValueError("unexpected package output type")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _windows_outputs(root, label, source):
    from windows_files import child, directory
    parents = []
    with directory(root) as parent, ExitStack() as pins:
        for component in _BASE.parts:
            try:
                parent = pins.enter_context(child(parent, component, folder=True))
            except FileNotFoundError:
                return tuple(parents), None, None
            info = os.lstat(parent)
            parents.append((info.st_dev, info.st_ino))
        stage = _entry(parent, label, True)
        archive = _entry(parent, label + ".tar.gz", False) if source else None
        return tuple(parents), stage, archive


def _outputs(root, label, source):
    """Pin the managed directory chain. Never read archives or descend into stages."""
    if os.name == "nt":
        return _windows_outputs(root, label, source)
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
    fd = os.open(root, flags)
    parents = []
    try:
        for component in _BASE.parts:
            try:
                child = os.open(component, flags, dir_fd=fd)
            except FileNotFoundError:
                return tuple(parents), None, None
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            parents.append((info.st_dev, info.st_ino))
        stage = _entry(fd, label, True)
        archive = _entry(fd, label + ".tar.gz", False) if source else None
        return tuple(parents), stage, archive
    finally:
        os.close(fd)


def _inventory(root, info):
    label = info["name"] + "-" + info["version"]
    source = info["kind"] == "source"
    info["stage"] = str(_BASE / label)
    if source:
        info["archive"] = str(_BASE / (label + ".tar.gz"))
    try:
        stamp = _outputs(root, label, source)
    except (NotADirectoryError, ValueError):
        info.update(state="unsafe", reason="Review links or unexpected output types.")
        return None
    except OSError:
        info.update(state="unavailable", reason="Could not inspect the package destination.")
        return None
    _, stage, archive = stamp
    info.update(stageExists=bool(stage), archiveExists=bool(archive),
                bytes=archive[2] if archive else None)
    if stage and (not source or (archive and archive[2])):
        info["state"] = "present"
    elif stage or archive:
        info["state"] = "partial"
    else:
        info["state"] = "missing"
    return stamp


def _inspect(tool, row, ready):
    root = Path(row["root"])
    identity = (release(tool, root, row["revision"], package=True, prefetched=ready)
                if row["state"] != "unavailable" else {"state": "unavailable"})
    driver, inputs = identity.get("driver", ""), identity.get("packageFiles", 0)
    kind = "install" if driver == "cmake" else "source" if driver in _SOURCES and inputs != 0 else "none"
    info = dict(name=identity.get("packageName", ""), version=identity.get("version", ""),
                driver=driver, declaration=identity["state"], tagged=identity.get("tagged"),
                kind=kind, inputs=(inputs or 0) if kind == "source" else 0, state="unsupported",
                stage="", archive="", stageExists=False, archiveExists=False, bytes=None, reason="")
    output = None
    if identity["state"] in _DECLARATION_ERRORS:
        info.update(state="unavailable", reason=_DECLARATION_ERRORS[identity["state"]])
    elif kind != "none" and inputs is None:
        info.update(state="unavailable", reason="Review the invalid build.packageFiles declaration.")
    elif kind == "none":
        info["reason"] = ("Declare source inputs in build.packageFiles." if driver in _SOURCES
                          else "This project has no supported package driver.")
    else:
        output = _inventory(root, info)
        if not info["reason"] and (row["state"] != "clean" or not row["revision"]):
            info["reason"] = "Packaging requires a clean, committed branch."
    info["canPackage"] = not info["reason"]
    info["blocked"] = kind != "none" and not info["canPackage"]
    info["attention"] = (info["blocked"] or info["state"] in ("partial", "unsafe", "unavailable")
                         or row["state"] in ("conflict", "pending", "detached"))
    return dict(row, package=info, _manifest=identity.get("_manifest"), _output=output)


def packages(tool, snapshot):
    """Derive an inventory without changing the audited project rows."""
    rows = snapshot["projects"]
    ready = prefetch(tool, rows)
    projects = map_projects(lambda row: _inspect(tool, row, ready), rows)
    counts = dict.fromkeys((*_STATES, "source", "install", "attention", "canPackage", "blocked", "bytes"), 0)
    counts["total"] = len(projects)
    for row in projects:
        info = row["package"]
        counts[info["state"]] += 1
        if info["kind"] != "none":
            counts[info["kind"]] += 1
        for key in ("attention", "canPackage", "blocked", "bytes"):
            counts[key] += info[key] or 0
    return dict(projects=projects, summary=dict(snapshot["summary"], packages=counts))


def selected_package(tool, row):
    """Recheck the checkout, declarations and destinations before invoking Djinn once."""
    info = row["package"]
    if not info["canPackage"] or not row["root"]:
        return 1, info["reason"] or "Package action unavailable."
    current = packages(tool, report(tool, [], [row["root"]]))["projects"]
    if current != [row]:
        return 1, "Project or package output changed. Refresh and review."
    root = Path(row["root"])
    try:
        launcher = [tool]
        if os.name == "nt":
            import sys
            launcher = [sys.executable, "-I", "-S", "-B", "-X", "utf8", Path(__file__).with_name("windows.py")]
        code = subprocess.run([*launcher, "package", "--project", root], cwd=root, env=git_env(),
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode
    except (OSError, subprocess.SubprocessError):
        return 1, "Could not run Djinn. Check the project before retrying."
    if code:
        code = 128 - code if code < 0 else code
        return code, f"Package failed (exit {code}). Review the project with Djinn."
    observed = info.copy()
    _inventory(root, observed)
    if observed["state"] != "present":
        return 1, "Djinn finished but expected package outputs are missing or unreadable."
    return 0, "Package staged locally. Nothing was published."
