# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Native Forge history carried by Git. Git's audited index is the snapshot input."""

import ctypes
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import stat
import tempfile

from vcs_git import Git, Refused, audited_text, local_path, require, run
from vcs_objects import read_object, read_path

BINARY = Path(__file__).resolve().parents[3] / "djinn-runtime/bin/exec-forge"
HEAD = ".exec/refs/HEAD"
TIP = ".exec/refs/heads/main"
SEED = b"ref: heads/main\n"


def runtime():
    reason = "verified Forge runtime required, run setup.sh from the trusted starter"
    record = BINARY.with_suffix(".json")
    installer = Path(__file__).with_name("install-forge.py")
    require(BINARY.resolve() == BINARY and installer.resolve() == installer and installer.is_file(), reason)
    # Use the installer's exact source pin, lockfile and binary checks on every launch.
    checks = runpy.run_path(str(installer))
    try:
        require(checks["reusable"](BINARY, record), reason)
    except checks["InstallError"]:
        raise Refused(reason) from None
    return BINARY


def native(work, *args, reason="native Forge command failed"):
    # Inspection can run in a real checkout. Its parent must never become HOME.
    with tempfile.TemporaryDirectory(prefix="djinn-forge-home-") as home:
        env = {"HOME": home, "PATH": "/usr/bin:/bin", "LC_ALL": "C"}
        return run([runtime(), *args], work, env, timeout=600, reason=reason).stdout


def path_at(root, name):
    path = root / name
    require(path.resolve() == path, "linked Forge storage is not supported")
    return path


def read_ref(root, name, limit):
    path = path_at(root, name)
    if not os.path.lexists(path):
        return None
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_size <= limit and info.st_nlink == 1,
            "invalid Forge reference")
    return path.read_bytes()


def tip(root):
    require(read_ref(root, HEAD, len(SEED)) == SEED, "expected a Forge main repository")
    data = read_ref(root, TIP, 65)
    if data is None:
        return None
    require(re.fullmatch(rb"[0-9a-f]{64}\n", data), "invalid Forge main revision")
    return data[:-1].decode("ascii")


def object_name(oid):
    return f".exec/objects/{oid[:2]}/{oid}"


def obj(root, oid, expected):
    kind, result = read_path(root / object_name(oid), oid)
    require(kind == expected, "unexpected Forge object kind")
    return result


def tree(root, revision, reachable=None):
    """Map each file to its mode and content hash, optionally collecting object IDs."""
    if not revision:
        return {}
    commit = obj(root, revision, "commit")
    paths = {}
    todo = [("", commit["tree"])]
    seen = set()
    count = 0
    while todo:
        prefix, oid = todo.pop()
        require(len(prefix) < 4096, "Forge snapshot exceeds traversal limits")
        seen.add(oid)
        entries = obj(root, oid, "tree")["entries"]
        # Count every entry, including multiple references to identical subtrees.
        count += len(entries)
        require(count <= 100000, "Forge snapshot exceeds traversal limits")
        for name, entry in entries.items():
            target = entry["object_id"]
            if entry["object_type"] == "tree":
                todo.append((prefix + name + "/", target))
            else:
                data = obj(root, target, "blob")["data"]
                paths[prefix + name] = (entry["mode"], hashlib.sha256(data).digest())
                seen.add(target)
    if reachable is not None:
        reachable.update(seen)
        reachable.add(revision)
    return paths


def identify(root):
    revision = tip(root)
    if revision:
        obj(root, revision, "commit")
    return {"root": str(root), "branch": "main", "revision": revision}


def initialize(root):
    require(not os.path.lexists(root / ".exec"), "refusing to reset existing Forge storage")
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="djinn-forge-init-") as tmp:
        work = Path(tmp) / "repo"
        work.mkdir()
        native(work, "init")
        require(tip(work) is None, "invalid Forge initialization")
        # Forge also creates a config, index and empty directories. Only its
        # symbolic HEAD belongs in a portable, unborn starter repository.
        (root / ".exec").mkdir()
        (root / ".exec/refs").mkdir()
        with (root / HEAD).open("xb") as handle:
            handle.write((work / HEAD).read_bytes())
    return identify(root)


def verify(root):
    """Run read-only native verification without forwarding paths or object contents."""
    report = json.loads(native(root, "--json", "fsck", reason="Forge verification failed"))
    keys = ("reachable", "unreachable", "removed")
    require(isinstance(report, dict)
            and all(type(report.get(key)) is int and report[key] >= 0 for key in keys)
            and report["removed"] == 0, "invalid Forge verification result")
    return {key: report[key] for key in keys}


def export(root, target, revision, tool):
    """Recover into a new directory without touching an existing checkout or metadata."""
    reason = "export requires a new directory outside .git, .exec and .execute with an existing unlinked parent"
    reserved = {".git", ".exec", ".execute"}
    require(target.name not in ("", ".", "..") and not reserved.intersection(target.parts)
            and not os.path.lexists(target) and target.parent.is_dir()
            and not any(p.is_symlink() for p in target.parents), reason)
    dest = target.parent.resolve(strict=True) / target.name
    require(not reserved.intersection(dest.parts), reason)
    require(revision.strip(), "expected a Forge revision")
    audited_text(tool, os.fsencode(revision))
    audited_text(tool, os.fsencode(dest))
    # The native tool can fail even after writing the export (for example,
    # when syncing it). Publish only after a successful, checked response.
    with tempfile.TemporaryDirectory(prefix=".djinn-export-", dir=dest.parent) as scratch:
        pending = Path(scratch) / "files"
        response = json.loads(native(root, "--json", "export", "--revision=" + revision, "--", pending,
                                     reason="Forge export failed, check the revision and object store"))
        require(isinstance(response, dict) and response.get("destination") == str(pending)
                and not pending.is_symlink() and pending.is_dir(), "invalid Forge export result")
        # On Linux rename(2) can replace an empty directory created while we
        # were exporting. RENAME_NOREPLACE makes the final check atomic.
        rename = getattr(ctypes.CDLL(None), "renameat2", None)
        require(rename is not None, "export requires Linux renameat2 support")
        at_fdcwd, no_replace = -100, 1
        require(rename(at_fdcwd, os.fsencode(pending), at_fdcwd, os.fsencode(dest), no_replace) == 0,
                "could not publish the export without overwriting a destination")
    return {"destination": str(dest)}


def history(root, limit, path):
    current = tip(root)
    commits = []
    visited = set()
    while current and len(commits) < limit:
        require(current not in visited, "invalid Forge ancestry")
        visited.add(current)
        item = obj(root, current, "commit")
        parents = item["parents"]
        previous = parents[0] if parents else None
        if not path or tree(root, current).get(path) != tree(root, previous).get(path):
            # The JSON contract uses seconds. Older Python versions reject
            # nanosecond fractions written by the native Rust implementation.
            seconds = item["author"]["timestamp"].removesuffix("Z").partition(".")[0]
            stamp = datetime.fromisoformat(seconds + "+00:00")
            commits.append({"revision": current, "parents": parents, "timestamp": int(stamp.timestamp()),
                            "author": item["author"]["name"], "subject": item["message"].partition("\n")[0]})
        current = previous
    return {"commits": commits}


def materialize(git, files, work=None):
    """Use only the audited index, including its executable bits and exact names."""
    contents = {}
    for name, (mode, oid) in files.items():
        if name.startswith(".exec/"):
            continue
        require(not any(c in name for c in "\r\n\\")
                and not {".git", ".exec", "..", "."}.intersection(Path(name).parts)
                and local_path(name) == name, "path cannot be represented in Forge")
        name.encode("utf-8")
        data = git.blob(oid)
        file_mode = int(mode, 8)
        contents[name] = (file_mode, hashlib.sha256(data).digest())
        if work:
            dest = work / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as stream:
                stream.write(data)
                os.fchmod(stream.fileno(), stat.S_IMODE(file_mode))
    return contents


def status(git):
    before = tree(git.root, tip(git.root))
    after = materialize(git, git.staged_files())
    changes = []
    for name in sorted(before.keys() | after.keys()):
        if before.get(name) != after.get(name):
            state = "deleted" if name not in after else "added" if name not in before else "modified"
            changes.append({"path": name, "state": state, "staged": True})
    return {**identify(git.root), "changes": changes, "source": "git-index",
            "executableModesNotPreserved": 0}


def publish(root, name, data, *, replace=False):
    dest = path_at(root, name)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as pending:
        path = Path(pending.name)
        try:
            pending.write(data)
            pending.flush()
            os.fsync(pending.fileno())
            if replace:
                os.replace(path, dest)
            else:
                os.link(path, dest)
        finally:
            path.unlink(missing_ok=True)


def snapshot(git, message):
    """Use native Forge for serialization and commits, then check its entire output."""
    require(message.strip() and len(message.encode()) < 65536, "expected a nonempty snapshot message")
    audited_text(git.tool, message.encode())
    root = git.root
    previous = tip(root)
    require(not os.path.lexists(root / ".exec/index"), "finish native Forge staging before snapshotting")
    with tempfile.TemporaryDirectory(prefix="djinn-forge-") as tmp:
        work = Path(tmp) / "repo"
        work.mkdir()
        native(work, "init")
        changed = []
        written = []
        revision = None

        def expose():
            # The prospective Git index has passed its own full audit by now.
            require(tip(root) == previous, "Forge main changed during the snapshot")
            for name in changed:
                if name in (HEAD, TIP):
                    continue
                dest = path_at(root, name)
                if dest.exists():
                    require(dest.is_file() and dest.read_bytes() == (work / name).read_bytes(),
                            "unexpected contents at an existing object address")
                    continue
                publish(root, name, (work / name).read_bytes())
                written.append(name)
            publish(root, TIP, (work / TIP).read_bytes(), replace=bool(previous))
            written.append(TIP)

        try:
            with git.pending_index(before_publish=expose):
                git.gate()
                files = git.staged_files()
                require(not git.output("diff", "--no-ext-diff", "--no-textconv", "--name-only",
                                        "-z", "--", ".exec"), "unstaged changes to Forge history")
                require(not previous or TIP in files, "existing Forge history must be tracked by Git")
                if previous:
                    # Native commit reads the previous commit to compute its parent.
                    old = object_name(previous)
                    require(old in files, "missing parent in Git")
                    obj(root, previous, "commit")
                    for name in (old, TIP):
                        publish(work, name, git.blob(files[name][1]))
                expected = materialize(git, files, work)
                require(expected != tree(root, previous), "no content or mode changes to snapshot")
                # A complete snapshot also stages deletion of the last file. Never
                # fall back to the old path-only index, which lost executable bits.
                native(work, "add", "--snapshot",
                       reason="Forge add --snapshot failed, check paths and install Forge 0.2.0 or later")
                ident = git.output("var", "GIT_AUTHOR_IDENT").decode()
                identity = re.fullmatch(r"(.+) <([^<>]+)> \d+ [+-]\d{4}\n", ident)
                require(identity, "configure Git author identity for Forge snapshots")
                audited_text(git.tool, ident.encode())
                native(work, "commit", "--message=" + message, "--author=" + identity[1],
                       "--email=" + identity[2])
                revision = tip(work)
                require(revision and obj(work, revision, "commit")["parents"] ==
                        ([previous] if previous else []), "Forge parent mismatch")
                reachable = set()
                require(tree(work, revision, reachable) == expected, "Forge tree differs from the Git index")
                # Record only reachable native objects. Forge writes intermediate
                # trees during assembly. They never enter the starter or Git.
                changed = [HEAD, TIP] + sorted(object_name(oid) for oid in reachable)
                updates = bytearray()
                for name in changed:
                    data = (work / name).read_bytes()
                    if name in files and name != TIP:
                        existing = git.blob(files[name][1])
                        if existing != data:
                            # Forge addresses the raw payload. Different zstd builds
                            # can encode it differently. Validate both envelopes
                            # and keep Git's original bytes at this immutable path.
                            digest = Path(name).name
                            require(name != HEAD and
                                    read_object(existing, digest) == read_object(data, digest),
                                    "existing Forge metadata differs")
                            publish(work, name, existing, replace=True)
                        continue
                    oid = git.output("hash-object", "-w", "--stdin", data=data).strip()
                    updates.extend(b"100644 " + oid + b"\t" + name.encode("ascii") + b"\0")
                git.output("update-index", "-z", "--index-info", data=updates)
        except BaseException:
            # Never move an older tip forward if publication failed. Do not
            # remove anything that another process has since changed.
            for name in reversed(written):
                path = path_at(root, name)
                if path.is_file() and path.read_bytes() == (work / name).read_bytes():
                    if name == TIP and previous:
                        publish(root, TIP, (previous + "\n").encode(), replace=True)
                    else:
                        path.unlink()
            raise
        return {"revision": revision, "branch": "main", "parent": previous,
                "gitStaged": True, "files": len(expected), "source": "git-index",
                "executableModesNotPreserved": 0}


def execute(directory, tool, args):
    if args.action == "init":
        return initialize((directory / (args.directory or ".")).resolve())
    root = directory.resolve(strict=True)
    for candidate in (root, *root.parents):
        if os.path.lexists(candidate / ".exec"):
            root = candidate
            break
        if os.path.lexists(candidate / ".git"):
            break
    if args.action in ("verify", "export"):
        require(path_at(root, ".exec").is_dir(), "no Forge repository found")
        if args.action == "verify":
            return verify(root)
        return export(root, directory / args.directory, args.revision, tool)
    if args.action == "identify":
        return identify(root)
    if args.action == "history":
        return history(root, args.limit, local_path(args.path) if args.path else None)
    if args.action in ("commit", "snapshot", "status"):
        git = Git(root, tool)
        require(root == git.root, "Forge and Git must share a worktree root")
        if args.action == "status":
            return status(git)
        return snapshot(git, args.message)
    raise Refused(f"Forge does not support {args.action} through Djinn during Git transport")
