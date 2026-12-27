#!/usr/bin/env -S python3 -I
# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Build the pinned Forge release in Djinn's void and publish it in the local runtime."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile


SCRIPTS = Path(__file__).absolute().parent
EXECUTE = SCRIPTS.parents[2]
GIT = SCRIPTS / "vcs-git.sh"
UPSTREAM = "https://github.com/exec-software/exec-forge.git"
REVISION = "e324b1e6a2fae54d6a4953f2b6038aa5a73f2f38"
VERSION = "0.2.0"
RELEASE_TREE = "ae67d1332559a84f86379359dea40ae53e84762e"
MANIFEST = "f5687043bfa5e207dc7906a9089032d5f20b4926137bf0c9768bf8696065013d"
LOCKFILE = "8107a2f07b390110cb9db7718766540da95e13ab8259b83fe8b5f16d79d42869"


class InstallError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise InstallError(message)


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def provenance(executable):
    return {
        "schema": "djinn.forge.install.v2",
        "origin": UPSTREAM,
        "revision": REVISION,
        "tree": RELEASE_TREE,
        "version": VERSION,
        "sha256": digest(executable),
        "manifestSha256": MANIFEST,
        "cargoLockSha256": LOCKFILE,
    }


def reusable(binary, metadata):
    for path in (binary, metadata):
        if os.path.lexists(path):
            info = path.lstat()
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                    "refusing an unsafe runtime file or link")
    if not binary.exists() or not metadata.exists() or not os.access(binary, os.X_OK):
        return False
    if metadata.stat().st_size > 8192:
        return False
    try:
        record = json.loads(metadata.read_bytes())
    except (ValueError, RecursionError):
        return False
    return record == provenance(binary)


def copy_package(git, repo, package):
    """Build only pinned blobs. Checkout filters and ignored files cannot change the input."""
    listing = git("-C", repo, "ls-tree", "-rz", "--full-tree", RELEASE_TREE, "--",
                  "Cargo.toml", "Cargo.lock", "src")
    require(listing.endswith(b"\0"), "missing Forge package sources")
    package.mkdir()
    for row in listing[:-1].split(b"\0"):
        header, raw = row.split(b"\t", 1)
        mode, kind, oid = header.split()
        name = Path(os.fsdecode(raw))
        require(kind == b"blob" and mode in (b"100644", b"100755")
                and not name.is_absolute() and ".." not in name.parts
                and (name.parts[0] == "src" or str(name) in ("Cargo.toml", "Cargo.lock")),
                "unexpected entry in the Forge package")
        dest = package / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as stream:
            stream.write(git("-C", repo, "cat-file", "blob", oid))
            os.fchmod(stream.fileno(), int(mode, 8) & 0o777)


def checkout(work, source):
    """Resolve a pinned release directly from the clone, without checking out its worktree."""
    require(GIT.is_file() and not GIT.is_symlink() and os.access(GIT, os.X_OK),
            "expected the executable vcs-git.sh beside the installer")
    repo = work / "source"
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CEILING_DIRECTORIES=str(work.parent), GIT_NO_LAZY_FETCH="1",
               GIT_ALLOW_PROTOCOL="file" if source else "https")
    if source:
        source = source.resolve(strict=True)
        require(source.is_dir(), "--source must name a local Git repository")

    def git(*args):
        return subprocess.run(
            [GIT, "-c", "core.hooksPath=/dev/null", "-c", "transfer.fsckObjects=true", *args],
            cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=180, check=True,
        ).stdout

    try:
        git("clone", "--no-local", "--no-checkout", "--no-tags", "--no-recurse-submodules",
            "--template=", "--", source or UPSTREAM, repo)
        env["GIT_ALLOW_PROTOCOL"] = ""
        revision = git("-C", repo, "rev-parse", "--verify", REVISION + "^{commit}").strip()
        require(revision == REVISION.encode(), "Forge commit did not match the pinned revision")
        tree = git("-C", repo, "rev-parse", "--verify", REVISION + "^{tree}").strip()
        require(tree == RELEASE_TREE.encode(), "Forge source tree did not match the pinned release")
        package = work / "package"
        copy_package(git, repo, package)
    except (OSError, subprocess.SubprocessError) as error:
        raise InstallError("cannot prepare the pinned Forge source, check Git access or use "
                           "--source with a mirror containing the release commit") from error
    return package


def build(work, package, offline):
    manifest = package / "Cargo.toml"
    require(digest(manifest) == MANIFEST and digest(package / "Cargo.lock") == LOCKFILE,
            "the pinned Cargo manifest or lockfile did not match")
    target = work / "target"
    command = [
        "cargo", "build", "--release", "--locked", "--bin", "exec-forge",
        "--manifest-path", manifest, "--target-dir", target,
    ]
    if offline:
        command.append("--offline")
    try:
        # Cargo searches for .cargo/config above its working directory. Keep
        # project-local overrides out of this installation's compiler invocation.
        with tempfile.TemporaryDirectory(prefix="djinn-cargo-", dir="/tmp") as cwd:
            subprocess.run(command, cwd=cwd, stdin=subprocess.DEVNULL, check=True, timeout=1800)
    except (OSError, subprocess.SubprocessError) as error:
        raise InstallError(
            "locked Forge build failed; check Cargo and the dependency cache"
        ) from error
    binary = target / "release/exec-forge"
    require(binary.is_file() and not binary.is_symlink() and os.access(binary, os.X_OK),
            "Cargo did not produce an executable")
    return binary


def verify(binary, work):
    probe = work / "probe"
    probe.mkdir()
    home = work / "probe-home"
    home.mkdir(mode=0o700)

    def run(*args):
        return subprocess.run(
            [binary, *args], cwd=probe, stdin=subprocess.DEVNULL,
            env={"HOME": str(home), "PATH": os.defpath},
            capture_output=True, check=True, timeout=20,
        ).stdout.strip()

    try:
        require(run("--version") == f"exec-forge {VERSION}".encode(),
                "unexpected Forge executable version")
        run("init")
        require(run("status") == b"working tree clean", "Forge failed a clean project check")
    except (OSError, subprocess.SubprocessError) as error:
        raise InstallError("Forge executable verification failed") from error


def install(args, folder, void):
    binary = folder / "exec-forge"
    metadata = folder / "exec-forge.json"
    if reusable(binary, metadata):
        print(f"Forge {VERSION} verified in the local runtime ({REVISION[:12]})")
        return
    require(not args.offline or args.source,
            "no verified local Forge installation; use --source with --offline")
    print(f"Building exec-forge {VERSION} from {REVISION}", flush=True)
    with tempfile.TemporaryDirectory(prefix="forge-", dir=void) as temporary:
        work = Path(temporary)
        package = checkout(work, args.source)
        artifact = build(work, package, args.offline)
        # Publish only the verified copy, on the same filesystem as its destination.
        with tempfile.TemporaryDirectory(prefix=".forge-", dir=folder) as pending:
            staged = Path(pending) / binary.name
            record = Path(pending) / metadata.name
            shutil.copyfile(artifact, staged)
            staged.chmod(0o755)
            verify(staged, work)
            record.write_text(json.dumps(provenance(staged), indent=2) + "\n", encoding="utf-8")
            record.chmod(0o644)
            os.replace(staged, binary)
            os.replace(record, metadata)
    print(f"Installed exec-forge {VERSION} in .execute/djinn-runtime/bin")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, help="clone from a local Git mirror of the pin")
    parser.add_argument("--offline", action="store_true", help="use the local Cargo cache only")
    args = parser.parse_args()
    # A cached native executable alone cannot support Djinn's object gate.
    require(sys.version_info >= (3, 9), "Python 3.9 or later is required")
    try:
        import ctypes
        import yaml
        ctypes.CDLL("libzstd.so.1")
    except (ImportError, OSError) as error:
        raise InstallError("Forge object checks require PyYAML in python3 -I and libzstd.so.1") from error
    void = EXECUTE / "djinn-void"
    runtime = EXECUTE / "djinn-runtime"
    folder = runtime / "bin"
    require(EXECUTE.resolve() == EXECUTE and EXECUTE.is_dir(), "unsafe project path")
    for path in (void, runtime, folder):
        path.mkdir(mode=0o700, exist_ok=True)
        require(stat.S_ISDIR(path.lstat().st_mode), "runtime and void must be real directories")
    fd = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        install(args, folder, void)
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        main()
    except InstallError as error:
        sys.exit(f"install-forge: {error}")
    except OSError as error:
        sys.exit(f"install-forge: local file operation failed ({error.strerror})")
