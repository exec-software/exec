# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Disposable local Git histories and a fake Cargo build. No network or credentials."""

from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).with_name("install-forge.py")
SPEC = importlib.util.spec_from_file_location("forge_installer", SCRIPT)
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


def executable(path, commands):
    path.write_text("#!/bin/sh\nset -eu\n" + commands, encoding="utf-8")
    path.chmod(0o755)


class ForgeInstallerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn installer ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        execute = self.home / ".execute"
        execute.mkdir()
        self.void = execute / "djinn-void"
        self.runtime = execute / "djinn-runtime"
        self.binary = self.runtime / "bin/exec-forge"
        self.record = self.binary.with_suffix(".json")
        self.source = self.home / "local mirror"
        (self.source / "src").mkdir(parents=True)
        self.log = self.home / "operations"
        git_env = {
            "HOME": str(self.home), "PATH": "/usr/bin:/bin", "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CEILING_DIRECTORIES": str(self.home),
            "GIT_ALLOW_PROTOCOL": "file",
        }

        def git(*args):
            return subprocess.run(
                [installer.GIT, "-C", self.source, *args], env=git_env, stdin=subprocess.DEVNULL,
                capture_output=True, check=True, timeout=15,
            ).stdout

        git("init", "--quiet", "--template=", "--initial-branch=main")
        git("config", "user.name", "Fixture")
        git("config", "user.email", "fixture@example.invalid")
        manifest = b'[package]\nname = "exec-forge"\nversion = "0.2.0"\n[dependencies]\n'
        (self.source / "Cargo.toml").write_bytes(manifest.replace(b"0.2.0", b"0.1.0"))
        (self.source / "Cargo.lock").write_bytes(b"base fixture lock\n")
        (self.source / "src/main.rs").write_text("fn main() {}\n")
        git("add", "--", "src", "Cargo.toml", "Cargo.lock")
        git("commit", "-qm", "Earlier release")
        self.older = self.home / "older release.git"
        git("clone", "--no-local", "--bare", "--template=", "--", self.source, self.older)
        (self.source / "Cargo.toml").write_bytes(manifest)
        (self.source / "Cargo.lock").write_bytes(b"release fixture lock\n")
        (self.source / "src/main.rs").write_bytes(b"mod release;\nfn main() { release::run(); }\n")
        (self.source / "src/release.rs").write_bytes(b"pub fn run() {}\n\n")
        (self.source / "unrelated.md").write_text("excluded from build\n")
        git("add", "--", "src", "Cargo.toml", "Cargo.lock", "unrelated.md")
        git("commit", "-qm", "Candidate with identical source")
        self.candidate = self.home / "candidate.git"
        git("clone", "--no-local", "--bare", "--template=", "--", self.source, self.candidate)
        git("commit", "--allow-empty", "-qm", "Release")
        revision = git("rev-parse", "HEAD").decode().strip()
        tree = git("write-tree").decode().strip()
        self.release = self.home / "release.git"
        git("clone", "--no-local", "--bare", "--template=", "--", self.source, self.release)
        expected = self.home / "expected"
        shutil.copytree(self.source / "src", expected / "src")
        for name in ("Cargo.toml", "Cargo.lock"):
            shutil.copyfile(self.source / name, expected / name)
        # The working mirror has advanced. Only the pinned commit may supply build inputs.
        (self.source / "src/main.rs").write_text("fn main() {}\n")
        git("commit", "-qam", "Later revision")
        self.latest = git("rev-parse", "HEAD").decode().strip()
        transport = self.home / "vcs-git.sh"
        executable(transport, '''
test "$1" = -c
test "$2" = core.hooksPath=/dev/null
test -z "${GIT_INDEX_FILE-}"
case " $* " in
    *" clone "*)
        test "$GIT_ALLOW_PROTOCOL" = file
        echo clone >> "$TRACE" ;;
    *" fetch "*|*" pull "*) exit 1 ;;
    *) test "$GIT_ALLOW_PROTOCOL" = "" ;;
esac
exec "$REAL_GIT" "$@"
''')
        executable(self.home / "cargo", '''
echo build >> "$TRACE"
test "$1 $2 $3" = "build --release --locked"
test "$4 $5 $6" = "--bin exec-forge --manifest-path"
test "$8" = --target-dir
test "${10}" = --offline
pkg="${7%/*}"
test ! -e "$pkg/.git"
test ! -e "$pkg/unrelated.md"
for f in Cargo.toml Cargo.lock src/main.rs src/release.rs; do
    cmp "$pkg/$f" "$RELEASE/$f" || exit 1
done
test -z "${FAIL_BUILD-}"
mkdir -p "$9/release"
sed -e "s/TEST_VERSION_VALUE/${TEST_VERSION:-0.2.0}/" \
    -e "s/TEST_STATUS_VALUE/${TEST_STATUS:-working tree clean}/" \
    "$FIXTURE" > "$9/release/exec-forge"
chmod 755 "$9/release/exec-forge"
''')
        fixture = self.home / "exec-forge"
        executable(fixture, '''
test -d "$HOME"
test "$HOME" = "${PWD%/*}/probe-home"
case "$1" in
    --version) echo "exec-forge TEST_VERSION_VALUE" ;;
    init) mkdir .exec ;;
    status) test -d .exec && echo "TEST_STATUS_VALUE" ;;
    *) exit 1 ;;
esac
''')
        real_git = installer.GIT
        settings = patch.multiple(
            installer, EXECUTE=execute, GIT=transport, REVISION=revision, RELEASE_TREE=tree,
            MANIFEST=installer.digest(expected / "Cargo.toml"),
            LOCKFILE=installer.digest(expected / "Cargo.lock"),
        )
        settings.start()
        self.addCleanup(settings.stop)
        env = patch.dict(os.environ, {
            **git_env, "PATH": f"{self.home}:/usr/bin:/bin",
            "GIT_INDEX_FILE": "unused", "TRACE": str(self.log),
            "REAL_GIT": str(real_git), "RELEASE": str(expected), "FIXTURE": str(fixture),
        }, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def install(self, with_source=True, *, mirror=None):
        args = [str(SCRIPT), "--offline"]
        if with_source:
            args.extend(["--source", str(mirror or self.source)])
        with patch.object(sys, "argv", args), redirect_stdout(io.StringIO()):
            installer.main()

    def test_verified_install_and_cached_offline_reuse(self):
        self.install()
        inode = self.binary.stat().st_ino
        metadata = json.loads(self.record.read_bytes())
        self.assertEqual(metadata["revision"], installer.REVISION)
        self.assertEqual(metadata["sha256"], installer.digest(self.binary))
        self.assertEqual(metadata["origin"], installer.UPSTREAM)
        self.assertEqual(metadata["tree"], installer.RELEASE_TREE)
        self.assertEqual(metadata["manifestSha256"], installer.MANIFEST)
        self.assertEqual(metadata["cargoLockSha256"], installer.LOCKFILE)
        self.assertEqual(set(metadata), {"schema", "origin", "revision", "tree", "version",
                                         "sha256", "manifestSha256", "cargoLockSha256"})
        self.install(with_source=False)
        self.install()
        self.assertEqual(self.binary.stat().st_ino, inode)
        self.assertEqual(self.log.read_text().splitlines(), ["clone", "build"])
        self.assertEqual(list(self.void.iterdir()), [])

    def test_offline_without_mirror_never_tries_to_clone(self):
        with self.assertRaises(installer.InstallError):
            self.install(with_source=False)
        self.assertFalse(self.log.exists())

    def test_bare_mirror_installs_the_pinned_release(self):
        self.install(mirror=self.release)
        self.assertTrue(installer.reusable(self.binary, self.record))
        self.assertEqual(self.log.read_text().splitlines(), ["clone", "build"])
        self.assertEqual(list(self.void.iterdir()), [])

    def test_rollback_or_same_tree_at_another_commit_cannot_replace_runtime(self):
        self.install(mirror=self.release)
        previous = self.binary.read_bytes()
        self.record.write_text("{}")  # Force a rebuild while retaining the previous executable.
        for mirror in (self.older, self.candidate):
            with self.subTest(mirror=mirror.name):
                with self.assertRaisesRegex(installer.InstallError, "pinned Forge source"):
                    self.install(mirror=mirror)
                self.assertEqual(self.binary.read_bytes(), previous)
                self.assertEqual(self.record.read_text(), "{}")
                self.assertEqual(list(self.void.iterdir()), [])
        self.assertEqual(self.log.read_text().splitlines(), ["clone", "build", "clone", "clone"])

    def test_wrong_commit_tree_or_cargo_hash_is_refused_before_build(self):
        for key, value, message in (("REVISION", self.latest, "source tree"),
                                    ("RELEASE_TREE", "0" * 40, "source tree"),
                                    ("MANIFEST", "0" * 64, "manifest or lockfile"),
                                    ("LOCKFILE", "0" * 64, "manifest or lockfile")):
            with self.subTest(key=key), patch.object(installer, key, value):
                with self.assertRaisesRegex(installer.InstallError, message):
                    self.install()
        self.assertNotIn("build", self.log.read_text())
        self.assertFalse(self.binary.exists())
        self.assertEqual(list(self.void.iterdir()), [])

    def test_modified_provenance_is_not_an_offline_cache_hit(self):
        self.install()
        saved = json.loads(self.record.read_bytes())
        for key in ("revision", "tree", "manifestSha256", "cargoLockSha256", "origin", "extra"):
            with self.subTest(key=key):
                self.record.write_text(json.dumps({**saved, key: "changed"}))
                with self.assertRaisesRegex(installer.InstallError, "no verified local"):
                    self.install(with_source=False)
        self.assertEqual(self.log.read_text().splitlines(), ["clone", "build"])

    def test_failed_rebuild_never_replaces_existing_files(self):
        self.install()
        self.record.write_text("{}")
        inode = self.binary.stat().st_ino
        for options in ({"FAIL_BUILD": "yes"}, {"TEST_VERSION": "9"}, {"TEST_STATUS": "bad"}):
            with patch.dict(os.environ, **options):
                with self.assertRaises(installer.InstallError):
                    self.install()
            self.assertEqual(self.binary.stat().st_ino, inode)
            self.assertEqual(self.record.read_text(), "{}")
            self.assertEqual(list(self.void.iterdir()), [])

    def test_changed_binary_is_never_executed_as_a_cache_probe(self):
        self.install()
        executable(self.binary, 'echo changed >> "$TRACE"\n')
        with self.assertRaises(installer.InstallError):
            self.install(with_source=False)
        self.install()
        self.assertNotIn("changed", self.log.read_text())
        self.assertEqual(json.loads(self.record.read_bytes())["sha256"],
                         installer.digest(self.binary))

    def test_refuses_symlinked_directories_and_destinations(self):
        outside = self.home / "unrelated"
        outside.mkdir()
        self.runtime.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(installer.InstallError):
            self.install()
        self.assertEqual(list(outside.iterdir()), [])
        self.runtime.unlink()
        self.binary.parent.mkdir(parents=True)
        self.binary.symlink_to(outside / "target")
        with self.assertRaises(installer.InstallError):
            self.install()
        self.assertTrue(self.binary.is_symlink())
        self.assertEqual(list(outside.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
