# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Carry real Forge snapshots across local Git clones using only disposable fixtures."""

import json
import os
from pathlib import Path
import runpy
import secrets
import shutil
import subprocess
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
EXECUTE = HERE.parents[2]
DJINN = EXECUTE / "djinn.an"
FORGE = EXECUTE / "djinn-runtime/bin/exec-forge"
GIT = HERE / "vcs-git.sh"
READER = runpy.run_path(str(HERE / "vcs_objects.py"))
READ = READER["read_path"]
HEAD = ".exec/refs/HEAD"
TIP = ".exec/refs/heads/main"


class ForgeFrontendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.access(FORGE, os.X_OK) or not FORGE.with_suffix(".json").is_file():
            raise RuntimeError(
                "Install Forge before running this integration suite with "
                "python3 .execute/djinn/code/scripts/install-forge.py"
            )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn mixed vcs ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.repo = self.home / "first checkout"
        (self.repo / ".execute").mkdir(parents=True)
        self.env = {
            "HOME": tmp.name, "TMPDIR": tmp.name, "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8",
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "file",
            "GIT_CEILING_DIRECTORIES": tmp.name,
        }
        # Exercise the normal HOME lookup without consulting the developer's Forge identity.
        self.identity = "local-" + secrets.token_hex(10)
        (self.home / ".exec").mkdir()
        (self.home / ".exec/config.yaml").write_text(
            f"user_name: {self.identity}\nuser_email: fixture@example.invalid\n", encoding="utf-8",
        )
        self.marker = "gh" + "p_" + secrets.token_hex(18)
        self.git("init", "--quiet", "--initial-branch=main", "--template=")
        self.git("config", "user.name", "Djinn fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        for name in (".gitignore", ".gitattributes"):
            shutil.copyfile(EXECUTE.parent / name, self.repo / name)

    def command(self, *args, cwd=None, code=0):
        result = subprocess.run(
            args, cwd=cwd or self.repo, env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, timeout=120,
        )
        output = result.stdout + result.stderr
        self.assertFalse(self.marker.encode() in output, "synthetic credential leaked")
        self.assertNotIn(b"Traceback", output)
        self.assertEqual(result.returncode, code, output[:400])
        return result.stdout

    def git(self, *args, **kwargs):
        return self.command(GIT, *args, **kwargs)

    def vcs(self, verb, *args, cwd=None, code=0):
        backend = () if verb == "snapshot" else ("--backend", "forge")
        result = json.loads(self.command(DJINN, "vcs", *backend, verb, *args, cwd=cwd, code=code))
        self.assertEqual(result["backend"], "forge")
        self.assertEqual(result["action"], verb)
        if code:
            self.assertTrue(result["error"])
        return result

    def snapshot_tree(self, root, revision):
        """Walk the native commit and tree without using frontend status or history."""
        result = {}

        def read(oid, expected):
            kind, obj = READ(root / ".exec/objects" / oid[:2] / oid, oid)
            self.assertEqual(kind, expected)
            return obj

        def walk(oid, prefix=""):
            for name, item in read(oid, "tree")["entries"].items():
                if item["object_type"] == "tree":
                    walk(item["object_id"], prefix + name + "/")
                else:
                    result[prefix + name] = (item["mode"], read(item["object_id"], "blob")["data"])

        commit = read(revision, "commit")
        self.assertNotIn(self.identity, json.dumps(commit))
        self.assertEqual(commit["author"]["name"], "Djinn fixture")
        self.assertEqual(commit["author"]["email"], "fixture@example.invalid")
        walk(commit["tree"])
        return result

    def snapshot_contents(self, root, revision):
        return {name: data for name, (_, data) in self.snapshot_tree(root, revision).items()}

    def test_git_carries_two_independent_native_snapshots(self):
        self.vcs("init")
        self.assertEqual((self.repo / HEAD).read_bytes(), b"ref: heads/main\n")
        self.assertFalse((self.repo / TIP).exists())
        identity = self.vcs("identify")
        self.assertIsNone(identity["revision"])
        self.assertEqual(identity["branch"], "main")
        self.vcs("init", code=1)

        draft, binary, obsolete = "docs/nested/review λ.md", "code/bytes.bin", "old.txt"
        files = {draft: b"staged text\n", binary: bytes(range(256)), obsolete: b"old\n"}
        for name, data in files.items():
            target = self.repo / name
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(data)
        self.git("add", "--", *files)
        (self.repo / draft).write_bytes(b"local edit only\n")
        (self.repo / ".env").write_text("local example\n", encoding="utf-8")
        changes = self.vcs("status")["changes"]
        self.assertEqual({item["path"] for item in changes}, set(files))
        self.assertTrue(all(item["staged"] and item["state"] == "added" for item in changes))

        created = self.vcs("commit", "-m", "First snapshot")
        first = self.vcs("identify")["revision"]
        self.assertEqual(created["revision"], first)
        self.assertEqual(created["source"], "git-index")
        self.assertTrue(created["gitStaged"])
        self.assertRegex(first, r"^[0-9a-f]{64}$")
        self.assertEqual((self.repo / TIP).read_text().strip(), first)
        self.assertEqual(self.snapshot_contents(self.repo, first), files)
        self.assertEqual((self.repo / draft).read_bytes(), b"local edit only\n")
        self.assertEqual(self.vcs("status")["changes"], [])
        self.git("rev-parse", "--verify", "--quiet", "HEAD", code=1)
        index = self.git("ls-files", "-z").decode().split("\0")[:-1]
        self.assertIn(HEAD, index)
        self.assertIn(TIP, index)
        self.assertTrue(any(p.startswith(".exec/objects/") for p in index))
        self.assertFalse({".exec/config.yaml", ".exec/index", ".env"} & set(index))
        self.git("commit", "--quiet", "-m", "Git transport one")
        git_tip = self.git("rev-parse", "HEAD")
        self.git("add", "--", draft)
        self.git("rm", "--quiet", "--", obsolete)
        changes = self.vcs("status")["changes"]
        self.assertEqual({item["path"]: item["state"] for item in changes},
                         {draft: "modified", obsolete: "deleted"})
        self.vcs("snapshot", "-m", "Second snapshot")
        second = self.vcs("identify")["revision"]
        self.assertNotEqual(first, second)
        self.assertEqual(self.git("rev-parse", "HEAD"), git_tip)
        self.command(DJINN, "audit", "--staged")
        self.git("commit", "--quiet", "-m", "Git transport two")

        clone = self.home / "clean copy"
        self.git("clone", "--quiet", "--no-local", "--template=", "--", self.repo, clone)
        self.assertFalse((clone / ".exec/config.yaml").exists())
        self.assertFalse((clone / ".exec/index").exists())
        self.assertEqual(self.vcs("identify", cwd=clone)["revision"], second)
        self.assertEqual(self.snapshot_contents(clone, first), files)
        self.assertEqual(self.snapshot_contents(clone, second), {
            draft: b"local edit only\n", binary: files[binary],
        })
        history = self.vcs("history", cwd=clone)["commits"]
        self.assertEqual([item["revision"] for item in history], [second, first])
        self.assertEqual([item["parents"] for item in history], [[first], []])
        self.assertEqual([item["subject"] for item in history],
                         ["Second snapshot", "First snapshot"])
        self.assertEqual([c["revision"] for c in self.vcs("history", binary, cwd=clone)["commits"]],
                         [first])
        native = self.command(FORGE, "log", "--count", "2", cwd=clone)
        self.assertIn(f"commit {first}\n".encode(), native)
        self.assertIn(f"commit {second}\n".encode(), native)
        self.assertEqual(self.vcs("status", cwd=clone)["changes"], [])
        self.vcs("init", cwd=clone, code=1)
        self.assertEqual((clone / TIP).read_text().strip(), second)
        # The native history remains independently readable without a Git repository.
        standalone = self.home / "standalone"
        shutil.copytree(clone / ".exec", standalone / ".exec")
        self.assertEqual(self.command(FORGE, "log", "--count", "2", cwd=standalone), native)
        self.assertEqual(self.vcs("history", cwd=standalone)["commits"], history)

    def test_mode_only_changes_follow_the_index_through_history_and_clone(self):
        self.vcs("init")
        name = "bin/run"
        path = self.repo / name
        path.parent.mkdir()
        body = b"#!/bin/sh\nexit 0\n"
        path.write_bytes(body)
        (self.repo / "copy").write_bytes(body)
        self.git("add", "--chmod=-x", "--", name, "copy")
        path.chmod(0o755)  # Unstaged executable bits must not enter the snapshot.
        first = self.vcs("snapshot", "-m", "Two regular files")["revision"]
        self.assertEqual(self.snapshot_tree(self.repo, first), {
            name: (0o100644, body), "copy": (0o100644, body),
        })
        self.assertEqual(self.vcs("status")["changes"], [])
        path.chmod(0o644)
        self.git("update-index", "--chmod=+x", "--", name)
        status = self.vcs("status")
        self.assertEqual(status["changes"], [{"path": name, "state": "modified", "staged": True}])
        self.assertEqual(status["executableModesNotPreserved"], 0)
        result = self.vcs("snapshot", "-m", "Make run executable")
        second = result["revision"]
        self.assertEqual(result["parent"], first)
        self.assertEqual(result["executableModesNotPreserved"], 0)
        self.assertEqual(self.snapshot_tree(self.repo, second), {
            name: (0o100755, body), "copy": (0o100644, body),
        })
        self.assertFalse(path.stat().st_mode & 0o111)
        self.assertEqual(self.vcs("status")["changes"], [])
        self.vcs("snapshot", "-m", "Identical mode and contents", code=1)
        self.git("commit", "--quiet", "-m", "Transport file modes")
        clone = self.home / "mode clone"
        self.git("clone", "--quiet", "--no-local", "--template=", "--", self.repo, clone)
        self.assertEqual(self.vcs("status", cwd=clone)["changes"], [])
        self.assertEqual(self.snapshot_tree(clone, second)[name], (0o100755, body))
        self.assertEqual([c["revision"] for c in self.vcs("history", name, cwd=clone)["commits"]],
                         [second, first])
        self.assertEqual([c["revision"] for c in self.vcs("history", "copy", cwd=clone)["commits"]],
                         [first])
        self.git("update-index", "--chmod=-x", "--", name)
        third = self.vcs("snapshot", "-m", "Remove executable bit")["revision"]
        self.assertEqual(self.snapshot_tree(self.repo, third)[name], (0o100644, body))
        self.assertEqual([c["revision"] for c in self.vcs("history", name)["commits"]],
                         [third, second, first])

    def test_existing_objects_keep_their_original_compressed_bytes(self):
        self.vcs("init")
        folder = self.repo / "stable"
        folder.mkdir()
        (folder / "file").write_bytes(b"same content\n" * 32)
        self.git("add", "--", "stable")
        first = self.vcs("snapshot", "-m", "Existing native history")["revision"]
        original = {}
        for path in (self.repo / ".exec/objects").glob("*/*"):
            data = path.read_bytes()
            kind, record, raw = READER["_decode"](data, path.name)
            if kind == "commit":
                continue
            # Different Forge releases can produce different valid zstd frames.
            # Use a single raw block here to make that difference deterministic.
            size = data[1:5]
            block = ((len(raw) << 3) | 1).to_bytes(3, "little")
            encoded = data[:5] + b"\x28\xb5\x2f\xfd\xa0" + size + block + raw
            self.assertNotEqual(encoded, data)
            self.assertEqual(READER["read_object"](encoded, path.name), (kind, record))
            path.write_bytes(encoded)
            original[path.relative_to(self.repo)] = encoded
        self.assertEqual(len(original), 3)  # One blob, a subtree and the root.
        (self.repo / "other").write_bytes(b"new file")
        self.git("add", "--", *original, "other")
        second = self.vcs("snapshot", "-m", "Reused blob and subtree")
        self.assertEqual(second["parent"], first)
        for path, data in original.items():
            self.assertEqual((self.repo / path).read_bytes(), data)
            self.assertEqual(self.git("show", ":" + str(path)), data)
        self.assertEqual(self.vcs("status")["changes"], [])
        self.command(DJINN, "audit", "--staged")

    def test_verify_and_export_from_clone_and_standalone_store(self):
        self.vcs("init")
        self.assertEqual(self.vcs("verify"), {
            "backend": "forge", "action": "verify", "reachable": 0, "unreachable": 0, "removed": 0,
        })
        path = self.repo / "run"
        path.write_bytes(b"#!/bin/sh\nexit 0\n")
        self.git("add", "--chmod=+x", "--", "run")
        first = self.vcs("snapshot", "-m", "Initial content")["revision"]
        path.write_bytes(b"changed")
        self.git("add", "--chmod=-x", "--", "run")
        self.vcs("snapshot", "-m", "Changed content and mode")
        self.git("commit", "--quiet", "-m", "Transport history")
        clone = self.home / "clone"
        self.git("clone", "--quiet", "--no-local", "--template=", "--", self.repo, clone)
        standalone = self.home / "standalone"
        shutil.copytree(clone / ".exec", standalone / ".exec")
        for source in (clone, standalone):
            metadata = source / ".exec"
            before = {p: p.read_bytes() for p in metadata.rglob("*") if p.is_file()}
            count = len(list((metadata / "objects").glob("*/*")))
            self.assertEqual(self.vcs("verify", cwd=source), {
                "backend": "forge", "action": "verify", "reachable": count,
                "unreachable": 0, "removed": 0,
            })
            current = self.home / (source.name + " current")
            result = self.vcs("export", "../" + current.name, cwd=source)
            self.assertEqual(result["destination"], str(current))
            self.assertEqual(list(current.iterdir()), [current / "run"])
            self.assertEqual((current / "run").read_bytes(), b"changed")
            self.assertFalse((current / "run").stat().st_mode & 0o111)
            old = self.home / (source.name + " old")
            self.vcs("export", old, "--revision", first, "--project", source)
            self.assertEqual((old / "run").read_bytes(), b"#!/bin/sh\nexit 0\n")
            self.assertTrue((old / "run").stat().st_mode & 0o111)
            self.assertEqual(before, {p: p.read_bytes() for p in metadata.rglob("*") if p.is_file()})
        self.assertFalse((standalone / ".git").exists())

    def test_verify_and_export_refuse_invalid_data_or_unsafe_destinations(self):
        self.vcs("init")
        (self.repo / "file").write_bytes(b"fixture")
        self.git("add", "file")
        self.vcs("snapshot", "-m", "Baseline")
        existing = self.home / "existing"
        existing.mkdir()
        (existing / "untouched").write_bytes(b"keep")
        linked = self.home / "alias"
        linked.symlink_to(existing)
        other = self.home / "another project"
        (other / ".exec").mkdir(parents=True)
        for dest in (existing, linked, linked / "new", self.home / "missing" / "child",
                     other / ".exec/export", self.repo / ".git/export",
                     self.repo / ".exec/export", self.repo / ".execute/export"):
            self.vcs("export", dest, code=1)
        self.assertEqual((existing / "untouched").read_bytes(), b"keep")
        self.assertTrue(linked.is_symlink())
        self.assertFalse((existing / "new").exists())
        self.assertFalse((self.home / "missing").exists())
        self.assertFalse(any(self.home.rglob("export")))
        target = self.home / "recovery"
        self.vcs("export", target, "--revision", "0" * 64, code=1)
        self.assertFalse(target.exists())
        blob = next(p for p in (self.repo / ".exec/objects").glob("*/*")
                    if p.read_bytes().startswith(b"b"))
        blob.write_bytes(self.marker.encode())
        self.vcs("verify", code=1)
        self.vcs("export", target, code=1)
        self.assertFalse(target.exists())
        self.assertFalse(any(self.home.rglob(".djinn-export-*")))
        self.assertEqual(blob.read_bytes(), self.marker.encode())

    def test_recovery_commands_require_explicit_forge_and_verified_runtime(self):
        self.vcs("init")
        kit = self.home / "incomplete kit/.execute"
        scripts = kit / "djinn/code/scripts"
        scripts.mkdir(parents=True)
        shutil.copy2(DJINN, kit / "djinn.an")
        for provider in (*HERE.glob("vcs*.py"), GIT, HERE / "install-forge.py"):
            shutil.copy2(provider, scripts / provider.name)
        dest = self.home / "recovery"
        for action in (("verify",), ("export", dest)):
            response = json.loads(self.command(DJINN, "vcs", *action, code=1))
            self.assertEqual(response["backend"], "git")
            self.assertIn("requires --backend forge", response["error"])
            response = json.loads(self.command(
                kit / "djinn.an", "vcs", "--backend", "forge", *action, code=1,
            ))
            self.assertIn("verified Forge runtime required", response["error"])
        self.assertFalse(dest.exists())
        self.assertFalse(any(self.home.rglob(".djinn-export-*")))

    def test_snapshot_preserves_exact_names_and_includes_force_staged_files(self):
        self.vcs("init")
        files = {
            ".gitignore": b"ignored/\n",
            " leading space": b"left",
            "trailing space ": b"right",
            "ignored/\tname \u03bb\t": b"tab",
            "ignored/ name \u03bb ": b"space",
            "--snapshot": b"literal filename",
        }
        for name, body in files.items():
            path = self.repo / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(body)
        self.git("add", "-f", "--", *files)
        self.assertEqual({c["path"] for c in self.vcs("status")["changes"]}, set(files))
        revision = self.vcs("snapshot", "-m", "Preserve staged filenames")["revision"]
        self.assertEqual(self.snapshot_contents(self.repo, revision), files)
        self.assertEqual(self.vcs("status")["changes"], [])
        history = self.vcs("history", "ignored/\tname \u03bb\t")["commits"]
        self.assertEqual([item["revision"] for item in history], [revision])
        self.command(DJINN, "audit", "--staged")

    def test_unsupported_names_cannot_publish_an_incomplete_snapshot(self):
        self.vcs("init")
        for name in ("one\ntwo", "one\rtwo", "one\\two", "other/.exec/file"):
            with self.subTest(name=name):
                path = self.repo / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(b"fixture")
                self.git("add", "--", name)
                before = (self.repo / ".git/index").read_bytes()
                self.vcs("status", code=1)
                self.vcs("snapshot", "-m", "Unrepresentable filename", code=1)
                self.assertEqual((self.repo / ".git/index").read_bytes(), before)
                self.assertFalse((self.repo / TIP).exists())
                self.assertFalse((self.repo / ".exec/objects").exists())
                self.git("rm", "--cached", "--quiet", "--", name)

    def test_last_file_deletion_records_an_empty_native_tree(self):
        self.vcs("init")
        (self.repo / "last").write_bytes(b"")
        self.git("add", "last")
        first = self.vcs("snapshot", "-m", "Empty file")["revision"]
        self.assertEqual(self.snapshot_contents(self.repo, first), {"last": b""})
        self.git("rm", "--cached", "--quiet", "--", "last")
        second = self.vcs("snapshot", "-m", "Empty tree")["revision"]
        self.assertEqual(self.snapshot_contents(self.repo, second), {})
        self.assertTrue((self.repo / "last").is_file())
        self.assertEqual(self.vcs("status")["changes"], [])
        self.vcs("snapshot", "-m", "Still empty", code=1)
        self.assertEqual(self.vcs("identify")["revision"], second)
        history = self.vcs("history", "last")["commits"]
        self.assertEqual([item["revision"] for item in history], [second, first])

    def test_rejected_snapshot_preserves_index_and_tip(self):
        self.vcs("init")
        path = self.repo / "feature.txt"
        path.write_text("clean fixture\n")
        self.git("add", path.name)
        self.vcs("snapshot", "-m", "Baseline")
        tip = (self.repo / TIP).read_bytes()
        objects = set((self.repo / ".exec/objects").glob("*/*"))
        path.write_text(self.marker)
        self.git("add", path.name)
        path.write_text("unstaged correction")
        before = self.git("ls-files", "--stage", "-z")
        self.vcs("snapshot", "-m", "Refuse staged value", code=1)
        self.assertEqual(before, self.git("ls-files", "--stage", "-z"))
        self.git("add", path.name)
        self.vcs("commit", "-m", self.marker, code=1)
        self.assertEqual((self.repo / TIP).read_bytes(), tip)
        self.assertEqual(set((self.repo / ".exec/objects").glob("*/*")), objects)
        for path in (self.repo / ".execute").rglob("*"):
            if path.is_file():
                self.assertFalse(self.marker.encode() in path.read_bytes())

    def test_snapshot_requires_prior_objects_in_the_index_even_if_they_exist_locally(self):
        self.vcs("init")
        path = self.repo / "file"
        path.write_bytes(b"first")
        self.git("add", "file")
        first = self.vcs("snapshot", "-m", "Initial")["revision"]
        original = next(p for p in (self.repo / ".exec/objects").glob("*/*")
                        if p.read_bytes().startswith(b"b"))
        path.write_bytes(b"second")
        self.git("add", "file")
        self.vcs("snapshot", "-m", "Replace first version")
        # Rewinding only main would orphan the second revision in the public store.
        tip = (self.repo / TIP).read_bytes()
        (self.repo / TIP).write_text(first + "\n")
        self.git("add", TIP)
        (self.repo / TIP).write_bytes(tip)
        self.assertIn(b"unreferenced Forge history", self.command(DJINN, "audit", "--staged", code=1))
        self.git("add", TIP)
        self.git("rm", "--cached", "--", original.relative_to(self.repo))
        self.assertTrue(original.is_file())
        path.write_bytes(b"third")
        self.git("add", "file")
        before = self.git("ls-files", "--stage", "-z")
        self.assertIn(b"incomplete, invalid", self.command(DJINN, "audit", "--staged", code=1))
        self.vcs("snapshot", "-m", "Incomplete history", code=1)
        self.assertEqual(before, self.git("ls-files", "--stage", "-z"))
        self.assertEqual((self.repo / TIP).read_bytes(), tip)

    def test_staged_native_blob_is_decoded_before_audit(self):
        # Create a valid external Forge object without ever invoking a remote or a hook.
        fixture = self.home / "native"
        fixture.mkdir()
        self.command(FORGE, "init", cwd=fixture)
        (fixture / "sample").write_text(self.marker, encoding="ascii")
        self.command(FORGE, "add", "sample", cwd=fixture)
        self.command(FORGE, "commit", "-m", "Synthetic fixture", cwd=fixture)
        source = next(p for p in (fixture / ".exec/objects").glob("*/*")
                      if p.read_bytes().startswith(b"b"))
        target = self.repo / source.relative_to(fixture)
        target.parent.mkdir(parents=True)
        shutil.copyfile(source, target)
        self.git("add", "-f", "--", target.relative_to(self.repo))
        result = self.command(DJINN, "audit", "--staged", code=1)
        self.assertIn(b"github-token", result)

    def test_unsupported_forge_operation_does_not_change_git(self):
        self.vcs("init")
        self.vcs("branch", "create", "unavailable", code=1)
        self.assertEqual(self.git("symbolic-ref", "HEAD").strip(), b"refs/heads/main")
        self.assertFalse((self.repo / TIP).exists())


if __name__ == "__main__":
    unittest.main()
