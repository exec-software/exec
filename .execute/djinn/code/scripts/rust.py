# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Run Cargo in an audited Rust project with a managed target directory."""

import json
import os
from pathlib import Path
import stat
import subprocess
import sys


def ci(root, expected):
    def cargo(*args, capture=False):
        print(f"djinn ci: cargo {args[0]}", flush=True)
        result = subprocess.run(["cargo", *args], stdout=subprocess.PIPE if capture else None)
        if result.returncode:
            print(f"djinn ci: cargo {args[0]} failed", file=sys.stderr)
            raise SystemExit(result.returncode if result.returncode > 0 else 128 - result.returncode)
        return result.stdout

    raw = cargo("metadata", "--no-deps", "--locked", "--format-version", "1", capture=True)
    try:
        metadata = json.loads(raw)
        if metadata["workspace_root"] != str(root):
            raise SystemExit("djinn ci: Cargo workspace must be rooted in the selected project")
        versions = [pkg["version"] for pkg in metadata["packages"]
                    if pkg["manifest_path"] == str(root / "Cargo.toml")]
    except (ValueError, KeyError, TypeError):
        raise SystemExit("djinn ci: invalid Cargo metadata") from None
    if len(versions) != 1 or not isinstance(versions[0], str) or expected != "v" + versions[0]:
        raise SystemExit("djinn ci: root Cargo package version does not match the project")

    cargo("fmt", "--all", "--", "--check")
    # A workspace may narrow default-members for day-to-day development.
    # CI must still cover every member, including independent libraries.
    cargo("clippy", "--workspace", "--locked", "--all-targets", "--", "-D", "warnings")
    cargo("check", "--workspace", "--locked", "--all-targets")
    cargo("test", "--workspace", "--locked")
    cargo("build", "--workspace", "--locked")


def main():
    root, action, *args = sys.argv[1:]
    if action == "ci":
        if len(args) != 1 or not args[0]:
            raise SystemExit("djinn ci: expected one project version")
    elif action not in ("build", "check", "test", "run") or (args and action != "run"):
        raise SystemExit("djinn rust: unsupported action or options")
    try:
        root = Path(root)
        if not root.is_absolute() or root.resolve(strict=True) != root:
            raise SystemExit("djinn rust: expected an unlinked project directory")
        for name in ("Cargo.toml", "Cargo.lock"):
            path = root / name
            if not path.is_file() or not stat.S_ISREG(path.lstat().st_mode):
                raise SystemExit(f"djinn rust: expected a regular root {name}")
        managed = root / ".execute"
        if not stat.S_ISDIR(managed.lstat().st_mode):
            raise SystemExit("djinn rust: unsafe .execute directory")
        for part in ("djinn-void", "cargo-target"):
            managed /= part
            managed.mkdir(mode=0o700, exist_ok=True)
            if not stat.S_ISDIR(managed.lstat().st_mode):
                raise SystemExit("djinn rust: unsafe managed target directory")
        os.chdir(root)
        # Use one managed location for final artifacts and intermediate files,
        # including with newer Cargo versions that allow separate build dirs.
        os.environ["CARGO_TARGET_DIR"] = str(managed)
        os.environ["CARGO_BUILD_BUILD_DIR"] = str(managed)
        if action == "ci":
            return ci(root, args[0])
        command = ["cargo", action, "--locked", "--manifest-path", str(root / "Cargo.toml"),
                   "--target-dir", str(managed)]
        if action == "run":
            command.extend(["--", *args])
        os.execvp("cargo", command)
    except (OSError, RuntimeError):
        raise SystemExit("djinn rust: check the project paths and Cargo installation") from None
