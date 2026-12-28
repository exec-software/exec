# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Release checks using temporary projects, the shipped parser and local Git tags."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
TOOL = HERE.parents[2] / "djinn.an"
sys.path.append(str(HERE))
from home_release import release


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn release ")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.root = self.folder / "sample project"
        self.root.mkdir()
        self.doc = self.root / "djinn.sample.nildata"
        env = dict(PATH=os.environ["PATH"], HOME=tmp.name, GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")
        env_patch = patch.dict(os.environ, env, clear=True)
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def git(self, *args):
        return subprocess.check_output([HERE / "vcs-git.sh", "-C", self.root, *args],
                                       stderr=subprocess.PIPE, timeout=10).decode().strip()

    def manifest(self, version, driver="nil", path=None):
        fields = ['nildata 1', 'object', '  schema is "djinn.project.v1"',
                  '  name is "sample"', f'  version is "{version}"']
        if driver == "rust":
            fields += ['  tags is an array', '    item is "rust"', '  end array']
        elif driver != "nil":
            fields += ['  build is an object', f'    driver is "{driver}"']
            if path is not None:
                fields.append(f'    versionFile is "{path}"')
            fields.append("  end object")
        self.doc.write_text("\n".join(fields + ["end object", ""]))

    def read(self, revision=""):
        return release(TOOL, self.root, revision)

    def test_unmanaged_invalid_and_missing_are_distinct(self):
        self.assertEqual(self.read(), dict(version="", driver="", state="unmanaged", tagged=None))
        self.doc.write_text("invalid input")
        self.assertEqual(self.read()["state"], "invalid")
        self.manifest("arbitrary-local-value")
        self.assertEqual(self.read(), dict(version="", driver="", state="invalid", tagged=None))
        self.manifest("v1", "unknown")
        self.assertEqual(self.read()["state"], "invalid")
        self.assertEqual(release(TOOL, self.folder / "missing", "")["state"], "unavailable")
        self.assertEqual(release(self.folder / "missing", self.root, "")["state"], "unavailable")

    def test_managed_rolling_schemes_and_unchanged_file_cache(self):
        self.manifest("v2-rc.3")
        stamp = self.doc.stat()
        number = self.root / "version"
        number.write_bytes(b"v2-rc.3\n")
        self.assertEqual(self.read(),
                         dict(version="v2-rc.3", driver="nil", state="matched", tagged=None))
        with patch("home_release.subprocess.run", side_effect=AssertionError("unexpected reparse")):
            self.assertEqual(self.read()["state"], "matched")
            number.write_bytes(b"v2-rc.3\r\n")
            self.assertEqual(self.read()["state"], "mismatch")
        self.manifest("v3-rc.3")
        os.utime(self.doc, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertEqual(self.read()["version"], "v3-rc.3")
        self.manifest("v3-rc.0")
        self.assertEqual(self.read()["state"], "invalid")
        self.manifest("v1.0.0")
        self.assertEqual(self.read()["state"], "invalid")
        self.manifest("v3")
        number.unlink()
        self.assertEqual(self.read()["state"], "invalid")

    def test_rust_tag_uses_semver_and_never_runs_cargo_or_project_code(self):
        self.manifest("v0.2.0", "rust")
        (self.root / "version").write_text("v0.2.0")
        (self.root / "Cargo.toml").write_text('[package]\nversion = "0.2.0"\n')
        for name in ("djinn", "cargo"):
            script = self.root / name
            script.write_text("#!/bin/sh\ntouch invoked\nexit 1\n")
            script.chmod(0o755)
        os.environ["PATH"] = str(self.root) + os.pathsep + os.environ["PATH"]
        self.assertEqual(self.read(),
                         dict(version="v0.2.0", driver="rust", state="matched", tagged=None))
        self.assertFalse((self.root / "invoked").exists())
        self.manifest("v2", "rust")
        self.assertEqual(self.read()["state"], "invalid")

    def test_cmake_preserves_uppercase_semver_and_rejects_duplicate_files(self):
        self.manifest("v1.0.0", "cmake")
        number = self.root / "VERSION"
        number.write_text("1.0.0\n")
        self.assertEqual(self.read()["state"], "matched")
        (self.root / "version").write_text("v1.0.0")
        self.assertEqual(self.read()["state"], "invalid")
        number.unlink()
        (self.root / "version").write_text("1.0.0")
        self.assertEqual(self.read()["state"], "mismatch")
        self.manifest("v1-rc.1", "cmake-unit")
        (self.root / "version").write_text("v1-rc.1")
        self.assertEqual(self.read()["state"], "matched")

    def test_external_versions_only_follow_declared_regular_files(self):
        self.manifest("v3", "project")
        (self.root / "djinn.execute.nildata").write_text("starter policy")
        (self.root / "version").write_text("unrelated")
        self.assertEqual(self.read()["state"], "matched")
        self.manifest("v3", "project-unit", "meta/RELEASE")
        path = self.root / "meta/RELEASE"
        path.parent.mkdir()
        path.write_text("3\n")
        self.assertEqual(self.read()["state"], "matched")
        path.write_text("4\n")
        self.assertEqual(self.read()["state"], "mismatch")
        path.unlink()
        outside = self.folder / "outside"
        outside.write_text("3\n")
        path.symlink_to(outside)
        self.assertEqual(self.read()["state"], "invalid")
        self.manifest("v3", "project", "../outside")
        self.assertEqual(self.read()["state"], "invalid")
        self.assertFalse((self.root / ".execute").exists())

    def test_local_tags_must_peel_to_the_current_revision(self):
        self.git("init", "--quiet", "--template=", "--initial-branch=main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.manifest("v1", "project")
        self.git("add", self.doc.name)
        self.git("commit", "-qm", "First")
        first = self.git("rev-parse", "HEAD")
        self.git("branch", "v1")
        self.git("branch", "refs/tags/v1")
        self.assertIs(self.read(first)["tagged"], False)
        self.git("tag", "v1")
        self.assertTrue(self.read(first)["tagged"])
        self.git("commit", "--allow-empty", "-qm", "Second")
        second = self.git("rev-parse", "HEAD")
        self.assertIsNone(self.read(first)["tagged"])
        self.assertFalse(self.read(second)["tagged"])
        self.git("tag", "-d", "v1")
        self.git("tag", "-a", "v1", "-m", "Release")
        self.assertTrue(self.read(second)["tagged"])
        self.assertEqual(self.git("status", "--porcelain"), "")


if __name__ == "__main__":
    unittest.main()
