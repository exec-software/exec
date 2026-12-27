# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Read a disposable legacy Matrix/Ny vault with independent Python implementations."""

import hashlib
from pathlib import Path
import secrets
import subprocess
import tempfile
import unittest

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


DJINN = Path(__file__).resolve().parents[3] / "djinn.an"


class LegacyInteropTests(unittest.TestCase):
    def test_passphrase_wrapped_root_and_binary_entry(self):
        with tempfile.TemporaryDirectory(prefix="djinn legacy ") as temporary:
            home = Path(temporary)
            project = home / "project"
            project.mkdir(mode=0o700)
            (project / ".execute").mkdir(mode=0o700)
            vault = home / "local vault"
            vault.mkdir(mode=0o700)
            phrase = secrets.token_urlsafe(32).encode("ascii")
            payload = bytes(range(256)) + secrets.token_bytes(19)
            source = home / "fixture.bin"
            source.touch(mode=0o600)
            source.write_bytes(payload)

            def run(*args):
                # A clean environment forces the interactive root-unwrapping path.
                result = subprocess.run(
                    [DJINN, *args, "--vault", vault],
                    cwd=project,
                    env={"HOME": temporary, "TMPDIR": temporary, "PATH": "/usr/bin:/bin"},
                    umask=0o077,
                    input=phrase + b"\n",
                    capture_output=True,
                    timeout=180,
                )
                self.assertEqual(result.returncode, 0, f"djinn {args[0]} failed")
                self.assertFalse(phrase in result.stdout + result.stderr)

            run("vault", "init")
            run("seal", source, "--name", "fixture")

            lines = (vault / "root-key.txt").read_text(encoding="ascii").splitlines()
            metadata = dict(line.split("=", 1) for line in lines)
            self.assertEqual(set(metadata), {"salt", "iterations", "nonce", "wrapped", "verifier"})
            salt = bytes.fromhex(metadata["salt"])
            rounds = int(metadata["iterations"])
            self.assertEqual(len(salt), 16)
            self.assertEqual(rounds, 10_000)
            wrapping = hashlib.pbkdf2_hmac("sha256", phrase, salt, rounds, dklen=32)
            # The legacy verifier hashes the lowercase hex text of the wrapping key.
            expected = hashlib.sha256(wrapping.hex().encode("ascii")).hexdigest()
            self.assertTrue(secrets.compare_digest(metadata["verifier"], expected))
            root = ChaCha20Poly1305(wrapping).decrypt(
                bytes.fromhex(metadata["nonce"]), bytes.fromhex(metadata["wrapped"]), b"",
            )
            self.assertEqual(len(root), 32)
            store = HKDF(
                algorithm=hashes.SHA256(), length=32, salt=b"default", info=b"vault/default",
            ).derive(root)

            lines = (vault / "index.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            name, digest, wrapped, nonce_hex, location = lines[0].split("|")
            self.assertEqual(name, "fixture")
            self.assertEqual(digest, hashlib.sha256(payload).hexdigest())
            entry = vault / "entries" / f"{digest}.sealed"
            self.assertEqual(location, str(entry))
            nonce = bytes.fromhex(nonce_hex)
            entry_key = ChaCha20Poly1305(store).decrypt(nonce, bytes.fromhex(wrapped), b"")
            self.assertEqual(len(entry_key), 32)
            recovered = ChaCha20Poly1305(entry_key).decrypt(
                nonce, entry.read_bytes(), bytes.fromhex(digest),
            )
            self.assertTrue(secrets.compare_digest(recovered, payload))


if __name__ == "__main__":
    unittest.main()
