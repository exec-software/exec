# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Black-box tests of the installed notes command using disposable projects and keys."""

import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
import subprocess
import tempfile
import unittest


KIT = Path(__file__).resolve().parents[4]
DJINN = KIT / ".execute/djinn.an"
OBJECTS = Path(".execute/djinn-runtime/warehouse/objects")


class NotesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn notes ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.repo = self.home / "public repo"
        (self.repo / ".execute").mkdir(parents=True)
        self.objects = self.repo / OBJECTS
        self.key = self.home / "local keys" / "notebook.key"
        self.output = self.home / "recovered.md"
        self.phrase = secrets.token_urlsafe(32).encode()
        self.title_marker = secrets.token_hex(16)
        self.source = self.home / f"{self.title_marker} λ\nresearch.md"
        self.body_marker = secrets.token_hex(24).encode()
        self.source.write_bytes(self.body_marker + b"\x00\xff\r\n" + os.urandom(4200))
        self.source.chmod(0o600)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.notes("init")
        self.key_bytes = self.key.read_bytes()

    def git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.repo, env=self.env, capture_output=True,
            timeout=30, check=True,
        ).stdout.decode().splitlines()

    def check_private(self, data, *, show_title=False):
        forbidden = [
            self.body_marker, self.phrase, os.fsencode(self.key), os.fsencode(self.output),
        ]
        if not show_title:
            forbidden.append(self.title_marker.encode())
        if hasattr(self, "key_bytes"):
            forbidden.append(self.key_bytes)
        self.assertFalse(any(value in data for value in forbidden), "private data leaked")

    def notes(self, *args, cwd=None, key=None, phrase=None, refuse=False, stdin=None):
        data = (self.phrase if phrase is None else phrase) + b"\n"
        result = subprocess.run(
            [DJINN, "notes", *args, "--key", key or self.key, "--passphrase-stdin"],
            cwd=cwd or self.repo, env=self.env, capture_output=True,
            input=data if stdin is None else None, stdin=stdin, timeout=30,
        )
        self.check_private(result.stderr)
        self.check_private(result.stdout, show_title=args[0] == "list" and not refuse)
        self.assertNotIn(b"Traceback", result.stdout + result.stderr)
        self.assertEqual(result.returncode, 4 if refuse else 0, f"notes {args[0]} exit")
        return result.stdout.decode().strip()

    def seal(self):
        identifier = self.notes("seal", self.source)
        self.assertRegex(identifier, r"^[0-9a-f]{64}$")
        blob = (self.objects / identifier).read_bytes()
        self.assertEqual(hashlib.sha256(blob).hexdigest(), identifier)
        self.assertEqual(len(blob) % 4096, 0)
        self.check_private(blob)
        return identifier

    def refuse_open(self, identifier, destination=None, **options):
        path = destination or self.output
        self.notes("open", identifier, "--out", path, refuse=True, **options)
        self.assertFalse(os.path.lexists(path), "failed decryption published output")

    def test_public_git_round_trip_and_private_logs(self):
        self.git("init", "--quiet", "--template=")
        for filename in (".gitattributes", ".gitignore"):
            shutil.copy(KIT / filename, self.repo)
        first, second = self.seal(), self.seal()
        self.assertNotEqual(first, second)
        self.assertNotEqual(
            (self.objects / first).read_bytes(), (self.objects / second).read_bytes(),
        )
        self.git("add", "--all")
        subprocess.run([DJINN, "audit", "--staged"], cwd=self.repo, env=self.env,
                       capture_output=True, timeout=30, check=True)
        self.assertEqual(set(self.git("ls-files")), {
            ".gitattributes", ".gitignore", str(OBJECTS / first), str(OBJECTS / second),
        })
        self.git("-c", "user.name=Djinn Test", "-c", "user.email=test@example.invalid",
                 "commit", "--quiet", "-m", "Test encrypted objects")
        clone = self.home / "new checkout"
        self.git("clone", "--quiet", "--no-local", "--template=", str(self.repo), str(clone))
        self.refuse_open(first, cwd=clone, key=self.home / "missing.key")
        self.assertEqual(self.notes("verify", cwd=clone), "Authenticated 2 note object(s).")
        listing = self.notes("list", cwd=clone)
        self.assertEqual(listing.splitlines(), [
            f"{identifier}\t{json.dumps(self.source.name)}"
            for identifier in sorted((first, second))
        ])
        self.notes("open", first, "--out", self.output, cwd=clone)
        self.assertEqual(self.output.read_bytes(), self.source.read_bytes())
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o600)
        for root in (self.repo, clone):
            for path in root.rglob("*"):
                self.check_private(os.fsencode(path.relative_to(root)))
                if path.is_file():
                    self.check_private(path.read_bytes())

    def test_verify_reports_only_a_count_and_refuses_empty_or_mixed_stores(self):
        self.notes("verify", refuse=True)
        self.objects.mkdir(parents=True)
        self.notes("verify", refuse=True)
        first = self.seal()
        self.assertEqual(self.notes("verify"), "Authenticated 1 note object(s).")
        other = self.key.with_name("other.key")
        self.notes("init", key=other)
        self.notes("verify", key=other, refuse=True)
        self.notes("seal", self.source, key=other, refuse=True)
        self.assertEqual([p.name for p in self.objects.iterdir()], [first])
        (self.objects / "unreadable").write_bytes(b"invalid")
        self.notes("verify", refuse=True)
        self.notes("seal", self.source, refuse=True)
        self.assertEqual({p.name for p in self.objects.iterdir()}, {first, "unreadable"})
        # A known-good independent object remains recoverable.
        self.notes("open", first, "--out", self.output)
        self.assertEqual(self.output.read_bytes(), self.source.read_bytes())

    def test_secret_in_title_or_body_is_refused_before_publication(self):
        marker = "gh" + "p_" + "Z" * 36
        self.source.write_bytes(b"draft\x00" + marker.encode())
        self.notes("seal", self.source, refuse=True)
        other = self.home / (marker + ".md")
        other.write_text("clean draft", encoding="utf-8")
        other.chmod(0o600)
        self.notes("seal", other, refuse=True)
        self.assertFalse(self.objects.exists())

    def test_wrong_key_passphrase_and_permissions(self):
        self.assertEqual(stat.S_IMODE(self.key.parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.key.stat().st_mode), 0o600)
        identifier = self.seal()
        other = self.key.with_name("other.key")
        self.notes("init", key=other)
        self.refuse_open(identifier, key=other)
        self.refuse_open(identifier, phrase=secrets.token_urlsafe(32).encode())
        self.notes("list", key=other, refuse=True)
        self.key.chmod(0o644)
        self.refuse_open(identifier)
        self.key.chmod(0o600)
        self.key.parent.chmod(0o755)
        self.refuse_open(identifier)
        self.key.parent.chmod(0o700)
        self.key.write_bytes(self.key_bytes[:-1] + bytes([self.key_bytes[-1] ^ 1]))
        self.refuse_open(identifier)

    def test_refuse_overwrite_and_short_passphrase(self):
        self.notes("init", refuse=True)
        self.assertEqual(self.key.read_bytes(), self.key_bytes)
        another = self.key.with_name("another.key")
        self.notes("init", key=another, phrase=b"short", refuse=True)
        self.assertFalse(another.exists())
        identifier = self.seal()
        self.output.write_bytes(b"keep this file")
        self.notes("open", identifier, "--out", self.output, refuse=True)
        self.assertEqual(self.output.read_bytes(), b"keep this file")
        alias = self.home / "already linked"
        alias.symlink_to(self.output)
        self.notes("open", identifier, "--out", alias, refuse=True)
        self.assertTrue(alias.is_symlink())
        self.assertEqual(self.output.read_bytes(), b"keep this file")

    def test_private_sources_outputs_and_read_only_inputs(self):
        self.source.chmod(0o644)
        error = self.notes("seal", self.source, refuse=True)
        self.assertIn("0600", error)
        self.assertFalse(self.objects.exists())
        folder = self.home / "research"
        folder.mkdir()
        folder.chmod(0o755)
        self.source = self.source.rename(folder / self.source.name)
        self.source.chmod(0o400)
        error = self.notes("seal", self.source, refuse=True)
        self.assertIn("0700", error)
        self.assertFalse(self.objects.exists())
        for directory in (folder, self.key.parent):
            self.addCleanup(directory.chmod, 0o700)
            directory.chmod(0o500)
        self.key.chmod(0o400)
        identifier = self.seal()
        self.refuse_open(identifier, folder / "output")
        folder.chmod(0o755)
        self.refuse_open(identifier, folder / "output")
        folder.chmod(0o700)
        self.notes("open", identifier, "--out", folder / "output")
        self.assertEqual((folder / "output").read_bytes(), self.source.read_bytes())

    def test_passphrase_is_one_bounded_utf8_record(self):
        another = self.key.with_name("new.key")
        for data in (
            self.phrase + b"\nsecond line", self.phrase + b"\x00", self.phrase + b"\xff",
            self.phrase + b"\rtext", b"a" * 1025,
        ):
            self.notes("init", key=another, phrase=data, refuse=True)
            self.assertFalse(another.exists())
        self.assertEqual(self.notes("list", phrase=self.phrase + b"\r"), "")

    def test_direct_passphrase_file_must_be_private_and_outside_git(self):
        path = self.home / "phrase"
        path.write_bytes(self.phrase)
        path.chmod(0o644)
        with path.open("rb") as stream:
            error = self.notes("list", stdin=stream, refuse=True)
            self.assertIn("0600", error)
        path.chmod(0o400)
        with path.open("rb") as stream:
            self.assertEqual(self.notes("list", stdin=stream), "")
        other = self.home / "checkout"
        other.mkdir(mode=0o700)
        (other / ".git").mkdir()
        path = path.rename(other / path.name)
        with path.open("rb") as stream:
            self.notes("list", stdin=stream, refuse=True)

    def test_missing_terminal_never_falls_back_to_echoed_input(self):
        result = subprocess.run(
            [DJINN, "notes", "list", "--key", self.key],
            cwd=self.repo, env=self.env, capture_output=True, start_new_session=True,
            input=self.phrase + b"\n", timeout=30,
        )
        self.check_private(result.stdout + result.stderr)
        self.assertEqual(result.returncode, 4)
        self.assertIn(b"secure passphrase input unavailable", result.stdout + result.stderr)

    def test_authentication_survives_a_recomputed_public_id(self):
        identifier = self.seal()
        path = self.objects / identifier
        blob = bytearray(path.read_bytes())
        blob[-1] ^= 1
        path.write_bytes(blob)
        self.refuse_open(identifier)
        changed = hashlib.sha256(blob).hexdigest()
        path.rename(self.objects / changed)
        self.refuse_open(changed)
        self.notes("verify", refuse=True)
        self.notes("list", refuse=True)
        self.refuse_open("../" + changed)

    def test_private_paths_outside_projects_and_git(self):
        identifier = self.seal()
        elsewhere = self.home / "linked checkout"
        elsewhere.mkdir()
        (elsewhere / ".git").write_text("gitdir: ../unrelated")
        for root in (self.repo, elsewhere):
            folder = root / "private"
            folder.mkdir(mode=0o700)
            key = folder / "local.key"
            self.notes("init", key=key, refuse=True)
            self.assertFalse(key.exists())
            self.refuse_open(identifier, folder / "result")
            source = folder / "draft"
            source.write_bytes(b"synthetic fixture")
            source.chmod(0o600)
            self.notes("seal", source, refuse=True)
        self.assertEqual(list(self.objects.iterdir()), [self.objects / identifier])

    def test_symlinks_and_hardlinks_do_not_cross_file_boundaries(self):
        identifier = self.seal()
        alias = self.home / "alias"
        alias.symlink_to(self.repo, target_is_directory=True)
        self.refuse_open(identifier, alias / "export")
        link = self.key.with_name("link")
        link.symlink_to(self.key)
        self.refuse_open(identifier, key=link)
        self.notes("seal", link, refuse=True)
        link.unlink()
        os.link(self.key, link)
        self.refuse_open(identifier)
        link.unlink()
        stash = self.home / "outside objects"
        self.objects.rename(stash)
        self.objects.symlink_to(stash, target_is_directory=True)
        self.refuse_open(identifier)
        self.notes("seal", self.source, refuse=True)
        self.assertEqual(list(stash.iterdir()), [stash / identifier])

    def test_listing_failure_suppresses_earlier_titles(self):
        self.seal()
        # Even an error after the first valid object must suppress the partial listing.
        (self.objects / "zz-invalid").write_bytes(b"invalid")
        self.notes("list", refuse=True)

    def test_both_authenticated_layers_match_the_documented_format(self):
        # Read the new test object independently of the provider. Authenticate
        # the outer layer again after changing the inner tag to isolate its check.
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric.x25519 import (
            X25519PrivateKey, X25519PublicKey,
        )
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM, ChaCha20Poly1305
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
        from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

        identifier = self.seal()
        blob = (self.objects / identifier).read_bytes()
        header = blob[:64]
        local = self.key_bytes
        unlock = Scrypt(salt=local[8:24], length=32, n=131072, r=8, p=1).derive(self.phrase)
        raw = ChaCha20Poly1305(unlock).decrypt(local[24:36], local[36:], local[:36])
        private = X25519PrivateKey.from_private_bytes(raw)
        shared = private.exchange(X25519PublicKey.from_public_bytes(header[8:40]))

        def derive(material, layer, salt=header):
            return HKDF(hashes.SHA256(), 32, salt, b"djinn/notes/v1/" + layer).derive(material)

        outer = AESGCM(derive(shared, b"outer"))
        inner = outer.decrypt(header[40:52], blob[64:], header)
        self.check_private(inner)
        payload = ChaCha20Poly1305(derive(raw, b"inner")).decrypt(header[52:], inner, header)
        title = self.source.name.encode()
        body = self.source.read_bytes()
        prefix = len(title).to_bytes(2, "big") + len(body).to_bytes(4, "big")
        self.assertTrue(payload.startswith(prefix + title + body))
        fresh = header[:40] + os.urandom(24)
        inner_cipher = ChaCha20Poly1305(derive(raw, b"inner", fresh))
        updated = inner_cipher.encrypt(fresh[52:], payload, fresh)
        bad_tag = updated[:-1] + bytes([updated[-1] ^ 1])
        outer = AESGCM(derive(shared, b"outer", fresh))
        changed = fresh + outer.encrypt(fresh[40:52], bad_tag, fresh)
        other_id = hashlib.sha256(changed).hexdigest()
        (self.objects / other_id).write_bytes(changed)
        self.refuse_open(other_id)
        self.notes("verify", refuse=True)

    def test_provider_comes_from_the_installed_kit(self):
        decoy = self.repo / ".execute/djinn/code/scripts/notes.py"
        decoy.parent.mkdir(parents=True)
        decoy.write_text("raise SystemExit(11)\n")
        self.seal()


if __name__ == "__main__":
    unittest.main()
