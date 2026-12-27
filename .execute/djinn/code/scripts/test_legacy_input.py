# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Exercise private legacy vault input through the real CLI and a disposable POSIX terminal."""

import os
from pathlib import Path
import secrets
import select
import subprocess
import tempfile
import termios
import time
import unittest


DJINN = Path(__file__).resolve().parents[3] / "djinn.an"


def synthetic_metadata():
    """Correct framing only. Cancellation and format tests never unlock this record."""
    return b"\n".join([
        b"salt=" + secrets.token_hex(16).encode(),
        b"iterations=10000",
        b"nonce=" + secrets.token_hex(12).encode(),
        b"wrapped=" + secrets.token_hex(48).encode(),
        b"verifier=" + secrets.token_hex(32).encode(),
    ])


class LegacyInputTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="djinn legacy input ")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.project = self.home / "project"
        (self.project / ".execute").mkdir(parents=True)
        self.vault = self.home / "local vault"
        self.vault.mkdir(mode=0o700)
        self.path = self.vault / "root-key.txt"
        self.phrase = secrets.token_urlsafe(24).encode() + " π".encode()
        self.options = dict(
            cwd=self.project, umask=0o077, start_new_session=True,
            env={"HOME": temporary.name, "TMPDIR": temporary.name, "PATH": "/usr/bin:/bin"},
        )

    def invoke(self, *args, data=b"", expected=1, timeout=10):
        result = subprocess.run(
            [DJINN, *args], input=data, capture_output=True, timeout=timeout, **self.options,
        )
        self.assertEqual(result.returncode, expected)
        output = result.stdout + result.stderr
        self.assertFalse(self.phrase in output)
        self.assertNotIn(b"Vault passphrase", output)
        return output

    def terminal(self, *args, typed, expected):
        master, slave = os.openpty()
        process = None
        try:
            original = termios.tcgetattr(slave)
            self.assertTrue(original[3] & termios.ECHO)
            process = subprocess.Popen(
                [DJINN, *args, "--vault", self.vault],
                stdin=slave, stdout=slave, stderr=slave, **self.options,
            )
            output = b""
            deadline = time.monotonic() + 10
            while b"Vault passphrase (input hidden):" not in output:
                self.assertLess(time.monotonic(), deadline, "no hidden passphrase prompt")
                if select.select([master], [], [], 0.1)[0]:
                    output += os.read(master, 4096)
                elif process.poll() is not None:
                    self.fail("command exited before the passphrase prompt")
            self.assertFalse(termios.tcgetattr(slave)[3] & termios.ECHO)
            os.write(master, typed)
            self.assertEqual(process.wait(timeout=180), expected)
            self.assertEqual(termios.tcgetattr(slave), original)
            while select.select([master], [], [], 0)[0]:
                output += os.read(master, 4096)
            self.assertFalse(self.phrase in output)
            return output
        finally:
            if process is not None and process.poll() is None:
                process.kill()
                process.wait()
            os.close(slave)
            os.close(master)

    def test_hidden_init_and_piped_legacy_recovery(self):
        # Ctrl-U clears the line and Backspace removes an entire UTF-8 character.
        typed = b"discard\x15" + self.phrase + "λ".encode() + b"\x7f\r"
        self.terminal("vault", "init", typed=typed, expected=0)
        lines = self.path.read_bytes().split(b"\n")
        self.assertEqual(len(lines), 5)
        self.assertEqual(lines[1], b"iterations=10000")
        default = self.project / ".execute/djinn-runtime/vault"
        default.parent.mkdir(exist_ok=True)
        self.vault.rename(default)
        result = self.invoke("vault", "unlock", data=self.phrase, expected=0, timeout=180)
        self.assertIn(b"vault is unlocked", result)
        for path in self.home.rglob("*"):
            if path.is_file():
                self.assertFalse(self.phrase in path.read_bytes())

    def test_cancel_and_empty_input_restore_terminal_and_publish_nothing(self):
        self.terminal("vault", "init", typed=self.phrase + b"\x03", expected=1)
        self.invoke("vault", "init", "--vault", self.vault)
        self.assertFalse(self.path.exists())
        self.path.write_bytes(synthetic_metadata())
        self.terminal("vault", "unlock", typed=self.phrase + b"\x04", expected=1)
        source = self.home / "sample"
        source.write_bytes(b"disposable note")
        self.terminal("seal", source, typed=self.phrase + b"\x03", expected=1)
        self.assertEqual(list(self.vault.iterdir()), [self.path])

    def test_only_canonical_v1_metadata_reaches_input(self):
        def refused():
            output = self.invoke("vault", "unlock", "--vault", self.vault)
            self.assertIn(b"invalid v1 root key metadata", output)

        original = synthetic_metadata()
        wrapped = original.index(b"wrapped=") + len(b"wrapped=")
        for data in (
            original.replace(b"iterations=10000", b"iterations=20000"),
            original.replace(b"iterations=10000\n", b""),
            b"salt=z" + original[6:],
            original.replace(b"nonce=", b"extra="),
            original[:wrapped] + b"\x00" + original[wrapped + 1:],
            original[:-1], original + b"\n", original + b"\niterations=10000",
            original + bytes(65536),
        ):
            self.path.write_bytes(data)
            refused()
        self.path.unlink()
        elsewhere = self.home / "metadata"
        elsewhere.write_bytes(original)
        self.path.symlink_to(elsewhere)
        refused()
        self.path.unlink()
        os.mkfifo(self.path, mode=0o600)
        refused()
        self.path.unlink()
        self.path.mkdir()
        refused()


if __name__ == "__main__":
    unittest.main()
