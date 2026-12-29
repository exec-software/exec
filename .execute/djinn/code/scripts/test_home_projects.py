# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Exercise the native dashboard controller with temporary local repositories."""

import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

HERE = Path(__file__).absolute().parent
DJINN = HERE.parents[2] / "djinn.an"
sys.path.append(str(HERE))
from home_projects import _read, audited_text, map_projects, perform, report


class HomeProjectsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="Djinn home ")
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        env.update(HOME=directory.name, XDG_CONFIG_HOME=str(self.home / "config"),
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file",
                   GIT_CEILING_DIRECTORIES=directory.name, GIT_TERMINAL_PROMPT="0")
        isolated = patch.dict(os.environ, env, clear=True)
        isolated.start()
        self.addCleanup(isolated.stop)
        self.work = self.home / "workspace"
        self.repo = self.checkout(self.work / "first project")

    def git(self, root, *args, code=0):
        result = subprocess.run([HERE / "vcs-git.sh", "-C", root, *args], cwd=self.home,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, code, "unexpected fixture Git status")
        return result.stdout

    def checkout(self, path):
        path.mkdir(parents=True)
        self.git(path, "init", "--quiet", "--template=", "--initial-branch=main")
        for key, value in (("user.name", "Local fixture"), ("user.email", "local@example.invalid"),
                           ("core.hooksPath", os.devnull), ("commit.gpgsign", "false")):
            self.git(path, "config", key, value)
        return path

    def record(self, root, text, name="sample"):
        (root / name).write_text(text)
        self.git(root, "add", "--", name)
        self.git(root, "commit", "--quiet", "-m", "Record fixture")

    def row(self, root=None):
        rows = report(DJINN, [], [root or self.repo])["projects"]
        self.assertEqual(len(rows), 1)
        return rows[0]

    def test_project_reads_are_bounded_and_single_reads_stay_inline(self):
        with patch("home_projects.ThreadPoolExecutor", side_effect=AssertionError("unexpected pool")):
            self.assertEqual(map_projects(str, []), [])
            self.assertEqual(map_projects(str, [1]), ["1"])
        first = threading.Barrier(4, timeout=10)

        def probe(i):
            if i < 4:
                first.wait()
            return i, threading.get_ident()

        rows = map_projects(probe, range(12))
        self.assertEqual([i for i, worker in rows], list(range(12)))
        self.assertEqual(len({worker for i, worker in rows}), 4)

    def test_out_of_order_reads_preserve_sorted_audit_and_isolate_errors(self):
        second = self.checkout(self.work / "second")
        third = self.checkout(self.work / "third")
        done = threading.Event()

        def read(tool, record):
            root = Path(record["root"])
            if root == self.repo:
                self.assertTrue(done.wait(10))
            if root == second:
                raise OSError("unreadable checkout")
            row = _read(tool, record)
            if root == third:
                done.set()
            return row

        with patch("home_projects._read", side_effect=read) as reads, \
                patch("home_projects.audited_text", wraps=audited_text) as audit:
            result = report(DJINN, [self.work], [third, self.repo])
        self.assertEqual(reads.call_count, 3)
        self.assertEqual(audit.call_count, 1)
        audited = [json.loads(line) for line in audit.call_args.args[1].splitlines()]
        self.assertEqual(audited, result["projects"])
        self.assertEqual([row["root"] for row in audited], list(map(str, [self.repo, second, third])))
        self.assertEqual([row["state"] for row in audited], ["clean", "unavailable", "clean"])
        self.assertEqual(result["summary"]["unavailable"], 1)

    def test_workspace_children_explicit_checkouts_and_failures(self):
        self.record(self.repo, "first")
        other = self.home / "other workspace"
        second = self.checkout(other / "second")
        (second / "notes").write_text("draft")
        self.checkout(other / "nested" / "excluded")
        (other / "shortcut").symlink_to(self.repo)
        linked = self.work / "detached"
        self.git(self.repo, "worktree", "add", "--quiet", "--detach", linked)
        missing = self.home / "missing"
        data = report(DJINN, [self.work, other], [second, self.repo, missing])
        self.assertEqual([row["root"] for row in data["projects"]],
                         sorted(map(str, [self.repo, second, linked, missing])))
        self.assertEqual(data["summary"], dict(total=4, clean=1, changed=1, detached=1,
                                               unavailable=1, conflict=0, pending=0, staged=0,
                                               unstaged=1, conflicts=0, ahead=0, behind=0, attention=2))
        self.assertFalse(perform(DJINN, self.row(linked), "sync")[0])
        self.assertEqual(report(DJINN, [], [])["projects"], [])

    def test_stage_one_literal_path_and_check_in_only_the_index(self):
        name = "-left * λ.txt"
        (self.repo / name).write_text("one")
        (self.repo / "other").write_text("ignored by this action")
        self.assertFalse(perform(DJINN, self.row(), "stage", path=".")[0])
        self.assertTrue(perform(DJINN, self.row(), "stage", path=name)[0])
        self.assertEqual(self.git(self.repo, "ls-files", "-z"), os.fsencode(name) + b"\0")
        self.assertTrue(perform(DJINN, self.row(), "unstage", path=name)[0])
        self.assertTrue((self.repo / name).is_file())
        self.assertTrue(perform(DJINN, self.row(), "stage", path=name)[0])
        (self.repo / name).write_text("two")
        row = self.row()
        self.assertEqual((row["staged"], row["unstaged"]), (1, 2))
        self.assertFalse(perform(DJINN, row, "commit", message="   ")[0])
        self.assertFalse(perform(DJINN, row, "publish")[0])
        self.assertTrue(perform(DJINN, row, "commit", message="-literal message")[0])
        self.assertEqual(self.git(self.repo, "show", "HEAD:" + name), b"one")
        self.assertEqual((self.repo / name).read_text(), "two")
        self.assertEqual(self.git(self.repo, "ls-tree", "--name-only", "-z", "HEAD"),
                         os.fsencode(name) + b"\0")

    def test_changed_staged_bytes_and_branch_require_another_review(self):
        self.record(self.repo, "base")
        (self.repo / "sample").write_text("viewed")
        self.git(self.repo, "add", "sample")
        row = self.row()
        (self.repo / "sample").write_text("edited")
        self.git(self.repo, "add", "sample")
        self.assertEqual(row["changes"], self.row()["changes"])
        self.assertFalse(perform(DJINN, row, "commit", message="Check in")[0])
        current = self.row()
        self.git(self.repo, "switch", "--quiet", "-c", "other")
        self.assertFalse(perform(DJINN, current, "unstage", path="sample")[0])
        self.assertEqual(self.git(self.repo, "show", "HEAD:sample"), b"base")
        self.assertEqual(self.git(self.repo, "show", ":sample"), b"edited")

    def test_rename_is_one_change_and_directory_replacement_is_not(self):
        self.record(self.repo, "base")
        self.git(self.repo, "mv", "sample", "after")
        self.assertTrue(perform(DJINN, self.row(), "unstage", path="after")[0])
        self.assertEqual(self.git(self.repo, "diff", "--cached", "--name-only"), b"")
        (self.repo / "sample").mkdir()
        (self.repo / "sample/new").write_text("unselected")
        self.assertFalse(perform(DJINN, self.row(), "stage", path="sample")[0])
        self.assertEqual(self.git(self.repo, "ls-files"), b"sample\n")

    def test_unresolved_and_pending_merges_are_separate_and_read_only(self):
        self.record(self.repo, "base")
        self.git(self.repo, "switch", "--quiet", "-c", "topic")
        self.record(self.repo, "topic")
        self.git(self.repo, "switch", "--quiet", "main")
        self.record(self.repo, "main")
        self.git(self.repo, "merge", "--no-edit", "topic", code=1)
        row = self.row()
        self.assertEqual((row["state"], row["operation"], row["conflicts"], row["unstaged"]),
                         ("conflict", "merge", 1, 0))
        self.assertFalse(perform(DJINN, row, "stage", path="sample")[0])
        (self.repo / "sample").write_text("resolved")
        self.git(self.repo, "add", "sample")
        data = report(DJINN, [self.work], [])
        self.assertEqual(data["summary"]["pending"], 1)
        self.assertEqual(data["summary"]["conflicts"], 0)
        self.assertFalse(perform(DJINN, data["projects"][0], "commit", "Merge")[0])

    def test_local_tracking_report_never_fetches(self):
        self.record(self.repo, "initial")
        self.assertFalse(self.row()["origin"])
        source = self.home / "remote"
        self.git(self.home, "clone", "--quiet", "--local", self.repo, source)
        self.git(source, "config", "user.name", "Local fixture")
        self.git(source, "config", "user.email", "local@example.invalid")
        self.git(self.repo, "remote", "add", "origin", source)
        self.assertIsNone(self.row()["behind"])
        self.git(self.repo, "fetch", "origin")
        self.record(source, "remote")
        self.assertEqual(self.row()["behind"], 0)
        self.git(self.repo, "fetch", "origin")
        self.record(self.repo, "local")
        data = report(DJINN, [self.work], [])
        self.assertEqual(data["summary"]["attention"], 1)
        for key in ("ahead", "behind"):
            self.assertEqual(data["summary"][key], 1)
            self.assertEqual(data["projects"][0][key], 1)

    def test_sync_requires_clean_checkout_and_fast_forward(self):
        self.record(self.repo, "base")
        source = self.home / "local origin"
        self.git(self.home, "clone", "--quiet", "--no-local", self.repo, source)
        self.git(source, "config", "user.name", "Local fixture")
        self.git(source, "config", "user.email", "local@example.invalid")
        self.git(self.repo, "remote", "add", "origin", source)
        self.record(source, "incoming")
        draft = self.repo / "draft"
        draft.write_text("not staged")
        self.assertFalse(perform(DJINN, self.row(), "sync")[0])
        self.assertFalse((self.repo / ".git/FETCH_HEAD").exists())
        draft.unlink()
        self.assertTrue(perform(DJINN, self.row(), "sync")[0])
        self.assertEqual((self.repo / "sample").read_text(), "incoming")
        self.record(source, "theirs", "from origin")
        self.record(self.repo, "ours", "local")
        before = self.git(self.repo, "rev-parse", "HEAD")
        self.assertFalse(perform(DJINN, self.row(), "sync")[0])
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), before)
        self.assertFalse((self.repo / "from origin").exists())

    def test_sensitive_result_isolated_and_staging_audit_enforced(self):
        marker = "gh" + "p_" + secrets.token_hex(18)
        other = self.checkout(self.work / "second")
        (other / marker).write_text("draft")
        (self.repo / "draft").write_text(marker)
        data = report(DJINN, [self.work], [])
        self.assertNotIn(marker, json.dumps(data))
        self.assertEqual(data["summary"]["unavailable"], 1)
        self.assertEqual(data["summary"]["changed"], 1)
        withheld, = (row for row in data["projects"] if row["state"] == "unavailable")
        self.assertEqual(withheld["root"], "")
        self.assertFalse(perform(DJINN, withheld, "sync")[0])
        ok, message = perform(DJINN, self.row(), "stage", path="draft")
        self.assertFalse(ok)
        self.assertNotIn(marker, message)
        self.assertEqual(self.git(self.repo, "ls-files"), b"")


if __name__ == "__main__":
    unittest.main()
