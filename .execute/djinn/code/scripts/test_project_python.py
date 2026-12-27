# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Offline checks for optional Python setup. All projects and wheels are synthetic."""

from base64 import urlsafe_b64encode
from hashlib import sha256
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile


helper = runpy.run_path(str(Path(__file__).with_name("project_python.py")))
validate_python = helper["validate_python"]
prepare_python = helper["prepare_python"]
HASH = "--hash=sha256:" + "a" * 64
PIN = "djinn-fixture==1.2.3 "


def wheel(directory):
    """A local universal wheel with an entry point and an intentionally absent dependency."""
    directory.mkdir()
    dist = "djinn_fixture-1.2.3.dist-info"
    path = directory / "djinn_fixture-1.2.3-py3-none-any.whl"
    files = {
        "djinn_fixture/__init__.py": b'def main():\n    print("offline fixture")\n',
        dist + "/WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        dist + "/METADATA": (b"Metadata-Version: 2.1\nName: djinn-fixture\nVersion: 1.2.3\n"
                             b"Requires-Dist: absent-fixture>=1\n\n"),
        dist + "/entry_points.txt": b"[console_scripts]\ndjinn-fixture = djinn_fixture:main\n",
    }
    records = []
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
            digest = urlsafe_b64encode(sha256(data).digest()).rstrip(b"=").decode()
            records.append(f"{name},sha256={digest},{len(data)}\n")
        archive.writestr(dist + "/RECORD", "".join(records) + dist + "/RECORD,,\n")
    return sha256(path.read_bytes()).hexdigest()


class PythonProjectTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn python ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lock = self.root / "requirements lock.txt"
        self.lock.write_text(PIN + HASH)
        self.wheels = self.root / "local wheels"
        self.output = self.root / "managed output"
        self.output.mkdir()
        self.dest = self.output / "new venv"
        self.project = SimpleNamespace(root=self.root, build={"pythonRequirements": self.lock.name})

    def local_wheels(self):
        self.project.build["pythonWheels"] = self.wheels.name
        return wheel(self.wheels)

    def test_optional_validation_never_launches_a_tool_or_writes(self):
        self.lock.write_text("# generated lock\n\ndjinn.fixture==2!1.1rc3.post1+cpu \\\n"
                             "    " + HASH + " \\\n    --hash=sha256:" + "B" * 64 + " # other wheel\n")
        self.local_wheels()
        before = list(self.root.rglob("*"))
        with patch("subprocess.run") as run:
            self.assertIsNone(validate_python(self.project))
            self.project.build.clear()
            self.assertIsNone(validate_python(self.project))
            with self.assertRaises(ValueError):
                prepare_python(self.project, self.dest)
            self.project.build["pythonWheels"] = self.wheels.name
            with self.assertRaises(ValueError):
                validate_python(self.project)
            run.assert_not_called()
        self.assertCountEqual(before, list(self.root.rglob("*")))

    def test_rejects_non_pins_directives_and_bad_hashes_without_echoing_them(self):
        marker = "private-fixture-value"
        invalid = ["", "# no packages", PIN, PIN + HASH[:-1], PIN + HASH + "1",
                   PIN + HASH.replace("sha256", "sha1"), PIN + HASH + " \\",
                   PIN + HASH + " ; python_version>'3'", PIN + HASH + " --no-index",
                   PIN + HASH + "\nDjinn_fixture==3 " + HASH, "fixture", "fixture==* " + HASH,
                   "fixture~=1.2 " + HASH, "fixture[dev]==1 " + HASH,
                   "fixture @ https://example.invalid/" + marker + " " + HASH,
                   "-r more.txt", "--index-url https://example.invalid/" + marker,
                   "-e .", "fixture==1 " + HASH + "\n--trusted-host " + marker]
        with patch("subprocess.run") as run:
            for line, text in enumerate(invalid):
                with self.subTest(line=line):
                    self.lock.write_text(text)
                    with self.assertRaises(ValueError) as error:
                        validate_python(self.project)
                    self.assertNotIn(marker, str(error.exception))
                    with self.assertRaises(ValueError):
                        prepare_python(self.project, self.dest)
            run.assert_not_called()
        self.assertEqual(list(self.output.iterdir()), [])

    def test_inputs_must_be_regular_in_project_files(self):
        (self.root / "link").symlink_to(self.lock)
        (self.root / "parent").symlink_to(self.root, target_is_directory=True)
        os.mkfifo(self.root / "stream")
        for name in [None, True, 9, [], "", ".", "../outside", str(self.lock), "link", "stream",
                     "missing", "managed output", "parent/" + self.lock.name, "./" + self.lock.name,
                     "x\\other", ".git/config", "a\x00b"]:
            with self.subTest(name=name):
                self.project.build["pythonRequirements"] = name
                with self.assertRaises(ValueError):
                    validate_python(self.project)
        self.project.build["pythonRequirements"] = self.lock.name
        os.link(self.lock, self.root / "hardlink")
        with self.assertRaises(ValueError):
            validate_python(self.project)

    def test_rejects_empty_special_or_linked_wheel_inputs(self):
        self.wheels.mkdir()
        (self.root / "alias").symlink_to(self.wheels)
        for name in [False, self.wheels.name, str(self.wheels), self.lock.name, "alias"]:
            self.project.build["pythonWheels"] = name
            with self.assertRaises(ValueError):
                validate_python(self.project)
        self.project.build["pythonWheels"] = self.wheels.name
        (self.wheels / "ok.whl").write_bytes(b"fixture")
        bad = self.wheels / "other.whl"
        bad.symlink_to(self.lock)
        with self.assertRaises(ValueError):
            validate_python(self.project)
        bad.unlink()
        os.mkfifo(bad)
        with self.assertRaises(ValueError):
            validate_python(self.project)

    def test_existing_outputs_and_linked_parents_are_untouched(self):
        self.dest.mkdir()
        marker = self.dest / "keep"
        marker.write_text("user data")
        link = self.output / "linked"
        link.symlink_to(self.dest)
        dangling = self.output / "dangling"
        dangling.symlink_to(self.output / "absent")
        with patch("subprocess.run") as run:
            for target in [self.dest, marker, link, link / "child", dangling, self.output / ".."]:
                with self.subTest(name=target.name), self.assertRaises(ValueError):
                    prepare_python(self.project, target)
            run.assert_not_called()
        self.assertEqual(marker.read_text(), "user data")
        self.assertEqual(list(self.dest.iterdir()), [marker])
        self.assertTrue(dangling.is_symlink())

    def test_installer_isolated_and_failure_cleans_only_its_own_output(self):
        marker = self.output / "keep"
        marker.write_text("preserve")
        self.lock.write_text(PIN + HASH + " # private-fixture-value")
        calls = []

        def simulated(args, **kwargs):
            calls.append(args)
            self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
            self.assertEqual(kwargs["stdout"], subprocess.DEVNULL)
            self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
            self.assertEqual(kwargs["env"]["PIP_CONFIG_FILE"], os.devnull)
            self.assertNotIn("PIP_INDEX_URL", kwargs["env"])
            self.assertNotIn("PYTHONPATH", kwargs["env"])
            self.assertIn("-I", args)
            if len(calls) == 1:
                (self.dest / "partially created").touch()
                return SimpleNamespace(returncode=0)
            self.assertTrue({"--isolated", "--no-input", "--only-binary=:all:", "--no-deps",
                             "--require-hashes", "--ignore-installed"}.issubset(args))
            self.assertEqual(Path(args[-1]).read_text(), PIN + HASH + "\n")
            self.assertNotEqual(Path(args[-1]), self.lock)
            return SimpleNamespace(returncode=1)

        with patch.dict(os.environ, {"PIP_INDEX_URL": "fixture", "PYTHONPATH": "fixture"}), \
                patch("subprocess.run", side_effect=simulated), self.assertRaises(ValueError):
            prepare_python(self.project, self.dest)
        self.assertEqual(len(calls), 2)
        self.assertEqual(list(self.output.iterdir()), [marker])

    def test_local_mode_uses_only_private_wheel_copies_and_no_index(self):
        digest = self.local_wheels()
        self.lock.write_text(PIN + "--hash=sha256:" + digest)
        (self.wheels / "index.html").write_text("ignored")

        def inspect(args, **kwargs):
            if "pip" in args:
                staged = kwargs["cwd"] / "wheels"
                self.assertIn("--no-index", args)
                self.assertEqual(args[args.index("--find-links") + 1], staged.as_uri())
                self.assertEqual(len(list(staged.iterdir())), 1)
                copied = next(staged.iterdir())
                self.assertFalse(copied.samefile(self.wheels / copied.name))
                self.assertEqual(sha256(copied.read_bytes()).hexdigest(), digest)
                raise OSError("private-fixture-value")
            return SimpleNamespace(returncode=0)

        with patch("subprocess.run", side_effect=inspect), self.assertRaises(ValueError) as error:
            prepare_python(self.project, self.dest)
        self.assertNotIn("private-fixture-value", str(error.exception))
        self.assertEqual(list(self.output.iterdir()), [])

    def test_offline_wheel_install_and_entry_point(self):
        digest = self.local_wheels()
        self.lock.write_text(PIN + "--hash=sha256:" + digest)
        self.assertEqual(prepare_python(self.project, self.dest), self.dest)
        self.assertEqual(list(self.output.iterdir()), [self.dest])
        result = subprocess.run([self.dest / "bin/djinn-fixture"], env={"PATH": os.defpath},
                                capture_output=True, check=True)
        self.assertEqual(result.stdout, b"offline fixture\n")
        config = (self.dest / "pyvenv.cfg").read_text().lower()
        self.assertIn("include-system-site-packages = false", config)

    def test_wrong_hash_fails_offline_and_removes_environment(self):
        self.local_wheels()
        with self.assertRaises(ValueError) as error:
            prepare_python(self.project, self.dest)
        self.assertNotIn(HASH, str(error.exception))
        self.assertIn("install", str(error.exception))
        self.assertEqual(list(self.output.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
