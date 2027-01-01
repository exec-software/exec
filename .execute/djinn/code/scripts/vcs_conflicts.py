# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Read local conflict state from each checkout's own index and operation markers."""

import argparse
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import subprocess

WINDOWS = os.name == "nt"
if WINDOWS and __name__ == "__main__":
    # Isolated Python excludes the script's own directory from the import path.
    import sys
    sys.path.append(str(Path(__file__).resolve().parent))

BACKEND = Path(__file__).with_name("vcs-git.sh").absolute()
ENTRY = re.compile(rb"[0-7]{6} (?:[0-9a-f]{40}|[0-9a-f]{64}) ([123])")
# Index stages 1/2/3 are the base, our side and their side respectively.
STATUS = {
    (1,): "DD", (2,): "AU", (3,): "UA", (1, 2): "UD",
    (1, 3): "DU", (2, 3): "AA", (1, 2, 3): "UU",
}


class Incomplete(Exception):
    """Only constant error codes, never backend text, reach the caller."""


def _linked(info):
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or (WINDOWS and attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _directory(path):
    """Keep lexical parents until after checking every component for links."""
    current = Path(path.anchor) if path.is_absolute() else Path.cwd()
    for part in path.parts[1:] if path.is_absolute() else path.parts:
        if part == "..":
            current = current.parent
        else:
            current = current / part
            info = current.lstat()
            if not stat.S_ISDIR(info.st_mode) or _linked(info):
                raise Incomplete("unsafe-or-invalid-directory")
    return current


def _mode(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if _linked(info):
        raise Incomplete("symlinked-metadata")
    return info.st_mode


def _checkout(directory):
    """Allow invocation from inside a checkout, without following a .git link."""
    for root in (directory, *directory.parents):
        if _mode(root / ".git") is not None:
            return root
    raise Incomplete("not-a-checkout")


def _metadata(root):
    marker = root / ".git"
    mode = _mode(marker)
    if mode is not None and stat.S_ISDIR(mode):
        gitdir = marker
    elif mode is not None and stat.S_ISREG(mode):
        # Linked worktrees and submodules use regular files with gitdir pointers.
        with marker.open("rb") as handle:
            pointer = handle.read(65537)
        if len(pointer) > 65536 or not pointer.startswith(b"gitdir: "):
            raise Incomplete("invalid-gitdir")
        target = pointer[8:].rstrip(b"\r\n")
        if not target or b"\0" in target:
            raise Incomplete("invalid-gitdir")
        gitdir = _directory(root / os.fsdecode(target))
    else:
        raise Incomplete("invalid-gitdir")
    for name in ("HEAD", "index", "commondir", "config", "config.worktree"):
        mode = _mode(gitdir / name)
        if mode is not None and not stat.S_ISREG(mode):
            raise Incomplete("invalid-metadata")
    return gitdir


def _git(root, *args):
    # An inherited index, hook, or worktree override must not direct a scan of
    # multiple projects to the caller's checkout. Never fetch missing objects.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="")
    command = [BACKEND]
    if WINDOWS:
        from vcs_git import Refused, windows_git
        try:
            command = [windows_git(), "--no-replace-objects"]
        except Refused:
            raise Incomplete("git-for-windows-unavailable") from None
        env.update(GIT_TERMINAL_PROMPT="0", GIT_PAGER="cat")
    try:
        result = subprocess.run(
            [*command, "-C", root, "-c", "core.fsmonitor=false", *args],
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, check=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        raise Incomplete("git-read-failed") from None
    return result.stdout


def _unmerged(data):
    """Parse -z output as bytes. Only the first tab belongs to Git's header."""
    if data and not data.endswith(b"\0"):
        raise Incomplete("invalid-index-record")
    paths = {}
    for record in data.split(b"\0")[:-1]:
        header, _, name = record.partition(b"\t")
        match = ENTRY.fullmatch(header)
        if not match or not name:
            raise Incomplete("invalid-index-record")
        stage = int(match[1])
        stages = paths.setdefault(name, set())
        if stage in stages:
            raise Incomplete("duplicate-index-stage")
        stages.add(stage)
    conflicts = []
    for name, stages in paths.items():
        ordered = sorted(stages)
        conflicts.append({
            "path": os.fsdecode(name), "status": STATUS[tuple(ordered)], "stages": ordered,
        })
    return conflicts


def _operation(gitdir):
    for name in ("rebase-merge", "rebase-apply"):
        mode = _mode(gitdir / name)
        if mode is not None:
            if not stat.S_ISDIR(mode):
                raise Incomplete("invalid-operation-state")
            if name == "rebase-apply" and _mode(gitdir / name / "applying") is not None:
                return "am"
            return "rebase"
    for marker, name in (("MERGE_HEAD", "merge"), ("CHERRY_PICK_HEAD", "cherry-pick"),
                         ("REVERT_HEAD", "revert"), ("REBASE_HEAD", "rebase")):
        mode = _mode(gitdir / marker)
        if mode is not None:
            if not stat.S_ISREG(mode):
                raise Incomplete("invalid-operation-state")
            return name
    return None


def _inspect(root):
    gitdir = _metadata(root)
    reported = _git(root, "rev-parse", "--show-toplevel")
    if WINDOWS:
        # Git for Windows spells absolute paths with forward slashes.
        actual = PureWindowsPath(os.fsdecode(reported.rstrip(b"\r\n")))
        matches = reported.endswith(b"\n") and actual == PureWindowsPath(str(root))
    else:
        matches = reported == os.fsencode(root) + b"\n"
    if not matches:
        raise Incomplete("unexpected-worktree")
    conflicts = _unmerged(_git(root, "ls-files", "--unmerged", "--full-name", "-z", "--"))
    operation = _operation(gitdir)
    state = "conflicts" if conflicts else ("pending" if operation else "clear")
    return {
        "root": str(root), "state": state, "operation": operation, "conflicts": conflicts,
    }


def _notify(paths, repositories):
    if WINDOWS:
        return "unavailable"
    if not paths:
        return "not-needed"
    try:
        subprocess.run(
            ["notify-send", "--app-name=Djinn", "--", "Djinn conflict alert",
             f"Unresolved paths: {paths}. Affected checkouts: {repositories}."],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=5, check=True,
        )
    except FileNotFoundError:
        return "unavailable"
    except (OSError, subprocess.SubprocessError):
        return "failed"
    return "sent"


def scan(roots: list[Path], children: bool = False, notify: bool = False):
    """Scan once. Code 1 (incomplete) takes precedence over 2 (conflicts)."""
    records = {}

    def failed(path, error):
        code = str(error) if isinstance(error, Incomplete) else "unreadable-path"
        records[path] = {
            "root": str(path), "state": "incomplete", "operation": None,
            "conflicts": [], "error": code,
        }

    def inspect(root):
        if root not in records:
            try:
                records[root] = _inspect(root)
            except (Incomplete, OSError, ValueError) as error:
                failed(root, error)

    for supplied in roots or [Path(".")]:
        directory = Path(supplied)
        try:
            directory = _directory(directory)
            if not children:
                inspect(_checkout(directory))
                continue
            found = False
            with os.scandir(directory) as listing:
                entries = sorted(listing, key=lambda entry: os.fsencode(entry.name))
            for entry in entries:
                child = directory / entry.name
                try:
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                    if WINDOWS and _linked(entry.stat(follow_symlinks=False)):
                        raise Incomplete("unsafe-or-invalid-directory")
                    if _mode(child / ".git") is not None:
                        found = True
                        inspect(child)
                except (Incomplete, OSError, ValueError) as error:
                    found = True
                    failed(child, error)
            if not found:
                raise Incomplete("no-child-checkouts")
        except (Incomplete, OSError, ValueError) as error:
            failed(directory, error)

    repos = list(records.values())
    conflicts = sum(len(repo["conflicts"]) for repo in repos)
    incomplete = sum(repo["state"] == "incomplete" for repo in repos)
    affected = sum(repo["state"] == "conflicts" for repo in repos)
    report = {
        "backend": "git",
        "state": "incomplete" if incomplete else ("conflicts" if conflicts else "clear"),
        "repositories": repos, "conflictCount": conflicts, "incompleteCount": incomplete,
        "notification": _notify(conflicts, affected) if notify else "disabled",
    }
    return report, 1 if incomplete else (2 if conflicts else 0)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="djinn vcs conflicts")
    parser.add_argument("--children", action="store_true")
    parser.add_argument("--notify", action="store_true")
    parser.add_argument("roots", metavar="DIR", nargs="*", type=Path)
    args = parser.parse_args(argv)
    report, code = scan(args.roots, args.children, args.notify)
    print(json.dumps(report, ensure_ascii=True, separators=(",", ":")))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
