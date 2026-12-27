# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Exercise the read-only conflict monitor using disposable local checkouts."""

import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).absolute().parent
BACKEND = HERE / "vcs-git.sh"
PROVIDER = HERE / "vcs_conflicts.py"
scan = runpy.run_path(str(PROVIDER))["scan"]


class ConflictTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn conflict tests ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")

    def git(self, root, *args, code=0):
        result = subprocess.run(
            [BACKEND, "-C", root, "-c", "user.name=Local fixture",
             "-c", "user.email=local@example.invalid", "-c", "core.hooksPath=/dev/null",
             "-c", "merge.renames=false", *args],
            env=self.env, stdin=subprocess.DEVNULL, capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout

    def checkout(self, name):
        repo = self.home / name
        repo.mkdir(parents=True)
        self.git(repo, "init", "--quiet", "--initial-branch=main", "--template=")
        return repo

    def commit(self, repo, label):
        self.git(repo, "add", "--all")
        self.git(repo, "commit", "--quiet", "--message", label)

    def diverge(self, repo, names):
        for name in names:
            (repo / name).write_text("shared\n")
        self.commit(repo, "shared")
        self.git(repo, "switch", "--quiet", "-c", "topic")
        for name in names:
            (repo / name).write_text("topic\n")
        self.commit(repo, "topic")
        self.git(repo, "switch", "--quiet", "main")
        for name in names:
            (repo / name).write_text("main\n")
        self.commit(repo, "main")

    def merge_conflict(self, repo, names):
        self.diverge(repo, names)
        self.git(repo, "merge", "--no-edit", "topic", code=1)

    def cli(self, cwd, *args, code=0, env=None):
        result = subprocess.run(
            [sys.executable, "-I", PROVIDER, *args],
            cwd=cwd, env=env or self.env, capture_output=True, timeout=30,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(len(result.stdout.splitlines()), 1)
        return json.loads(result.stdout)

    def test_merge_partial_resolution_and_pending_commit(self):
        repo = self.checkout("working area\n")
        odd = "-a\tline\nbreak " + os.fsdecode(b"\xff")
        self.merge_conflict(repo, [odd, "second"])
        nested = repo / "subdirectory"
        nested.mkdir()
        index = repo / ".git/index"
        before = index.read_bytes()
        report = self.cli(nested, code=2)
        self.assertEqual(index.read_bytes(), before)
        self.assertEqual(report["state"], "conflicts")
        self.assertEqual(report["conflictCount"], 2)
        self.assertEqual(report["notification"], "disabled")
        work, = report["repositories"]
        self.assertEqual(work["root"], str(repo))
        self.assertEqual(work["operation"], "merge")
        self.assertEqual(work["conflicts"], [
            {"path": name, "status": "UU", "stages": [1, 2, 3]}
            for name in (odd, "second")
        ])
        (repo / odd).write_text("resolved\n")
        self.git(repo, "add", "--", odd)
        work, = self.cli(repo, code=2)["repositories"]
        self.assertEqual([c["path"] for c in work["conflicts"]], ["second"])
        (repo / "second").write_text("resolved\n")
        self.git(repo, "add", "--", "second")
        work, = self.cli(repo)["repositories"]
        self.assertEqual(work["state"], "pending")
        self.assertEqual(work["operation"], "merge")
        self.assertEqual(work["conflicts"], [])
        self.commit(repo, "resolved")
        (repo / "marker text").write_text("<<<<<<< not an index entry\n")
        work, = self.cli(repo)["repositories"]
        self.assertEqual(work["state"], "clear")
        self.assertIsNone(work["operation"])

    def test_add_add_and_both_delete_modify_directions(self):
        repo = self.checkout("mixed stages")
        ours = repo / "deleted here"
        theirs = repo / "deleted there"
        both = repo / "new"
        ours.write_text("one base")
        theirs.write_text("another base")
        self.commit(repo, "shared")
        self.git(repo, "switch", "-c", "topic")
        ours.write_text("incoming")
        theirs.unlink()
        both.write_text("added on topic")
        self.commit(repo, "topic")
        self.git(repo, "switch", "main")
        ours.unlink()
        theirs.write_text("local")
        both.write_text("added on main")
        self.commit(repo, "main")
        self.git(repo, "merge", "--no-edit", "topic", code=1)
        report, code = scan([repo])
        self.assertEqual(code, 2)
        entries = report["repositories"][0]["conflicts"]
        self.assertEqual({c["path"]: (c["status"], c["stages"]) for c in entries}, {
            ours.name: ("DU", [1, 3]), theirs.name: ("UD", [1, 2]), both.name: ("AA", [2, 3]),
        })

    def test_linked_worktree_and_operations(self):
        repo = self.checkout("primary")
        self.diverge(repo, ["file"])
        linked = self.home / "linked tree"
        self.git(repo, "worktree", "add", "--quiet", "-b", "linked", linked, "main")
        for action in ("cherry-pick", "rebase"):
            with self.subTest(operation=action):
                self.git(linked, action, "topic", code=1)
                report, code = scan([repo, linked])
                self.assertEqual(code, 2)
                primary, secondary = report["repositories"]
                self.assertEqual(primary["state"], "clear")
                self.assertEqual(secondary["state"], "conflicts")
                self.assertEqual(secondary["operation"], action)
                self.git(linked, action, "--abort")

    def test_multiple_targets_discovery_and_environment_isolation(self):
        clear = self.checkout("clear")
        conflict = self.checkout("conflicting")
        self.merge_conflict(conflict, ["one"])
        self.checkout("ignored/deep")
        (self.home / "alias").symlink_to(conflict, target_is_directory=True)
        redirected = dict(self.env, GIT_DIR=str(clear / ".git"), GIT_WORK_TREE=str(clear),
                          GIT_INDEX_FILE=str(clear / ".git/index"))
        explicit = self.cli(self.home, clear, conflict, clear, code=2, env=redirected)
        discovered = self.cli(self.home, "--children", code=2)
        self.assertEqual(explicit, discovered)
        self.assertEqual(discovered["conflictCount"], 1)
        self.assertEqual([r["root"] for r in discovered["repositories"]],
                         [str(clear), str(conflict)])
        missing = self.home / "missing"
        report = self.cli(self.home, conflict, missing, code=1)
        self.assertEqual(report["state"], "incomplete")
        self.assertEqual(report["conflictCount"], 1)
        self.assertEqual(report["incompleteCount"], 1)
        self.assertEqual(self.cli(clear, "--children", code=1)["incompleteCount"], 1)

    def test_refuses_linked_roots_and_metadata(self):
        repo = self.checkout("repo")
        alias = self.home / "alias"
        alias.symlink_to(repo, target_is_directory=True)
        unsafe = self.home / "unsafe"
        unsafe.mkdir()
        (unsafe / ".git").symlink_to(repo / ".git", target_is_directory=True)
        with (repo / ".git/index").open("wb") as handle:
            handle.write(b"private backend diagnostic")
        with patch("subprocess.run") as backend:
            report, code = scan([alias, alias / ".." / repo.name, unsafe])
            self.assertEqual(code, 1)
            self.assertEqual(report["incompleteCount"], 3)
            backend.assert_not_called()
        result = self.cli(repo, code=1)
        self.assertEqual(result["repositories"][0]["error"], "git-read-failed")
        self.assertNotIn("private backend diagnostic", json.dumps(result))

    def test_notifications_are_opt_in_count_only_and_local(self):
        repo = self.checkout("private checkout name")
        output = self.home / "notification"
        stand_in = self.home / "notify-send"
        stand_in.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$NOTIFY_OUTPUT"\n')
        stand_in.chmod(0o700)
        env = dict(self.env, NOTIFY_OUTPUT=str(output), PATH=f"{self.home}:{self.env['PATH']}")
        self.assertEqual(self.cli(repo, "--notify", env=env)["notification"], "not-needed")
        self.merge_conflict(repo, ["private file", "another file"])
        self.assertEqual(self.cli(repo, code=2, env=env)["notification"], "disabled")
        self.assertFalse(output.exists())
        report = self.cli(repo, "--notify", code=2, env=env)
        self.assertEqual(report["notification"], "sent")
        message = output.read_text()
        self.assertIn("Unresolved paths: 2", message)
        self.assertIn("Affected checkouts: 1", message)
        self.assertNotIn("private", message)
        stand_in.write_text("#!/bin/sh\nexit 1\n")
        self.assertEqual(self.cli(repo, "--notify", code=2, env=env)["notification"], "failed")


if __name__ == "__main__":
    unittest.main()
