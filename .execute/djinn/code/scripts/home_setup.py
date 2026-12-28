# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Prepare the optional Lambda surface and NIL Display from trusted local builds."""

import ctypes
import os
from pathlib import Path
import shutil
import tempfile


def _unlinked(path):
    if path.is_symlink() or any(parent.is_symlink() for parent in path.parents):
        raise ValueError(f"Djinn Home requires a path without symbolic links: {path}")


def _publish(pending, target, files):
    # A refresh may replace only a complete, known layout. Never merge a new
    # generation into an unrelated directory or a partial previous install.
    refresh = target.exists()
    if refresh:
        expected = {p.relative_to(pending) for p in pending.rglob("*")}
        if not target.is_dir() or {p.relative_to(target) for p in target.rglob("*")} != expected:
            raise ValueError(f"Unexpected contents in {target}. Move it aside before setup.")
        for name in files:
            current = target / name
            _unlinked(current)
            if not current.is_file():
                raise ValueError(f"Expected a regular file in the existing install: {current}")
        if all((target / name).read_bytes() == (pending / name).read_bytes() for name in files):
            return

    # Both directories live on the same filesystem. Linux either publishes
    # the entire set or leaves the existing SDK intact, even on a failed swap.
    rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if rename is None:
        raise OSError("Djinn Home setup requires Linux renameat2 support")
    at_fdcwd, no_replace, exchange = -100, 1, 2
    flags = exchange if refresh else no_replace
    if rename(at_fdcwd, os.fsencode(pending), at_fdcwd, os.fsencode(target), flags) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), target)


def prepare(kit, lambda_root, display_root):
    """Install only the four required inputs in ignored storage and return its path."""
    if not lambda_root or not display_root:
        raise ValueError("Specify both a Lambda checkout and a built NIL Display checkout")
    surface, display = Path(lambda_root), Path(display_root)
    files = {
        "lambda/surface/scene.ny": surface / "src/surface/scene.ny",
        "nildisplay/types.matrix": display / "src/nildisplay/types.matrix",
        "nildisplay/package.matrix": display / "src/nildisplay/package.matrix",
        "linux-nested.so": display / "build/linux-nested.so",
    }
    target = Path(kit) / ".execute/djinn-void/home-sdk"
    _unlinked(target)
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".home-", dir=target.parent) as scratch:
        pending = Path(scratch) / "home-sdk"
        pending.mkdir(mode=0o700)
        for name, source in files.items():
            _unlinked(source)
            if not source.is_file() or not source.stat().st_size:
                raise ValueError(f"Expected a nonempty local Djinn Home input: {source}")
            destination = pending / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
        _publish(pending, target, files)
    return target
