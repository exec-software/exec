# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Offline tests for indexed Djinn source packages. All Git state is disposable."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from project_sources import source_inputs, verify_blob


class SourceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn package test ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.repo = self.home / "monorepo"
        self.repo.mkdir()
        self.root = self.repo / "units/with spaces"
        self.env = {
            "HOME": str(self.home), "PATH": os.defpath, "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CEILING_DIRECTORIES": str(self.home),
            "GIT_ALLOW_PROTOCOL": "", "GIT_TERMINAL_PROMPT": "0",
        }
        self.git("init", "-q", "--template=", cwd=self.repo)
        self.project = self.fixture(self.root)
        self.source = self.root / "src/main.py"

    def git(self, *args, cwd=None, data=None):
        result = subprocess.run(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", *args],
            cwd=cwd or self.root, env=self.env, input=data, capture_output=True, check=True, timeout=15,
        )
        return result.stdout.decode().strip()

    def fixture(self, root):
        (root / "src").mkdir(parents=True)
        identity = tuple(root / name for name in ("djinn.unit.nildata", "license", "version"))
        for path in (*identity, root / "src/main.py", root / "guide.txt", root / "unrelated.txt"):
            path.write_text("fixture\n")
        self.git("add", "--", ".", cwd=root)
        return SimpleNamespace(root=root, identity=identity, build={"packageFiles": ["src", "guide.txt"]})

    def refused(self, *paths, project=None):
        project = project or self.project
        if paths:
            project = SimpleNamespace(root=project.root, identity=project.identity,
                                      build={"packageFiles": list(paths)})
        with self.assertRaises(ValueError) as error:
            list(source_inputs(project))
        self.assertNotIn(str(self.home), str(error.exception))
        self.assertNotIn("redaction-canary", str(error.exception))

    def test_monorepo_selection_normalizes_index_modes_and_omits_untracked_content(self):
        nested = self.root / "src/with spaces/λ.txt"
        nested.parent.mkdir()
        nested.write_text("nested\n")
        (self.root / "src-other").write_text("unrelated\n")
        (self.repo / "other").write_text("sibling\n")
        self.git("add", "--", ".", cwd=self.repo)
        self.git("update-index", "--chmod=+x", "src/main.py")
        self.source.chmod(0o600)
        nested.chmod(0o755)
        (self.root / "src/private.key").write_text("untracked\n")
        self.project.build["packageFiles"] += ["src/main.py", "license", "src/with spaces"]
        with patch.dict(os.environ, GIT_INDEX_FILE=str(self.home / "other"), GIT_DIR=str(self.home)):
            rows = list(source_inputs(self.project))
        self.assertEqual([rel.as_posix() for _, rel, _, _ in rows], [
            "djinn.unit.nildata", "guide.txt", "license", "src/main.py", "src/with spaces/λ.txt", "version",
        ])
        for path, rel, mode, oid in rows:
            self.assertEqual(path, self.root / rel)
            self.assertEqual(mode, 0o755 if path == self.source else 0o644)
            self.assertEqual(oid, self.git("hash-object", "--no-filters", "--", rel))

    def test_large_selection_uses_bounded_git_calls(self):
        for i in range(150):
            (self.root / f"src/file{i}").write_bytes(b"test")
        self.git("add", "--", "src")
        with patch("subprocess.run", wraps=subprocess.run) as operations:
            self.assertEqual(len(list(source_inputs(self.project))), 155)
        self.assertLessEqual(operations.call_count, 3)

    def test_requires_git_and_explicitly_tracked_files_and_identity(self):
        for name in ("src/redaction-canary", "src/not selected.txt"):
            (self.root / name).touch()
            self.refused("src", name)
        for name in ("empty", "untracked"):
            (self.root / name).mkdir()
        (self.root / "untracked/file").touch()
        for name in ("empty", "untracked", "absent", "src/*"):
            self.refused(name)
        self.git("rm", "--cached", "--", "license")
        self.refused()
        self.git("add", "--", "license")
        with patch.dict(os.environ, PATH=str(self.home)):
            self.refused()
        (self.repo / ".git").rename(self.home / "not-a-repository")
        self.refused()

    def test_private_generated_unsafe_and_missing_paths_are_redacted(self):
        for name in ("", "../redaction-canary", str(self.source), "src/../guide.txt", "src/./main.py",
                     "src//main.py", "src\\main.py", "src/line\nbreak", ".execute", ".git", ".exec"):
            with self.subTest(name=name):
                self.refused(name)
        for name in ("redaction-canary.PEM", ".env", "credentials.json", "id_ed25519",
                     "build/result", "node_modules/pkg/index.js", "dist/app", "cache.pyc",
                     "model.safetensors", "state.ckpt", "training.pkl", "cached.whl", "old.tar.gz"):
            with self.subTest(name=name):
                path = self.root / "src" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture")
                self.git("add", "-f", "--", path)
                self.refused("src")
                self.git("rm", "-q", "--cached", "--", path)
        self.assertTrue(list(source_inputs(self.project)))
        self.project.identity += (self.home / "redaction-canary",)
        self.refused()
        self.project.identity = self.project.identity[:-1]
        self.source.unlink()
        self.refused()

    def test_links_special_files_and_substituted_directories(self):
        original = self.source.rename(self.home / "redaction-canary")
        self.source.symlink_to(original)
        self.refused()
        self.source.unlink()
        os.mkfifo(self.source)
        self.refused()
        self.source.unlink()
        original.rename(self.source)
        moved = self.source.parent.rename(self.home / "moved")
        self.source.parent.symlink_to(moved, target_is_directory=True)
        self.refused()
        self.source.parent.unlink()
        moved.rename(self.source.parent)
        link = self.root / "src/link"
        link.symlink_to(self.source.name)
        self.git("add", "--", "src/link")
        link.unlink()
        link.write_text(self.source.name)
        self.refused()

    def test_unmerged_and_intent_to_add_are_not_staged_regular_files(self):
        path = self.root / "src/empty"
        path.touch()
        self.git("add", "-N", "--", "src/empty")
        self.refused()
        self.git("add", "--", "src/empty")
        self.assertIn(path, [row[0] for row in source_inputs(self.project)])
        oid = self.git("hash-object", self.source)
        member = self.source.relative_to(self.repo)
        rows = f"0 {'0' * len(oid)}\t{member}\n100644 {oid} 2\t{member}\n"
        self.git("update-index", "--index-info", data=rows.encode())
        self.refused()

    def test_exact_bytes_ignore_git_filters_and_stat_cache(self):
        (self.root / ".gitattributes").write_text("src/main.py text eol=lf\n")
        self.source.write_bytes(b"fixture\r\n")
        self.git("add", "--", ".gitattributes", "src/main.py")
        self.refused()
        self.source.write_bytes(b"fixture\n")
        self.assertTrue(list(source_inputs(self.project)))
        self.git("update-index", "--assume-unchanged", "src/main.py")
        stamp = self.source.stat()
        self.source.write_bytes(b"changed\n")
        os.utime(self.source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.refused()
        self.source.write_bytes(b"fixture\n")
        self.project.identity[0].write_text("changed manifest\n")
        self.refused()

    def test_nested_gitlink_requires_a_separate_source_package(self):
        child = self.root / "src/child"
        child.mkdir()
        self.git("init", "-q", "--template=", cwd=child)
        unit = self.fixture(child)
        tree = self.git("write-tree", cwd=child)
        revision = self.git("commit-tree", tree, "-m", "fixture", cwd=child)
        self.git("update-index", "--add", "--cacheinfo", f"160000,{revision},{child.relative_to(self.repo)}")
        self.refused()
        self.refused("src/child")
        self.assertEqual(len(list(source_inputs(unit))), 5)

    def test_sha256_staged_copy_is_checked_against_the_original_index(self):
        repo = self.home / "native project"
        repo.mkdir()
        self.git("init", "-q", "--template=", "--object-format=sha256", cwd=repo)
        project = self.fixture(repo)
        source = repo / "src/main.py"
        source.write_bytes(b"a\0b" * 400000)
        self.git("add", "--", "src/main.py", cwd=repo)
        oid = next(oid for path, _, _, oid in source_inputs(project) if path == source)
        self.assertEqual(len(oid), 64)
        stage = self.home / "redaction-canary"
        shutil.copyfile(source, stage)
        verify_blob(stage, oid)
        stage.write_bytes(b"changed")
        for value in (oid, "redaction-canary", oid.upper()):
            with self.assertRaises(ValueError) as error:
                verify_blob(stage, value)
            self.assertNotIn(stage.name, str(error.exception))
        stage.unlink()
        stage.symlink_to(source)
        with self.assertRaises(ValueError):
            verify_blob(stage, oid)


if __name__ == "__main__":
    unittest.main()
