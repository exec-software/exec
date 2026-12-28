# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Black-box the installed Git frontend with private, disposable repositories only."""

import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import unittest


HERE = Path(__file__).absolute().parent
BACKEND = HERE / "vcs-git.sh"
DJINN = HERE.parents[2] / "djinn.an"


class GitFrontendTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn git integration ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.project = self.home / "first checkout"
        self.canary = secrets.token_hex(18)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(
            HOME=str(self.home), XDG_CONFIG_HOME=str(self.home / "config"),
            GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0",
            GIT_ALLOW_PROTOCOL="file", GIT_CEILING_DIRECTORIES=str(self.home),
        )
        self.vcs("init", self.project.name, project=self.home)
        self.configure(self.project)

    def git(self, root, *args, code=0):
        # Fixture setup and independent verification use the same transport,
        # without parsing any of the CLI responses under test.
        result = subprocess.run(
            [BACKEND, "-C", root, *args], cwd=self.home, env=self.env,
            stdin=subprocess.DEVNULL, capture_output=True, timeout=30,
        )
        self.assertEqual(result.returncode, code, "unexpected fixture Git status")
        return result.stdout

    def configure(self, repo):
        (repo / ".execute").mkdir(exist_ok=True)
        self.git(repo, "config", "--local", "user.name", "Djinn local tests")
        self.git(repo, "config", "--local", "user.email", "fixture@example.invalid")
        self.git(repo, "config", "--local", "core.hooksPath", os.devnull)
        self.git(repo, "config", "--local", "commit.gpgsign", "false")
        # A managed project can acquire local runtime logs while under test.
        exclude = repo / ".git/info/exclude"
        exclude.parent.mkdir(exist_ok=True)
        with exclude.open("a", encoding="utf-8") as handle:
            handle.write("\n/.execute/djinn-runtime/\n")

    def vcs(self, verb, *args, project=None, code=0):
        result = subprocess.run(
            [DJINN, "vcs", "--project", project or self.project, "--backend", "git",
             verb, *args],
            cwd=self.home, env=self.env, stdin=subprocess.DEVNULL,
            text=True, capture_output=True, timeout=60,
        )
        self.assertNotIn(self.canary, result.stdout + result.stderr, "credential disclosure")
        self.assertEqual(result.returncode, code, f"{verb}: {result.stdout[:800]}")
        report = json.loads(result.stdout)
        self.assertIsInstance(report, dict)
        if code == 0:
            self.assertEqual(report["backend"], "git")
            self.assertTrue(report["action"].startswith(verb), report["action"])
        return report

    def revision(self, repo, ref="HEAD"):
        return self.git(repo, "rev-parse", "--verify", ref).decode("ascii").strip()

    def record(self, path, content, repo=None):
        root = repo or self.project
        (root / path).write_text(content, encoding="utf-8")
        self.vcs("stage", "--", path, project=root)
        self.vcs("commit", "-m", "Record " + path, project=root)
        return self.revision(root)

    def test_standalone_git_repository_uses_the_same_audit_without_managed_files(self):
        (self.project / ".execute").rmdir()
        self.record("plain.txt", "ordinary source\n")
        (self.project / "plain.txt").write_text("gh" + "p_" + self.canary)
        self.vcs("stage", "plain.txt", code=1)
        self.assertEqual(self.git(self.project, "show", ":plain.txt"), b"ordinary source\n")
        self.assertFalse((self.project / ".execute").exists())

    def test_staging_keeps_gits_same_timestamp_content_check(self):
        # Model a filesystem with coarse timestamps. Git re-reads a same-size
        # file when its stat information is as recent as the index itself.
        self.git(self.project, "config", "core.trustctime", "false")
        path = self.project / "draft"
        index = self.project / ".git/index"
        path.write_bytes(b"base")
        clock = 1700000000 * 10**9
        os.utime(path, ns=(clock, clock))
        self.git(self.project, "add", "draft")
        os.utime(index, ns=(clock, clock))
        path.write_bytes(b"main")
        os.utime(path, ns=(clock, clock))
        self.vcs("stage", "draft")
        self.assertEqual(self.git(self.project, "show", ":draft"), b"main")

    def test_stage_unstage_history_and_literal_paths(self):
        first = self.record("read me.txt", "initial\n")
        identify = self.vcs("identify")
        self.assertEqual(identify["branch"], "main")
        self.assertEqual(identify["revision"], first)
        odd = "-draft λ\tpart\n2.txt"
        (self.project / odd).write_text("notes\n", encoding="utf-8")
        (self.project / "read me.txt").write_text("updated\n", encoding="utf-8")
        self.vcs("stage", "--", "read me.txt", odd)
        changes = {c["path"]: c for c in self.vcs("status")["changes"]}
        for name in (odd, "read me.txt"):
            self.assertTrue(changes[name]["staged"])
            self.assertTrue(changes[name]["state"])
        staged = self.vcs("diff", "--staged")["changes"]
        self.assertEqual({entry["path"] for entry in staged}, {odd, "read me.txt"})
        self.vcs("unstage", "--", odd)
        self.assertTrue((self.project / odd).is_file())
        self.assertNotIn(os.fsencode(odd), self.git(self.project, "ls-files", "-z").split(b"\0"))
        changes = {c["path"]: c for c in self.vcs("status")["changes"]}
        self.assertFalse(changes[odd]["staged"])
        self.assertTrue(changes["read me.txt"]["staged"])
        self.vcs("stage", "--", odd)
        self.vcs("commit", "-m", "Update two files")
        second = self.revision(self.project)
        self.assertNotEqual(first, second)
        self.assertIn(os.fsencode(odd), self.git(self.project, "ls-files", "-z").split(b"\0"))
        self.assertEqual(self.vcs("status")["changes"], [])
        commits = self.vcs("history", "read me.txt")["commits"]
        self.assertEqual([c["revision"] for c in commits], [second, first])
        self.assertEqual(commits[0]["parents"], [first])
        self.assertEqual(commits[1]["parents"], [])

    def test_move_remove_and_keep_working_copy(self):
        self.record("old name", "first")
        self.record("keep locally", "second")
        self.vcs("move", "old name", "new name")
        self.assertFalse((self.project / "old name").exists())
        self.assertEqual((self.project / "new name").read_text(), "first")
        self.vcs("remove", "--cached", "keep locally")
        self.assertEqual((self.project / "keep locally").read_text(), "second")
        self.assertEqual(self.git(self.project, "ls-files", "-z"), b"new name\0")
        self.vcs("commit", "-m", "Move and untrack")
        self.vcs("remove", "new name")
        self.assertFalse((self.project / "new name").exists())
        self.assertEqual(self.git(self.project, "ls-files", "-z"), b"")

    def test_branch_lifecycle(self):
        initial = self.record("seed.txt", "shared")
        self.vcs("branch", "create", "topic")
        self.assertIn("topic", self.vcs("branch", "list")["branches"])
        self.vcs("branch", "switch", "topic")
        self.assertEqual(self.vcs("identify")["branch"], "topic")
        self.vcs("branch", "rename", "topic", "renamed")
        self.assertEqual(self.vcs("identify")["branch"], "renamed")
        self.vcs("branch", "switch", "main")
        self.vcs("branch", "delete", "renamed")
        self.git(self.project, "show-ref", "--verify", "--quiet", "refs/heads/renamed", code=1)
        self.assertEqual(self.revision(self.project), initial)

    def test_publish_clone_fetch_and_fast_forward_only_sync(self):
        first = self.record("shared.md", "first\n")
        bare = self.home / "local bare remote.git"
        self.git(self.home, "init", "--quiet", "--bare", "--template=",
                 "--initial-branch=main", bare)
        self.git(self.project, "remote", "add", "origin", bare)
        self.vcs("publish")
        self.assertEqual(self.revision(bare, "refs/heads/main"), first)
        peer = self.home / "other checkout"
        self.vcs("clone", bare, peer.name, project=self.home)
        self.configure(peer)
        self.assertEqual(self.revision(peer), first)
        second = self.record("shared.md", "second\n", peer)
        self.vcs("publish", "origin", project=peer)
        self.vcs("fetch", "origin")
        self.assertEqual(self.revision(self.project, "refs/remotes/origin/main"), second)
        self.assertEqual(self.revision(self.project), first)
        self.assertEqual((self.project / "shared.md").read_text(), "first\n")
        self.vcs("sync")
        self.assertEqual(self.revision(self.project), second)
        self.assertEqual((self.project / "shared.md").read_text(), "second\n")

        # A regular merge would succeed, but sync must decline divergent tips.
        local = self.record("local-only", "ours")
        incoming = self.record("peer-only", "theirs", peer)
        self.vcs("publish", "origin", project=peer)
        self.vcs("sync", "origin", code=1)
        self.assertEqual(self.revision(self.project), local)
        self.assertEqual(self.revision(bare, "refs/heads/main"), incoming)
        self.assertFalse((self.project / "peer-only").exists())
        self.assertFalse((self.project / ".git/MERGE_HEAD").exists())

    def test_publish_refuses_removed_secrets_and_sensitive_commit_messages(self):
        # Bypass the frontend only to model an existing, unaudited local history.
        # Both clean tips keep a normal tracked file, and the mirrors start empty.
        for location in ("file", "message"):
            with self.subTest(location=location):
                repo = self.home / (location + " history")
                bare = self.home / (location + " mirror.git")
                self.vcs("init", repo.name, project=self.home)
                self.configure(repo)
                self.git(self.home, "init", "--quiet", "--bare", "--template=",
                         "--initial-branch=main", bare)
                self.git(repo, "remote", "add", "origin", bare)
                marker = "gh" + "p_" + self.canary
                (repo / "public.md").write_text("public notes\n", encoding="utf-8")
                content = marker if location == "file" else "temporary notes"
                (repo / "draft.md").write_text(content, encoding="utf-8")
                self.git(repo, "add", "--", "public.md", "draft.md")
                body = marker if location == "message" else "ordinary description"
                self.git(repo, "commit", "--quiet", "-m", "Record drafts", "-m", body)
                rejected = self.revision(repo)
                self.git(repo, "rm", "--quiet", "--", "draft.md")
                self.git(repo, "commit", "--quiet", "-m", "Remove draft")
                self.assertEqual(self.git(repo, "ls-tree", "--name-only", "HEAD"), b"public.md\n")
                result = self.vcs("publish", "origin", project=repo, code=1)
                self.assertIn(rejected, result["error"])
                self.assertEqual(self.git(bare, "for-each-ref", "--format=%(refname)"), b"")

    def test_relative_clone_source_is_based_on_the_selected_project(self):
        # An identically named checkout in the process cwd must not win.
        self.record("source.txt", "caller directory")
        selected = self.home / "clone workspace"
        selected.mkdir()
        source = selected / self.project.name
        self.vcs("init", source.name, project=selected)
        self.configure(source)
        expected = self.record("source.txt", "selected project", source)
        copy = selected / "cloned tree"
        report = self.vcs("clone", source.name, copy.name, project=selected)
        self.assertEqual(report["revision"], expected)
        self.assertEqual(self.revision(copy), expected)
        self.assertEqual((copy / "source.txt").read_text(), "selected project")
        self.assertFalse((self.home / copy.name).exists())

    def test_review_uses_local_stub_and_rejects_sensitive_text_before_invocation(self):
        self.record("source.txt", "initial")
        self.vcs("branch", "create", "topic/review")
        self.vcs("branch", "switch", "topic/review")
        self.record("source.txt", "updated")

        # Restrict PATH to the two runtime tools and our stub. There is no
        # fallback to the real GitHub client or its authentication settings.
        tools = self.home / "review tools"
        tools.mkdir()
        for name in ("git", "python3"):
            (tools / name).symlink_to(shutil.which(name))
        gh = tools / "gh"
        gh.write_text("""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

record = dict(args=sys.argv[1:], body=sys.stdin.read(), cwd=os.getcwd(),
              prompt=os.environ.get("GH_PROMPT_DISABLED"))
Path(os.environ["REVIEW_RECORD"]).write_text(json.dumps(record))
print("https://example.invalid/project/pull/7")
""", encoding="utf-8")
        gh.chmod(0o700)
        record = self.home / "review invocation.json"
        self.env = {k: v for k, v in self.env.items() if not k.startswith(("GH_", "GITHUB_"))}
        self.env.update(PATH=str(tools), REVIEW_RECORD=str(record))
        title = "Review λ and quoted 'filenames'"
        body = "First paragraph.\n\n* Keep $literal and --flags intact.\n"
        review = ("open", "--base", "main", "--title")
        report = self.vcs("review", *review, title, "--body", body)
        self.assertEqual(report["url"], "https://example.invalid/project/pull/7")
        called = json.loads(record.read_text())
        self.assertEqual(called["cwd"], str(self.project))
        self.assertEqual(called["prompt"], "1")
        self.assertEqual(called["args"], [
            "pr", "create", "--base", "main", "--head", "topic/review",
            "--title", title, "--body-file", "-",
        ])
        self.assertEqual(called["body"], body)
        record.unlink()
        marker = "gh" + "p_" + self.canary
        for field, subject, description in (("title", marker, body), ("body", title, marker)):
            with self.subTest(field=field):
                self.vcs("review", *review, subject, "--body", description, code=1)
                self.assertFalse(record.exists(), "sensitive text reached the review client")

    def test_local_unit_checkout_stays_out_of_the_parent_index(self):
        unit = self.home / "local source"
        self.vcs("init", unit.name, project=self.home)
        self.configure(unit)
        tip = self.record("library.txt", "local unit", unit)
        checkout = self.project / ".execute/djinn-void/units/library"
        self.vcs("unit", "add", "library", unit, code=1)
        self.assertFalse(checkout.exists())
        with (self.project / ".git/info/exclude").open("a", encoding="utf-8") as handle:
            handle.write("/.execute/djinn-void/\n")
        self.assertEqual(self.vcs("unit", "list")["units"], [])
        self.vcs("unit", "add", "library", unit)
        self.assertEqual(self.revision(checkout), tip)
        item, = self.vcs("unit", "list")["units"]
        self.assertEqual((item["name"], item["revision"]), ("library", tip))
        self.assertEqual(self.vcs("status")["changes"], [])
        self.vcs("unit", "add", "library", unit, code=1)
        self.assertEqual(self.revision(checkout), tip)

    def test_stage_rejection_keeps_the_prior_index_and_releases_the_lock(self):
        self.record("seed", "initial")
        (self.project / "seed").write_text("safe pending change")
        self.vcs("stage", "seed")
        index = self.project / ".git/index"
        before = index.read_bytes()
        (self.project / "new file").write_text("ordinary content")
        path = self.project / "draft"
        path.write_text("gh" + "p_" + self.canary)
        self.vcs("stage", "--", "new file", "draft", code=1)
        self.assertEqual(index.read_bytes(), before)
        self.assertFalse(index.with_name("index.lock").exists())
        self.assertEqual(self.git(self.project, "show", ":seed"), b"safe pending change")
        path.write_text("clean replacement")
        self.vcs("stage", "--", "new file", "draft")
        self.assertEqual(self.git(self.project, "show", ":draft"), b"clean replacement")

    def test_commit_rechecks_staged_contents_and_redacts(self):
        initial = self.record("note.md", "initial\n")
        path = self.project / "note.md"
        path.write_text("gh" + "p_" + self.canary, encoding="utf-8")
        self.git(self.project, "add", "--", path.name)
        path.write_text("harmless working copy\n", encoding="utf-8")
        self.vcs("commit", "-m", "This must be refused", code=1)
        self.assertEqual(self.revision(self.project), initial)
        self.assertIn(self.canary.encode(), self.git(self.project, "show", ":note.md"))
        for log in (self.project / ".execute").rglob("*"):
            if log.is_file():
                self.assertFalse(self.canary.encode() in log.read_bytes(), "credential in log")

    def test_conflicts_exit_and_pending_merge(self):
        self.record("draft.md", "base\n")
        self.vcs("branch", "create", "topic")
        self.vcs("branch", "switch", "topic")
        self.record("draft.md", "topic\n")
        self.vcs("branch", "switch", "main")
        self.record("draft.md", "main\n")
        self.git(self.project, "merge", "--no-edit", "topic", code=1)
        report = self.vcs("conflicts", code=2)
        self.assertEqual(report["conflictCount"], 1)
        entry, = report["repositories"][0]["conflicts"]
        self.assertEqual(entry, {"path": "draft.md", "status": "UU", "stages": [1, 2, 3]})
        (self.project / "draft.md").write_text("resolved\n", encoding="utf-8")
        self.vcs("stage", "draft.md")
        repo, = self.vcs("conflicts")["repositories"]
        self.assertEqual((repo["state"], repo["operation"]), ("pending", "merge"))


if __name__ == "__main__":
    unittest.main()
