# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
"""Test the Linux broker store using only synthetic data in a disposable directory."""

import os
from pathlib import Path
import secrets
import shutil
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

if sys.platform == "linux":
    import fcntl
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import vault_storage as store


@unittest.skipUnless(sys.platform == "linux", "the broker requires Linux")
class VaultStorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="Djinn synthetic vault ", dir="/tmp")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.folder = self.base / "private backup"
        self.folder.mkdir(mode=0o700)
        self.key = self.base / "separate key" / "unlock.djn"
        self.data = self.folder / store.RECORDS
        self.phrase = secrets.token_urlsafe(24).encode("ascii")
        self.tag = "sample_" + secrets.token_hex(12)
        self.value = secrets.token_bytes(32) + b"\x00\xff\n"

    def create(self):
        store.initialize(self.folder, self.key, self.phrase)

    def open(self, **kwargs):
        return store.opened(self.folder, self.key, self.phrase, **kwargs)

    def test_round_trip_recovery_and_private_files(self):
        (self.base / ".git").mkdir()
        self.create()
        original = self.data.read_bytes()
        with self.open(write=True) as records:
            self.assertEqual(records, {})
            records[self.tag] = self.value
        self.assertNotEqual(original, self.data.read_bytes())
        self.assertEqual(list(self.folder.iterdir()), [self.data])
        for directory in (self.folder, self.key.parent):
            self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)
        for path in (self.data, self.key):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            for marker in (self.tag.encode(), self.value, self.phrase):
                self.assertNotIn(marker, path.read_bytes())
        restored = self.base / "restored"
        shutil.copytree(self.folder, restored)
        with store.opened(restored, self.key, self.phrase) as records:
            self.assertEqual(records, {self.tag: self.value})
            records.clear()
        with store.opened(restored, self.key, self.phrase) as records:
            self.assertEqual(records, {self.tag: self.value})

    def test_nested_key_directories_are_private_on_a_fresh_host(self):
        self.key = self.base / ".config" / "djinn" / "keys" / "agent.key"
        self.create()
        for directory in self.key.parents:
            if directory == self.base:
                break
            self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)
        with self.open() as records:
            self.assertEqual(records, {})

    def test_no_silent_reset_or_key_replacement(self):
        self.create()
        initial = self.data.read_bytes(), self.key.read_bytes()
        with self.assertRaises((ValueError, OSError)):
            self.create()
        self.assertEqual(initial, (self.data.read_bytes(), self.key.read_bytes()))
        self.data.unlink()
        with self.assertRaises((ValueError, OSError)):
            self.create()
        with self.assertRaises((ValueError, OSError)), self.open(write=True):
            self.fail("missing backup was recreated")
        self.assertEqual(initial[1], self.key.read_bytes())
        self.assertFalse(self.data.exists())

    def test_wrong_unlock_pair_and_invalid_records_have_fixed_diagnostics(self):
        self.create()
        another = self.base / "other"
        another.mkdir(mode=0o700)
        other_key = self.base / "other key" / "unlock"
        store.initialize(another, other_key, self.phrase)
        for key, phrase in ((self.key, secrets.token_bytes(32)), (other_key, self.phrase)):
            with self.assertRaises(ValueError), store.opened(self.folder, key, phrase):
                self.fail("unexpected unlock")
        for path in (self.key, self.data):
            original = path.read_bytes()
            for contents in (original[:-1], original + b"extra", b"unknown" + original[7:]):
                path.write_bytes(contents)
                with self.assertRaises(ValueError) as failure, self.open(write=True):
                    self.fail("unexpected unlock")
                self.assertNotIn(str(path), str(failure.exception))
                self.assertEqual(path.read_bytes(), contents)
            path.write_bytes(original)

    def test_writer_lock_and_failed_updates_preserve_last_catalogue(self):
        self.create()
        original = self.data.read_bytes()
        with self.assertRaisesRegex(RuntimeError, "aborted"), self.open(write=True) as records:
            fd = os.open(self.folder, os.O_RDONLY | os.O_DIRECTORY)
            try:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                os.close(fd)
            records[self.tag] = self.value
            raise RuntimeError("aborted")
        self.assertEqual(self.data.read_bytes(), original)
        with patch.object(os, "replace", side_effect=OSError(str(self.data))):
            with self.assertRaises(OSError) as failure, self.open(write=True) as records:
                records[self.tag] = self.value
        self.assertNotIn(str(self.data), str(failure.exception))
        self.assertEqual(list(self.folder.iterdir()), [self.data])
        self.assertEqual(self.data.read_bytes(), original)

    def test_concurrent_backup_restore_is_not_lost(self):
        self.create()
        previous = self.data.read_bytes()
        with self.open(write=True) as records:
            records[self.tag] = self.value
        with self.assertRaises(ValueError), self.open(write=True) as records:
            records["new"] = self.value
            self.data.write_bytes(previous)
        self.assertEqual(self.data.read_bytes(), previous)

    def test_value_count_and_total_bounds(self):
        self.create()
        block = bytes(store.MAX_VALUE)
        with self.open(write=True) as records:
            records.update({f"entry_{i}": block for i in range(8)})
        with self.assertRaises(ValueError), self.open(write=True) as records:
            records["overflow"] = b"x"
        with self.open(write=True) as records:
            self.assertEqual(len(records), 8)
            records.clear()
            records.update({f"item-{i}": b"x" for i in range(64)})
        for extra in ({"overflow": b"x"}, {"item-1": block + b"x"}, {"item-1": b""},
                      {"item-2": "text"}, {"Bad Tag": self.value}):
            with self.assertRaises(ValueError), self.open(write=True) as records:
                records.update(extra)
        with self.open() as records:
            self.assertEqual(records, {f"item-{i}": b"x" for i in range(64)})

    def test_tag_contract(self):
        for tag in ("x", "a" * 40, "linux-build_2"):
            self.assertTrue(store.valid_tag(tag))
        for tag in ("", "z" * 41, "A", "4a", "a/b", "a\n", "a.b", "é", None):
            self.assertFalse(store.valid_tag(tag))

    def test_private_modes_and_no_linked_inputs(self):
        self.create()
        for path in (self.folder, self.key.parent, self.key, self.data):
            initial = stat.S_IMODE(path.stat().st_mode)
            path.chmod(initial | 0o040)
            with self.assertRaises((ValueError, OSError)), self.open():
                self.fail("shared storage")
            path.chmod(initial)
            moved = path.with_name("original")
            path.rename(moved)
            path.symlink_to(moved)
            with self.assertRaises((ValueError, OSError)), self.open():
                self.fail("symbolic link")
            path.unlink()
            moved.rename(path)
        for path in (self.key, self.data):
            copy = path.with_name("second name")
            os.link(path, copy)
            with self.assertRaises((ValueError, OSError)), self.open():
                self.fail("hard link")
            copy.unlink()

    def test_refuses_missing_or_nested_directories_and_worktrees(self):
        with self.assertRaises((ValueError, OSError)):
            store.initialize(self.base / "absent", self.key, self.phrase)
        for key in (self.folder / "key", self.folder / "nested" / "key", self.base / "key"):
            with self.assertRaises((ValueError, OSError)):
                store.initialize(self.folder, key, self.phrase)
        self.assertFalse(self.key.parent.exists())
        for relative in (".git/HEAD", ".git", ".exec/refs", "HEAD", ".execute",
                         "djinn.demo.nildata"):
            location = self.base / ("example-" + secrets.token_hex(5))
            marker = location / relative
            marker.parent.mkdir(parents=True)
            marker.touch()
            if relative == "HEAD":
                (location / "objects").mkdir()
            folder = location / "backup"
            folder.mkdir(mode=0o700)
            with self.assertRaises((ValueError, OSError)):
                store.initialize(folder, self.key, self.phrase)
            with self.assertRaises((ValueError, OSError)):
                store.initialize(self.folder, location / "keys" / "unlock", self.phrase)
            self.assertFalse((location / "keys").exists())
            self.assertFalse(self.data.exists())


if __name__ == "__main__":
    unittest.main()
