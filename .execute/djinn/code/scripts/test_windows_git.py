# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
"""Native Git read operations. Exercise the same argv with local Git on Linux."""

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE))
import vcs
import vcs_conflicts
import vcs_git


class WindowsTransportTests(unittest.TestCase):
    def test_git_for_windows_requires_a_machine_installation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            tool = root / "cmd/git.exe"
            tool.parent.mkdir()
            tool.touch()
            with patch.dict(os.environ, PATH=str(tool.parent)):
                with patch.object(vcs_git, "_git_installations", return_value=[]):
                    with self.assertRaises(vcs_git.Refused):
                        vcs_git.windows_git()
                with patch.object(vcs_git, "_git_installations", return_value=[root]):
                    self.assertEqual(vcs_git.windows_git(), tool)

    def test_directory_reparse_point_is_not_an_ordinary_folder(self):
        info = Mock(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        with patch.object(vcs_conflicts, "WINDOWS", True):
            self.assertTrue(vcs_conflicts._linked(info))


class WindowsGitTests(unittest.TestCase):
    def replace(self, change):
        self.addCleanup(change.stop)
        return change.start()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="Djinn Windows Git ")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.repo = self.home / "example Ω"
        self.repo.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(HOME=str(self.home), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="", GIT_CEILING_DIRECTORIES=str(self.home))
        self.replace(patch.dict(os.environ, env, clear=True))
        bundle = "djinn-void/windows/djinn.exe" if os.name == "nt" else "djinn.an"
        self.replace(patch.object(vcs, "DJINN", HERE.parents[2] / bundle, create=True))
        if os.name == "nt":
            self.git = vcs_git.windows_git()
        else:
            self.git = Path(shutil.which("git")).resolve(strict=True)
            for module in (vcs, vcs_conflicts, vcs_git):
                self.replace(patch.object(module, "WINDOWS", True))
            self.replace(patch.object(vcs_git, "windows_git", return_value=self.git))
        self.run_git("init", "--quiet", "--template=", "--initial-branch=main")
        self.path = self.repo / "test folder" / "sample.txt"
        self.path.parent.mkdir()
        self.write("initial")

    def run_git(self, *args, code=0):
        result = subprocess.run(
            [self.git, "--no-replace-objects", "-C", self.repo, "-c", "user.name=Local",
             "-c", "user.email=fixture@example.invalid", "-c", "core.autocrlf=false", *args],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=30,
        )
        self.assertEqual(result.returncode, code, "unexpected fixture Git result")
        return result.stdout

    def write(self, text):
        self.path.write_bytes((text + "\n").encode())
        self.run_git("add", "--", "test folder")
        self.run_git("commit", "-qm", text)

    def request(self, *args, code=0):
        output = io.StringIO()
        with redirect_stdout(output):
            status = vcs.main(["--project", str(self.repo), *args])
        self.assertEqual(status, code, output.getvalue()[:300])
        return json.loads(output.getvalue())

    def test_local_reports_do_not_change_index_or_follow_index_overrides(self):
        self.path.write_bytes(b"staged\n")
        self.run_git("add", "--", "test folder")
        self.path.write_bytes(b"changed\n")
        index = self.repo / ".git/index"
        before = index.read_bytes()
        os.environ["GIT_INDEX_FILE"] = str(self.home / "unused-index")
        report = self.request("identify")
        self.assertEqual(Path(report["root"]), self.repo)
        self.assertEqual(report["branch"], "main")
        self.assertEqual(self.request("branch", "list")["branches"], ["main"])
        self.assertEqual(self.request("history", r"test folder\sample.txt")["commits"][0]["subject"],
                         "initial")
        changes = self.request("status")["changes"]
        self.assertEqual([item["staged"] for item in changes], [True, False])
        for i, options in enumerate((["--staged"], [])):
            diff = self.request("diff", *options, "--", r"test folder\sample.txt")
            self.assertEqual(diff["changes"], changes[i:i + 1])
        self.assertEqual(index.read_bytes(), before)
        self.assertFalse((self.home / "unused-index").exists())

    def test_conflict_scan_uses_the_right_checkout_and_exit_code(self):
        self.run_git("switch", "-qc", "topic")
        self.write("topic")
        self.run_git("switch", "-q", "main")
        self.write("main")
        self.run_git("merge", "--no-edit", "topic", code=1)
        index = self.repo / ".git/index"
        before = index.read_bytes()
        report = self.request("conflicts", "--children", str(self.home), code=2)
        self.assertEqual(report["conflictCount"], 1)
        row, = report["repositories"]
        self.assertEqual((row["operation"], row["state"]), ("merge", "conflicts"))
        self.assertEqual(row["conflicts"], [{"path": "test folder/sample.txt", "status": "UU",
                                              "stages": [1, 2, 3]}])
        self.assertEqual(index.read_bytes(), before)
        self.run_git("add", "--", "test folder")
        self.assertEqual(self.request("conflicts")["repositories"][0]["state"], "pending")
        self.assertEqual(self.request("conflicts", "absent", code=1)["incompleteCount"], 1)

    def test_child_scan_includes_linked_worktrees(self):
        linked = self.home / "second worktree"
        self.run_git("worktree", "add", "--quiet", "--detach", str(linked), "HEAD")
        self.assertTrue((linked / ".git").is_file())
        report = self.request("conflicts", "--children", str(self.home))
        self.assertEqual(report["state"], "clear")
        self.assertEqual({Path(item["root"]) for item in report["repositories"]}, {self.repo, linked})

    def test_unavailable_operations_and_paths_are_refused(self):
        for args in (["init", "other"], ["stage", "file"], ["publish"], ["commit", "-m", "draft"],
                     ["branch", "create", "topic"], ["conflicts", "--notify"],
                     ["status", "--backend", "forge"]):
            with self.subTest(args=args):
                self.assertIn("native Windows", self.request(*args, code=1)["error"])
        for path in (r"C:\work", r"C:relative", r"\rooted", r"..\other", r".GIT\config"):
            with self.subTest(path=path):
                self.assertIn("repository-relative", self.request("diff", "--", path, code=1)["error"])
        self.assertFalse((self.repo / "other").exists())
        self.assertEqual(self.run_git("status", "--porcelain"), b"")

    def test_failed_output_audit_hides_the_payload(self):
        with patch.object(vcs, "audited_text", side_effect=vcs_git.Refused("unavailable")):
            result = self.request("history")
        self.assertEqual(result["result"], "withheld")
        self.assertNotIn("commits", result)


if __name__ == "__main__":
    unittest.main()
