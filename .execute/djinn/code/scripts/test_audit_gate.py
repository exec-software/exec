# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Exercise the installed scanner and Git hook without changing a real index."""

import os
from pathlib import Path
import runpy
import secrets
import shutil
import subprocess
import tempfile
import unittest


KIT = Path(__file__).resolve().parents[4]
DJINN = KIT / ".execute/djinn.an"
AUDITS = Path(".execute/djinn-runtime/audits")
OBJECTS = Path(".execute/djinn-runtime/warehouse/objects")


class AuditGateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="djinn gate ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "managed"
        self.runtime = self.root / ".execute/djinn-runtime"
        self.runtime.mkdir(parents=True)
        self.manifest = self.root / "djinn.test.nildata"
        self.baseline = self.root / AUDITS / "integrity-manifest.nildata"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.canary = secrets.token_hex(18)
        self.marker = "gh" + "p_" + self.canary
        self.command("git", "init", "--quiet", "--template=")

    def command(self, *args, code=0, data="", cwd=None):
        done = subprocess.run(
            args, cwd=cwd or self.root, capture_output=True, text=True, input=data,
            timeout=60, env=self.env, check=False,
        )
        output = done.stdout + done.stderr
        self.assertFalse(self.canary in output, "an audit printed a credential")
        self.assertEqual(done.returncode, code, output[:800])
        return output

    def audit(self, *args, **kwargs):
        return self.command(DJINN, "audit", *args, **kwargs)

    def test_hidden_unknown_extensions_and_direct_file_targets(self):
        paths = [
            ".env", ".github/workflows/ci.yml", ".execute/code/main.cpp", "Dockerfile",
            "code/build/worker.h", "module.hvb", "private.PEM", "custom.unknown",
        ]
        for name in paths:
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("test\n" + self.marker)
        output = self.audit(code=1)
        for name in paths:
            self.assertIn(name + ":2", output)
        self.assertIn(".env:2", self.audit(".env", code=1))
        self.assertIn("findings reported", self.audit("Dockerfile", "--no-gate"))
        self.assertIn("input line 2", self.audit("--stdin", data="ok\n" + self.marker, code=1))
        self.audit("--stdin", data="no credentials")
        for log in self.runtime.rglob("*"):
            if log.is_file():
                self.assertFalse(self.canary.encode() in log.read_bytes(), "log disclosure")

    def test_incomplete_inputs_and_options_fail_closed(self):
        for args in [
            ["missing"], ["--config", "missing"], ["--detectors", "typo"],
            ["--detectors", "secrets,typo"], ["--config"], ["--detectors"],
            ["--unknown"], ["--staged", "--no-gate"], ["--stdin", "--config", "unknown"],
        ]:
            self.assertNotIn("clean", self.audit(*args, code=1))
        self.manifest.write_text("invalid syntax")
        self.audit("--no-gate", code=1)
        self.manifest.write_text('nildata 1\nobject\n  audit is "anything"\nend object\n')
        self.audit(code=1)
        self.manifest.unlink()
        other = self.root.parent / "outside"
        other.write_text("private")
        (self.root / "link").symlink_to(other)
        os.mkfifo(self.root / "pipe")
        output = self.audit("--no-gate", code=1)
        self.assertIn("/link:0", output)
        self.assertIn("/pipe:0", output)

    def test_failed_integrity_checks_never_bless_changes(self):
        shutil.copy(KIT / "djinn.execute.nildata", self.manifest)
        path = self.root / "a=b.txt"
        path.write_text("first")
        self.audit("--detectors", "secrets,integrity")
        original = self.baseline.read_bytes()
        path.write_text("second")
        for _ in range(2):
            self.assertIn("integrity:", self.audit(code=1))
        self.audit("--no-gate")
        self.assertEqual(self.baseline.read_bytes(), original)
        path.write_text(self.marker)
        self.audit("--accept-integrity", code=1)
        self.assertEqual(self.baseline.read_bytes(), original)
        path.write_text("second")
        self.audit("--accept-integrity")
        self.audit()
        self.assertNotEqual(self.baseline.read_bytes(), original)
        path.unlink()
        self.audit(code=1)
        self.audit(code=1)

    def test_all_actions_gate_selected_project_even_when_disabled(self):
        # The refusal precedes SDK discovery and execution. Program arguments
        # must never be parsed as the scanner's own controls.
        self.manifest.write_text((KIT / "djinn.execute.nildata").read_text().replace(
            "enabled is true", "enabled is false").replace("gateBuild is true", "gateBuild is false"))
        (self.root / ".env").write_text(self.marker)
        for action in ("build", "check", "test", "run"):
            args = ["--", "--no-gate", "--detectors", "integrity"] if action == "run" else []
            output = self.command(
                DJINN, action, "--project", self.root, *args, code=1, cwd=self.root.parent,
            )
            self.assertIn("github-token", output)
        self.assertFalse(self.baseline.exists())

    def test_agent_vault_headers_remain_private_after_renaming(self):
        for marker in ("DJINNBK1", "DJINNBR1"):
            path = self.root / "renamed.bin"
            path.write_bytes(marker.encode() + bytes(32))
            self.assertIn("vault data", self.audit(path.name, code=1))
            self.audit("--stdin", data=marker + " fixture", code=1)
            self.command("git", "add", "--", path)
            path.write_text("ordinary bytes")
            self.assertIn("vault data", self.audit("--staged", code=1))

    def test_staged_blobs_not_working_copies_or_gitignore(self):
        path = self.root / "a file with\ntwo lines.conf"
        (self.root / ".gitignore").write_text("*.conf\n")
        path.write_text(self.marker)
        self.command("git", "add", "-f", "--", path)
        path.write_text("clean")
        self.audit()
        self.assertIn(r"with\ntwo lines.conf", self.audit("--staged", code=1))
        self.command("git", "add", "--", path)
        path.write_text(self.marker)
        self.audit("--staged")
        self.audit(code=1)
        private = self.root / ".env.local"
        private.write_text("even without a detectable credential")
        self.command("git", "add", "-f", "--", private)
        self.assertIn("private file", self.audit("--staged", code=1))

    def test_commit_policy_for_local_files_and_nonregular_entries(self):
        paths = ["notes.PEM", "id_ecdsa", "id_ed25519_sk", ".netrc", ".git-credentials",
                 "local.p8", "private.kdbx", "dump.nycrash", "draft.unsealed", "records.djn",
                 ".djinn/vault/index.txt", ".execute/vault/old",
                 ".execute/djinn-runtime/logs/djinn.log",
                 ".execute/djinn-runtime/audits/bootstrap.nildata"]
        for name in paths:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("local metadata")
        (self.root / "link").symlink_to("config")
        self.command("git", "add", "-f", "--", *paths, "link")
        output = self.audit("--staged", code=1)
        self.assertEqual(output.count("private file staged"), len(paths))
        self.assertIn("expected a merged regular file", output)

    def test_directory_names_are_scanned_and_redacted(self):
        folder = self.root / self.marker
        folder.mkdir()
        (folder / "public.md").write_text("normal")
        self.command("git", "add", "--", folder)
        for args in ([], ["--staged"], ["--accept-integrity"]):
            self.assertIn("[redacted path]", self.audit(*args, code=1))
        self.assertFalse(self.baseline.exists())

    def test_key_marker_and_warehouse_are_enforced_even_without_a_key(self):
        path = self.root / "arbitrary"
        path.write_bytes(b"DJINN" + b"K01" + os.urandom(76))
        self.assertIn("local key", self.audit(code=1))
        path.unlink()
        directory = self.root / OBJECTS
        directory.mkdir(parents=True)
        invalid = directory / ("0" * 64)
        invalid.write_bytes(b"plain text")
        self.command("git", "add", invalid)
        for args in ([], ["--staged"]):
            self.assertIn("warehouse object", self.audit(*args, code=1))

    def test_legacy_commands_cannot_write_keys_or_indexes_in_a_project(self):
        vault = self.runtime / "vault"
        vault.mkdir(mode=0o700)
        self.command(DJINN, "vault", "init", code=1)
        self.command(DJINN, "vault", "init", "--vault", vault, code=1)
        draft = self.root / "draft.md"
        draft.write_text("sample")
        self.command(DJINN, "seal", draft, code=1)
        self.command(DJINN, "seal", draft, "--vault", vault, code=1)
        self.assertEqual(list(vault.iterdir()), [])

    def test_runtime_links_never_receive_log_or_baseline_writes(self):
        external = self.root.parent / "external"
        external.mkdir()
        sentinel = external / "untouched"
        sentinel.write_text("unchanged")
        logs = self.runtime / "logs"
        logs.mkdir()
        (logs / "djinn.log").symlink_to(sentinel)
        (self.runtime / "audits").symlink_to(external, target_is_directory=True)
        self.audit("--accept-integrity", code=1)
        self.assertEqual(sentinel.read_text(), "unchanged")
        self.assertEqual(list(external.iterdir()), [sentinel])

    def test_real_pre_commit_blocks_a_leak_in_the_index(self):
        for name in ("hoard", "void", "templates", "licensing", "api", "archive",
                     "runtime/audits", "runtime/logs", "runtime/warehouse"):
            (self.root / ".execute" / f"djinn-{name}").mkdir(parents=True, exist_ok=True)
        shutil.copy(KIT / "setup.sh", self.root)
        shutil.copy(DJINN, self.root / ".execute/djinn.an")
        scripts = self.root / ".execute/djinn/code/scripts"
        scripts.mkdir(parents=True)
        for name in ("vcs-git.sh", "vcs_objects.py"):
            shutil.copy(Path(__file__).with_name(name), scripts)
        self.command("./setup.sh", "--without-forge", "--install-hook")
        path = self.root / "code.c"
        path.write_text(self.marker)
        self.command("git", "add", "code.c")
        path.write_text("clean")
        self.assertIn("github-token", self.command("git", "hook", "run", "pre-commit", code=1))
        self.command("git", "add", "code.c")
        self.command("git", "hook", "run", "pre-commit")
        # An actual partial commit uses Git's temporary alternate index.
        identity = ("git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid")
        self.command(*identity, "commit", "--quiet", "-m", "clean fixture")
        original = self.command("git", "rev-parse", "HEAD")
        path.write_text(self.marker)
        output = self.command(*identity, "commit", "--quiet", "-m", "fixture",
                              "--only", "--", "code.c", code=1)
        self.assertIn("github-token", output)
        self.assertEqual(self.command("git", "rev-parse", "HEAD"), original)
        # The snapshot must decode a staged native blob even on a branch that
        # no longer carries a working copy of the Python object reader.
        (scripts / "vcs_objects.py").unlink()
        blob = runpy.run_path(str(Path(__file__).with_name("test_vcs_objects.py")))["blob"]
        raw, digest = blob(self.marker.encode())
        native = self.root / ".exec/objects" / digest[:2] / digest
        native.parent.mkdir(parents=True)
        native.write_bytes(raw)
        self.command("git", "add", "--", native)
        native.unlink()
        self.assertIn("github-token", self.command("git", "hook", "run", "pre-commit", code=1))


if __name__ == "__main__":
    unittest.main()
