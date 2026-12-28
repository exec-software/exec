# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Exercise Djinn CI against real NIL package locks and a disposable local Git origin."""

import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
KIT = HERE.parents[3]
DJINN = KIT / ".execute/djinn.an"
SDK = runpy.run_path(str(HERE / "sdk_fixture.py"))["fixture_sdk"]()
NILBUILD = (SDK / "build/bin" if (SDK / "build/bin").is_dir() else SDK) / "nilbuild"
CANON = """nildata 1
object
  schema is "djinn.project.v1"
  name is "sample"
  version is "v1-rc.1"
  tags is an array
    item is "matrix"
  end array
end object
"""
PACKAGE = """nildata 1
object
  schema is "nil.package.v1"
  name is "arithmetic"
  importPaths is an array
    item is "src"
  end array
end object
"""
APPLICATION = """nildata 1
object
  schema is "nil.project.v1"
  name is "sample"
  entry is "src/main.matrix"
  outputDirectory is "build"
  dependencies is an array
    item is an object
      name is "arithmetic"
      git is "../local package"
      tag is "{tag}"
    end object
  end array
end object
"""
MAIN = """book sample

read everything from arithmetic

note suite "package"
resolved-answer begin test
    expect (answer with nothing) equals 42
end test

main returns number begin paragraph
    give 0
end paragraph
"""


@unittest.skipUnless(NILBUILD.is_file(), "set NIL_SDK to a built NIL SDK with package support")
class LockedNilPackages(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn package ci ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.cache = self.home / "isolated cache"
        self.origin = self.home / "local package"
        self.root = self.home / "managed app"
        self.env = {
            "HOME": str(self.home), "TMPDIR": str(self.home), "PATH": os.defpath,
            "NIL_SDK": str(SDK), "NIL_PACKAGE_CACHE": str(self.cache),
            "GIT_ALLOW_PROTOCOL": "file", "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CEILING_DIRECTORIES": str(self.home),
        }
        (self.origin / "src").mkdir(parents=True)
        (self.origin / "nil.package.nildata").write_text(PACKAGE)
        self.git("init", "--quiet", "--template=", "--initial-branch=main", "--object-format=sha1")
        self.git("config", "--local", "user.name", "Package fixture")
        self.git("config", "--local", "user.email", "fixture@example.invalid")
        self.pins = {}
        for tag, expression in (("v1", "42"), ("v2", "40 plus 2")):
            (self.origin / "src/arithmetic.matrix").write_text(
                "book arithmetic\npublic answer returns number begin paragraph\n"
                f"    give {expression}\nend paragraph\n"
            )
            self.git("add", "--", "src", "nil.package.nildata")
            self.git("commit", "--quiet", "-m", tag)
            self.git("tag", tag)
            self.pins[tag] = self.git("rev-parse", "HEAD").strip()

        for folder in ("src", ".execute/djinn-runtime/warehouse", ".execute/djinn-hoard"):
            (self.root / folder).mkdir(parents=True)
        (self.root / "license").write_text("Execute Software\n")
        (self.root / "version").write_text("v1-rc.1\n")
        (self.root / "djinn.sample.nildata").write_text(CANON)
        (self.root / "src/main.matrix").write_text(MAIN)
        self.manifest = self.root / "nil.project.nildata"
        self.lock = self.root / "nil.lock.nildata"

    def git(self, *args):
        return subprocess.run(
            [HERE / "vcs-git.sh", "-C", self.origin, *args], env=self.env, cwd=self.home,
            stdin=subprocess.DEVNULL, check=True, capture_output=True, text=True, timeout=20,
        ).stdout

    def run_ci(self, *, locked):
        result = subprocess.run(
            [DJINN, "ci", "--project", self.root], cwd=self.home, env=self.env,
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120,
        )
        output = result.stdout + result.stderr
        stages = [line for line in output.splitlines() if line.startswith("djinn ci: nil ")]
        if locked:
            self.assertEqual(result.returncode, 0, output[:1500])
            self.assertIn("1 passed", output)
            self.assertEqual(stages, ["djinn ci: nil " + step for step in ("check", "test", "build")])
            # The split SDK defaults to a bundled VM program. Older SDKs
            # report a loose module. Check the exact artifact nilbuild announced.
            program = self.root / "build" / ("sample.exe" if os.name == "nt" else "sample")
            module = self.root / "build/sample.nil"
            announced = [path for path in (program, module) if str(path) in output.splitlines()]
            self.assertEqual(len(announced), 1, output[:1500])
            artifact, = announced
            self.assertTrue(artifact.is_file())
            self.assertGreater(artifact.stat().st_size, 0)
            if artifact == program:
                self.assertTrue(os.access(program, os.X_OK))
                subprocess.run([program], env=self.env, cwd=self.home, check=True,
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
        else:
            self.assertNotEqual(result.returncode, 0, output[:1500])
            self.assertIn("nilbuild fetch", output)
            self.assertEqual(stages, ["djinn ci: nil check"])
        self.assertNotIn("nilbuild: fetching", output)
        self.assertFalse((self.root / "nil.lock.nildata.tmp").exists())

    def lock_state(self):
        if not self.lock.exists():
            return None
        info = self.lock.stat()
        return self.lock.read_bytes(), info.st_ino, info.st_mtime_ns

    def test_only_explicit_fetch_resolves_missing_and_stale_locks(self):
        for tag in ("v1", "v2"):
            with self.subTest(tag=tag):
                self.manifest.write_text(APPLICATION.format(tag=tag))
                before = self.lock_state()
                if tag == "v1":
                    self.assertIsNone(before)
                else:
                    self.assertIn(self.pins["v1"].encode(), before[0])
                self.run_ci(locked=False)
                self.assertEqual(self.lock_state(), before)
                self.assertFalse((self.cache / "git" / self.pins[tag]).exists())
                fetched = subprocess.run(
                    [NILBUILD, "fetch", "--project", self.manifest, "--sdk", SDK],
                    cwd=self.home, env=self.env, stdin=subprocess.DEVNULL, capture_output=True,
                    text=True, timeout=60,
                )
                self.assertEqual(fetched.returncode, 0, (fetched.stdout + fetched.stderr)[:1500])
                resolved = self.lock_state()
                self.assertIn(self.pins[tag].encode(), resolved[0])
                self.assertTrue((self.cache / "git" / self.pins[tag] / "src/arithmetic.matrix").is_file())
                self.run_ci(locked=True)
                self.assertEqual(self.lock_state(), resolved)


if __name__ == "__main__":
    unittest.main()
