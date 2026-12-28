# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Offline Djinn Home setup using only disposable synthetic files."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import home_setup


class HomeSetupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="djinn home ")
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.kit = root / "kit"
        self.void = self.kit / ".execute/djinn-void"
        self.void.mkdir(parents=True)
        self.output = self.void / "home-sdk"
        self.surface = root / "lambda"
        self.display = root / "display"
        self.sources = {
            "lambda/surface/scene.ny": self.surface / "src/surface/scene.ny",
            "nildisplay/package.matrix": self.display / "src/nildisplay/package.matrix",
            "nildisplay/types.matrix": self.display / "src/nildisplay/types.matrix",
            "linux-nested.so": self.display / "build/linux-nested.so",
        }
        for name, path in self.sources.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode())

    def install(self):
        return home_setup.prepare(self.kit, self.surface, self.display)

    def test_exact_layout_idempotence_and_refresh(self):
        (self.surface / "src/surface/ignored.ny").write_text("extra")
        (self.display / "build/ignored.so").write_bytes(b"extra")
        self.assertEqual(self.install(), self.output)
        paths = [p for p in self.output.rglob("*") if p.is_file()]
        self.assertEqual({str(p.relative_to(self.output)) for p in paths}, set(self.sources))
        for path in paths:
            self.assertFalse(path.is_symlink())
            self.assertEqual(path.read_bytes(), str(path.relative_to(self.output)).encode())
        original = self.output.stat().st_ino
        self.install()
        self.assertEqual(self.output.stat().st_ino, original)
        self.sources["linux-nested.so"].write_bytes(b"updated")
        self.install()
        self.assertEqual((self.output / "linux-nested.so").read_bytes(), b"updated")
        self.assertEqual(list(self.void.iterdir()), [self.output])

    def test_incomplete_source_preserves_install(self):
        self.install()
        self.sources["lambda/surface/scene.ny"].write_text("new scene")
        binary = self.sources["linux-nested.so"]
        binary.unlink()
        for empty in (False, True):
            if empty:
                binary.touch()
            with self.assertRaisesRegex(ValueError, "linux-nested.so"):
                self.install()
            scene = self.output / "lambda/surface/scene.ny"
            self.assertEqual(scene.read_text(), "lambda/surface/scene.ny")
            self.assertEqual(list(self.void.iterdir()), [self.output])

    def test_source_link_and_linked_directory_are_rejected(self):
        binary = self.sources["linux-nested.so"]
        real = binary.rename(binary.with_name("provider"))
        binary.symlink_to(real)
        with self.assertRaisesRegex(ValueError, "symbolic links"):
            self.install()
        binary.unlink()
        real.rename(binary)
        directory = binary.parent
        moved = directory.rename(self.display / "elsewhere")
        directory.symlink_to(moved)
        with self.assertRaisesRegex(ValueError, "symbolic links"):
            self.install()
        self.assertEqual(list(self.void.iterdir()), [])

    def test_unrelated_contents_and_linked_target_are_untouched(self):
        self.install()
        extra = self.output / "notes"
        extra.write_text("preserve")
        with self.assertRaisesRegex(ValueError, "Unexpected contents"):
            self.install()
        external = self.output.rename(self.kit / "outside")
        self.output.symlink_to(external)
        with self.assertRaisesRegex(ValueError, "symbolic links"):
            self.install()
        self.assertEqual((external / "notes").read_text(), "preserve")

    def test_linked_file_inside_previous_install_is_rejected(self):
        self.install()
        binary = self.output / "linux-nested.so"
        binary.unlink()
        binary.symlink_to(self.sources["linux-nested.so"])
        with self.assertRaisesRegex(ValueError, "symbolic links"):
            self.install()
        self.assertTrue(binary.is_symlink())

    def test_failed_exchange_preserves_generation(self):
        self.install()
        self.sources["linux-nested.so"].write_bytes(b"replacement")
        with patch.object(home_setup.ctypes, "CDLL", return_value=object()):
            with self.assertRaisesRegex(OSError, "renameat2"):
                self.install()
        self.assertEqual((self.output / "linux-nested.so").read_bytes(), b"linux-nested.so")
        self.assertEqual(list(self.void.iterdir()), [self.output])


if __name__ == "__main__":
    unittest.main()
