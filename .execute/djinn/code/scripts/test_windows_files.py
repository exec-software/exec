# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
"""Standalone scanner and source verification on disposable Windows and POSIX trees."""

import hashlib
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cmake_audit import audit_file, audit_tree
from project_sources import _git, source_inputs, verify_blob


def oid(data, algorithm="sha1"):
    return hashlib.new(algorithm, b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


class ProjectReadTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="djinn files ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "test λ"
        self.source = self.root / "src" / "entry ñ.txt"
        self.source.parent.mkdir(parents=True)
        self.content = b"hello\r\nworld\x1a\n"
        self.source.write_bytes(self.content)

    def test_unicode_and_exact_bytes_for_both_index_formats(self):
        audit_tree(self.root)
        audit_file(self.source)
        for algorithm in ("sha1", "sha256"):
            verify_blob(self.source, oid(self.content, algorithm))
        with self.assertRaisesRegex(ValueError, "differ"):
            verify_blob(self.source, oid(self.content.replace(b"\r\n", b"\n")))

    def test_indexed_selection_does_not_require_git_or_a_compiler_to_read(self):
        # Supply the same NUL-delimited entries returned by ls-files --stage.
        manifest = self.root / "djinn.sample.nildata"
        manifest.write_bytes(b"sample\n")
        project = SimpleNamespace(root=self.root, identity=[manifest], build={"packageFiles": ["src"]})
        records = b"".join(b"100644 " + oid(path.read_bytes()).encode() + b" 0\t"
                           + os.fsencode(path.relative_to(self.root).as_posix()) + b"\0"
                           for path in (manifest, self.source))
        with patch("project_sources._git", return_value=records):
            self.assertEqual([path for path, *_ in source_inputs(project)], [manifest, self.source])
            self.source.write_bytes(b"changed\n")
            with self.assertRaisesRegex(ValueError, "differ"):
                list(source_inputs(project))

    def test_configured_build_exclusion_and_regular_source_findings(self):
        marker = b"gh" + b"p_" + b"a" * 28
        build = self.root / "build"
        build.mkdir()
        (build / "log.txt").write_bytes(marker)
        with self.assertRaisesRegex(ValueError, "provider token"):
            audit_tree(self.root)
        (build / "CMakeCache.txt").write_bytes(b"generated")
        audit_tree(self.root)
        self.source.write_bytes(b"safe\n" + marker)
        for check, path in ((audit_file, self.source), (audit_tree, self.root)):
            with self.assertRaisesRegex(ValueError, "line 2") as error:
                check(path)
            self.assertNotIn(marker.decode(), str(error.exception))

    def test_missing_and_nonregular_inputs_fail_closed(self):
        for path in (self.source.parent, self.root / "missing"):
            with self.assertRaises(ValueError):
                audit_file(path)
            with self.assertRaises(ValueError):
                verify_blob(path, oid(b""))
        with self.assertRaises(ValueError):
            audit_tree(self.source)

    @unittest.skipUnless(os.name == "nt", "Windows sharing modes")
    def test_directory_and_file_handles_block_replacement_and_release(self):
        from windows_files import directory, regular_file
        moved = self.root / "new"
        with directory(self.source.parent):
            with self.assertRaises(OSError):
                self.source.parent.rename(moved)
        with regular_file(self.source) as fd:
            with self.assertRaises(OSError):
                self.source.rename(moved)
            with self.assertRaises(OSError):
                self.source.write_bytes(b"unexpected")
            self.assertEqual(os.read(fd, 64), self.content)
        self.source.rename(moved)
        self.assertEqual(moved.read_bytes(), self.content)

    @unittest.skipUnless(os.name == "nt", "NTFS junctions")
    def test_reparse_points_in_ancestors_and_skipped_directories_are_refused(self):
        import _winapi
        for name in ("alias", ".git", ".execute/djinn-void"):
            link = self.root / name
            link.parent.mkdir(parents=True, exist_ok=True)
            _winapi.CreateJunction(str(self.source.parent), str(link))
            try:
                with self.assertRaises(ValueError):
                    audit_tree(self.root)
                with self.assertRaises(ValueError):
                    audit_tree(link)
                with self.assertRaises(ValueError):
                    audit_file(link / self.source.name)
                with self.assertRaises(ValueError):
                    verify_blob(link / self.source.name, oid(self.content))
            finally:
                link.rmdir()

    @unittest.skipUnless(os.name == "nt", "Windows path components")
    def test_streams_and_reserved_names_cannot_select_inputs(self):
        for name in ("CON.txt", "NUL", "file:stream", "source.", "source "):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "invalid Windows"):
                audit_file(self.root / name)


    @unittest.skipUnless(os.name == "nt", "Git for Windows")
    def test_package_index_uses_machine_git_or_refuses(self):
        from vcs_git import Refused
        git = Path(r"C:\Program Files\Git\cmd\git.exe")
        with patch("vcs_git.windows_git", return_value=git), patch("project_sources.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=0, stdout=b"sample")
            self.assertEqual(_git(self.root, "ls-files"), b"sample")
            self.assertEqual(run.call_args.args[0][:4], [git, "--no-replace-objects", "-c", "core.fsmonitor=false"])
        with patch("vcs_git.windows_git", side_effect=Refused), patch("project_sources.subprocess.run") as run:
            with self.assertRaisesRegex(ValueError, "Git for Windows"):
                _git(self.root, "ls-files")
            run.assert_not_called()


class PackageInventoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="djinn inventory ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "unit é"
        self.root.mkdir()
        self.base = self.root / ".execute/djinn-void/packages"
        self.stage = self.base / "example-v1"
        self.archive = self.base / "example-v1.tar.gz"

    def inspect(self, driver="project"):
        from home_packages import _inspect
        release = dict(packageName="example", version="v1", driver=driver, state="matched", packageFiles=1)
        row = dict(root=str(self.root), state="clean", revision="a" * 40)
        with patch("home_packages.release", return_value=release), \
                patch("os.read", side_effect=AssertionError("read archive bytes")), \
                patch("os.scandir", side_effect=AssertionError("descended into a stage")):
            return _inspect(None, row, None)["package"]

    def test_inventory_uses_metadata_only(self):
        self.assertEqual(self.inspect()["state"], "missing")
        self.assertFalse(self.base.exists())
        self.base.mkdir(parents=True)
        self.archive.write_bytes(b"fixture")
        self.assertEqual(self.inspect()["state"], "partial")
        self.stage.mkdir()
        self.assertEqual(self.inspect("cmake")["state"], "present")
        self.assertEqual(self.inspect("nil")["state"], "unsupported")
        both = self.inspect()
        self.assertEqual((both["state"], both["bytes"]), ("present", 7))
        self.archive.write_bytes(b"")
        self.assertEqual(self.inspect()["state"], "partial")
        self.archive.unlink()
        self.assertEqual(self.inspect()["state"], "partial")

    def test_archive_links_and_directories_are_unsafe(self):
        self.stage.mkdir(parents=True)
        other = self.root / "other"
        other.write_bytes(b"fixture")
        os.link(other, self.archive)
        self.assertEqual(self.inspect()["state"], "unsafe")
        self.archive.unlink()
        self.archive.mkdir()
        self.assertTrue(self.inspect()["blocked"])
        self.assertEqual(self.inspect()["state"], "unsafe")

    @unittest.skipUnless(os.name == "nt", "NTFS junctions")
    def test_junctions_never_authorize_packaging(self):
        import _winapi
        target = self.root / "unexpected"
        target.mkdir()
        for location in (self.base, self.stage):
            location.parent.mkdir(parents=True, exist_ok=True)
            _winapi.CreateJunction(str(target), str(location))
            try:
                info = self.inspect()
                self.assertEqual(info["state"], "unsafe")
                self.assertFalse(info["canPackage"])
            finally:
                location.rmdir()
        self.assertEqual(list(target.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
