# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Optionally record a regular launcher command without altering its invocation."""

import os
from pathlib import Path
import shutil
import sys


def _checkout(root):
    marker = root / ".git"
    return not marker.is_symlink() and (marker.is_dir() or marker.is_file())


def _selection(argv):
    if not argv or argv[0] not in ("check", "build", "ci"):
        return None
    if len(argv) == 1:
        here = Path.cwd()
        for folder in (here, *here.parents):
            execute = folder / ".execute"
            managed = execute.is_dir() and not execute.is_symlink()
            canon = any(folder.glob("djinn.*.nildata"))
            if _checkout(folder):
                # Djinn searches for a project, not a .git marker. Stop at a
                # nested unmanaged checkout even if a parent owns the build.
                if not managed and not canon:
                    return None
                # Native builds walk up to .execute. The CMake provider walks
                # up to a canon. Skip history if those walks can disagree.
                cmake = (folder / "CMakeLists.txt").exists()
                if cmake and not canon:
                    return None
                if not managed and not cmake and any(
                        (parent / ".execute").is_dir() for parent in folder.parents):
                    return None
                return folder
            # A nested project may select its own driver. Don't credit its
            # result to an enclosing checkout when Home can't identify it.
            if os.path.lexists(folder / ".git") or managed or canon:
                break
    elif len(argv) == 3 and argv[1] == "--project" and argv[2] and not argv[2].startswith("-"):
        root = Path(os.path.abspath(argv[2]))
        if Path(argv[2]).resolve(strict=True) == root and _checkout(root):
            return root
    return None


def _provider():
    scripts = Path(__file__).parent
    if sys.version_info < (3, 9) or not shutil.which("git"):
        return None
    for name in ("home_runs.py", "home_history.py", "vcs_git.py", "vcs-git.sh"):
        source = scripts / name
        if not source.is_file() or source.resolve(strict=True) != source:
            return None
    if not os.access(scripts / "vcs-git.sh", os.X_OK):
        return None
    sys.path.append(str(scripts))
    from home_runs import run
    return run


def main(tool, argv):
    try:
        root = _selection(argv)
        run = _provider() if root is not None else None
    except (OSError, ValueError, ImportError, SyntaxError, RuntimeError):
        run = None
    if run is None:
        os.execv(tool, [tool, *argv])

    # Never retry on a recording failure. The command may already have run.
    event, _ = run(tool, root, argv[0], foreground=True, argv=argv)
    return event["code"]


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), sys.argv[2:]))
