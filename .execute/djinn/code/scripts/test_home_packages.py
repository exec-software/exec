# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Offline Home package reports and selections against the bundled Djinn CLI."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
DJINN = HERE.parents[2] / "djinn.an"
sys.path.append(str(HERE))
from home_packages import packages, selected_package
from home_projects import report
from test_projects import manifest


class HomePackagesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="home packages ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        env = dict(HOME=temp.name, PATH=os.defpath, XDG_STATE_HOME=str(self.home / "state"),
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="",
                   GIT_CEILING_DIRECTORIES=temp.name, GIT_TERMINAL_PROMPT="0")
        isolated = patch.dict(os.environ, env, clear=True)
        isolated.start()
        self.addCleanup(isolated.stop)
        self.repo = self.home / "work" / "app one"
        (self.repo / "src").mkdir(parents=True)
        self.git("init", "-q", "--template=", "--initial-branch=main")
        (self.repo / ".gitignore").write_text("/.execute/djinn-void/\n")
        (self.repo / "src" / "example.txt").write_text("sample\n")
        self.out = self.repo / ".execute/djinn-void/packages"

    def git(self, *args):
        return subprocess.check_output(
            [HERE / "vcs-git.sh", "-C", self.repo, "-c", "user.name=Local",
             "-c", "user.email=fixture@example.invalid", *args],
            timeout=15, stderr=subprocess.PIPE, text=True,
        ).strip()

    def commit(self):
        self.git("add", "--", ".")
        self.git("commit", "-qm", "Local fixture")

    def row(self):
        row, = packages(DJINN, report(DJINN, [], [self.repo]))["projects"]
        return row

    def package(self, row):
        code, message = selected_package(DJINN, row)
        self.assertEqual(code, 0, message)
        self.assertNotIn(str(self.repo), message)
        return self.row()

    def refused(self, row):
        code, message = selected_package(DJINN, row)
        self.assertNotEqual(code, 0)
        self.assertNotIn(str(self.repo), message)
        return message

    def test_inventory_is_read_only_and_source_package_is_explicit(self):
        manifest(self.repo, packageFiles=["src"], command=["python3", "build.py"])
        (self.repo / "build.py").write_text("raise SystemExit('build should never run')\n")
        self.commit()
        self.git("tag", "v1-rc.1")
        baseline = report(DJINN, [self.repo.parent], [])
        data = packages(DJINN, baseline)
        self.assertNotIn("package", baseline["projects"][0])
        self.assertNotIn("packages", baseline["summary"])
        counts = data["summary"]["packages"]
        for key in ("source", "total", "canPackage", "missing"):
            self.assertEqual(counts[key], 1)
        first, = data["projects"]
        info = first["package"]
        self.assertEqual(info["name"], "sample-app")
        self.assertEqual(info["inputs"], 1)
        self.assertTrue(info["tagged"])
        self.assertFalse((self.repo / ".execute").exists())
        stage = self.out / "sample-app-v1-rc.1"
        archive = self.out / (stage.name + ".tar.gz")
        self.assertEqual(self.repo / info["stage"], stage)
        self.assertEqual(self.repo / info["archive"], archive)
        row = self.package(first)
        self.assertEqual(row["package"]["state"], "present")
        self.assertEqual(row["package"]["bytes"], archive.stat().st_size)
        self.assertEqual((stage / "src/example.txt").read_text(), "sample\n")
        self.assertFalse((stage / "build.py").exists())
        self.assertIn("changed", self.refused(first))
        self.assertEqual(self.package(row)["package"]["state"], "present")

    def test_source_units_package_without_a_parent_build(self):
        for driver in ("project-unit", "cmake-unit"):
            with self.subTest(driver=driver):
                manifest(self.repo, driver=driver, version="v2", packageFiles=["src"])
                (self.repo / "version").write_text("v2\n")
                (self.repo / "LICENSE").write_text("Execute Software\n")
                self.commit()
                row = self.row()
                self.assertEqual(row["package"]["kind"], "source")
                produced = self.package(row)["package"]
                self.assertTrue(produced["archiveExists"])
                self.assertTrue(produced["stageExists"])
                self.assertGreater(produced["bytes"], 0)

    def test_cmake_root_installs_only_on_explicit_request(self):
        manifest(self.repo, driver="cmake", version="v1.0.0")
        (self.repo / "VERSION").write_text("1.0.0\n")
        (self.repo / "LICENSE").write_text("Execute Software\n")
        (self.repo / "CMakeLists.txt").write_text(
            "cmake_minimum_required(VERSION 3.20)\nproject(sample LANGUAGES NONE)\n"
            "install(FILES src/example.txt DESTINATION share)\n")
        self.commit()
        row = self.row()
        self.assertEqual(row["package"]["kind"], "install")
        self.assertFalse((self.repo / ".execute").exists())
        info = self.package(row)["package"]
        self.assertEqual(info["state"], "present")
        self.assertEqual(info["archive"], "")
        self.assertIsNone(info["bytes"])
        self.assertEqual((self.repo / info["stage"] / "share/example.txt").read_text(), "sample\n")

    def test_mismatch_and_invalid_identity_require_attention(self):
        doc = manifest(self.repo, packageFiles=["src"], versionFile="VERSION")
        (self.repo / "VERSION").write_text("v2\n")
        self.commit()
        for state in ("mismatch", "invalid"):
            if state == "invalid":
                doc.write_text("invalid\n")
                self.commit()
            row = self.row()
            self.assertEqual(row["package"]["declaration"], state)
            self.assertEqual(row["package"]["state"], "unavailable")
            self.assertTrue(row["package"]["attention"])
            self.refused(row)
        self.assertFalse(self.out.exists())

    def test_unmanaged_missing_or_bad_allowlist_and_native_drivers(self):
        self.commit()
        self.assertEqual(self.row()["package"]["declaration"], "unmanaged")
        for paths in ([], ["../outside"], ["src", "src"], ["dist"], [".cache"]):
            manifest(self.repo, packageFiles=paths)
            self.commit()
            row = self.row()
            self.assertEqual(row["package"]["state"], "unavailable" if paths else "unsupported")
            self.assertEqual(row["package"]["attention"], bool(paths))
            self.assertFalse(row["package"]["canPackage"])
            self.refused(row)
        doc = manifest(self.repo, version="v2", packageFiles=["src"])
        doc.write_text(doc.read_text().replace('    driver is "project"\n', ''))
        (self.repo / "version").write_text("v2\n")
        self.commit()
        info = self.row()["package"]
        self.assertEqual(info["driver"], "nil")
        self.assertEqual(info["state"], "unsupported")
        self.assertFalse(self.out.exists())

    def test_invalid_input_list_also_blocks_cmake_install(self):
        manifest(self.repo, driver="cmake", version="v1.0.0", packageFiles="src")
        (self.repo / "VERSION").write_text("1.0.0\n")
        self.commit()
        row = self.row()
        self.assertEqual(row["package"]["state"], "unavailable")
        self.assertTrue(row["package"]["blocked"])
        self.assertIn("packageFiles", self.refused(row))
        self.assertFalse(self.out.exists())

    def test_manifest_or_checkout_drift_blocks_the_displayed_action(self):
        doc = manifest(self.repo, packageFiles=["src"])
        self.commit()
        row = self.row()
        stamp = doc.stat()
        os.utime(doc, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 1000000000))
        self.assertIn("changed", self.refused(row))
        clean = self.row()
        (self.repo / "edit").write_text("not committed\n")
        self.assertIn("changed", self.refused(clean))
        dirty = self.row()
        self.assertTrue(dirty["package"]["blocked"])
        self.assertTrue(dirty["package"]["attention"])
        self.refused(dirty)
        (self.repo / "edit").unlink()
        self.git("checkout", "-q", "--detach")
        self.refused(self.row())
        self.assertFalse(self.out.exists())

    def test_outputs_are_presence_only_and_replacements_require_refresh(self):
        manifest(self.repo, packageFiles=["src"])
        self.commit()
        self.out.mkdir(parents=True)
        stage = self.out / "sample-app-v1-rc.1"
        stage.mkdir()
        archive = self.out / (stage.name + ".tar.gz")
        self.assertEqual(self.row()["package"]["state"], "partial")
        archive.touch()
        self.assertEqual(self.row()["package"]["state"], "partial")
        archive.write_bytes(b"fixture")
        previous = self.row()
        self.assertEqual(previous["package"]["state"], "present")
        replacement = self.home / "replacement"
        replacement.write_bytes(b"changed")
        replacement.replace(archive)
        self.assertIn("changed", self.refused(previous))
        self.assertEqual(archive.read_bytes(), b"changed")
        previous = self.row()
        stage.rename(self.home / "first output")
        stage.mkdir()
        self.assertIn("changed", self.refused(previous))

    def test_linked_parents_or_unexpected_output_types_block_packaging(self):
        manifest(self.repo, packageFiles=["src"])
        self.commit()
        outside = self.home / "unrelated"
        outside.mkdir()
        self.out.parent.mkdir(parents=True)
        self.out.symlink_to(outside, target_is_directory=True)
        row = self.row()
        self.assertEqual(row["package"]["state"], "unsafe")
        self.refused(row)
        self.assertEqual(list(outside.iterdir()), [])
        self.out.unlink()
        self.out.mkdir()
        stage = self.out / "sample-app-v1-rc.1"
        stage.symlink_to(outside, target_is_directory=True)
        self.assertEqual(self.row()["package"]["state"], "unsafe")
        stage.unlink()
        archive = self.out / (stage.name + ".tar.gz")
        archive.mkdir()
        self.assertEqual(self.row()["package"]["state"], "unsafe")
        archive.rmdir()
        os.link(self.repo / "src/example.txt", archive)
        self.assertEqual(self.row()["package"]["state"], "unsafe")

    def test_driver_failure_does_not_expose_project_details(self):
        manifest(self.repo, packageFiles=["absent-input"])
        self.commit()
        row = self.row()
        self.assertTrue(row["package"]["canPackage"])
        message = self.refused(row)
        self.assertIn("Package failed", message)
        self.assertNotIn("absent-input", message)
        self.assertEqual(self.row()["package"]["state"], "missing")


if __name__ == "__main__":
    unittest.main()
