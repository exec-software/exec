# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Exercise the runtime installer using only disposable, offline toolchains."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class RuntimeInstallerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn runtime ")
        self.addCleanup(tmp.cleanup)
        self.workspace = Path(tmp.name)
        execute = self.workspace / "starter kit/.execute"
        self.runtime = execute / "djinn-runtime"
        self.void = execute / "djinn-void"
        self.script = execute / "djinn/code/scripts/install-runtime.sh"
        self.script.parent.mkdir(parents=True)
        self.runtime.mkdir()
        self.void.mkdir()
        for name in ("install-runtime.sh", "vcs-git.sh"):
            shutil.copy(Path(__file__).with_name(name), self.script.parent)
        self.sdk = self.workspace / "exec-nil-framework/.sdk.store/versions/good sdk"
        self.web = self.workspace / "exec-nil-framework-web"
        (self.sdk / "nilstd").mkdir(parents=True)
        (self.sdk / "nilstd/prelude.ny").write_text("fn read_rooted_snapshot\nfn from_bytes\n")
        for name in ("nilbuild", "nilcompiler", "nilinterpreter"):
            tool = self.sdk / name
            tool.write_text("#!/bin/sh\nexit 1\n")
            tool.chmod(0o755)
        (self.web / "src/nilweb").mkdir(parents=True)
        (self.web / "src/nilweb/source").write_text("first")
        self.installed = self.runtime / "nil-web/src/nilweb/source"
        self.receipt = self.runtime / "installed.nildata"

    def install(self, *, ok=True, **options):
        result = subprocess.run([self.script], cwd=self.workspace, stdin=subprocess.DEVNULL,
                                env={"PATH": os.defpath, **options}, timeout=15,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result)

    def test_discovery_and_refresh_preserve_previous_runtime(self):
        (self.sdk.parent / "incomplete").mkdir()
        self.install()
        self.assertTrue(os.access(self.runtime / "nil-sdk/bin/nilbuild", os.X_OK))
        self.assertEqual(self.installed.read_text(), "first")
        self.assertNotIn(str(self.workspace), self.receipt.read_text())
        (self.web / "docs").mkdir()
        (self.web / "docs/guide").write_text("text")
        (self.web / "src/nilweb/source").write_text("second")
        self.install(NIL_SDK=self.sdk, NILWEB=self.web)
        self.assertEqual(self.installed.read_text(), "second")
        self.assertEqual((self.runtime / "nil-web/docs/guide").read_text(), "text")
        backup, = self.void.iterdir()
        self.assertEqual((backup / self.installed.relative_to(self.runtime)).read_text(), "first")
        self.assertTrue((backup / "installed.nildata").is_file())

    def test_explicit_invalid_sources_do_not_fall_back_or_change_anything(self):
        self.install()
        old = self.receipt.read_bytes()
        self.install(ok=False, NIL_SDK=self.workspace / "absent")
        self.install(ok=False, NILWEB=self.workspace / "absent")
        (self.sdk / "nilbuild").unlink()
        self.install(ok=False)
        self.assertEqual(self.receipt.read_bytes(), old)
        self.assertEqual(self.installed.read_text(), "first")
        self.assertEqual(list(self.void.iterdir()), [])

    def test_refuses_links_and_unowned_destinations(self):
        outside = self.workspace / "outside"
        outside.mkdir()
        marker = outside / "keep"
        marker.write_text("untouched")
        for folder in (self.runtime, self.void):
            folder.rmdir()
            folder.symlink_to(outside)
            self.install(ok=False)
            folder.unlink()
            folder.mkdir()
        for link in (self.receipt, self.runtime / "nil-web", self.runtime / "nil-sdk",
                     self.web / "src/nilweb/link"):
            link.symlink_to(marker if link == self.receipt else outside)
            self.install(ok=False)
            link.unlink()
        (self.runtime / "nil-sdk").mkdir()
        self.install(ok=False)
        self.assertTrue((self.runtime / "nil-sdk").is_dir())
        self.assertEqual(list(outside.iterdir()), [marker])
        self.assertEqual(marker.read_text(), "untouched")
        self.assertEqual(list(self.void.iterdir()), [])

    def test_failed_publish_restores_last_installation(self):
        self.install()
        old = self.receipt.read_bytes()
        (self.web / "src/nilweb/source").write_text("second")
        move = self.workspace / "mv"
        move.write_text("""#!/bin/sh
case "$3" in */.install-runtime.lock/nil-web) exit 1 ;; esac
exec /usr/bin/mv "$@"
""")
        move.chmod(0o755)
        self.install(ok=False, PATH=f"{self.workspace}:{os.defpath}")
        self.assertEqual(self.receipt.read_bytes(), old)
        self.assertEqual(self.installed.read_text(), "first")
        self.assertTrue((self.runtime / "nil-sdk/bin/nilbuild").is_file())
        self.assertEqual(list(self.void.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
