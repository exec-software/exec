# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
"""Black-box checks of the installed broker with separate operator and requester processes."""

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import secrets
import select
import shutil
import subprocess
import sys
import tempfile
import termios
import time
import unittest


CLI = [Path(__file__).resolve().parents[3] / "djinn.an", "vault", "agent"]
CONSUMER = r"""
#include <unistd.h>
#include <string.h>

const char contract[] = "DJINN_VAULT_CONSUMER_V1";

int main(void) {
    char data[256];
    int n = read(0, data, sizeof(data));
    if (n < 12 || n == sizeof(data) || read(0, data + n, 1) != 0)
        return 1;
    /* A noisy synthetic consumer demonstrates that both output streams stay private. */
    write(1, data, n);
    write(2, data, n);
    return memcmp(data, "synthetic:", 10) != 0;
}
"""


def controlling_terminal():
    os.setsid()
    fcntl.ioctl(1, termios.TIOCSCTTY, 0)


@unittest.skipUnless(sys.platform == "linux", "local Linux broker")
class AgentTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="Djinn approval ")
        self.addCleanup(work.cleanup)
        self.base = Path(work.name).resolve()
        self.env = dict(HOME=str(self.base), PATH=os.defpath, LANG="C.UTF-8")
        self.project, self.folder = self.base / "project", self.base / "backup"
        self.project.mkdir()
        self.folder.mkdir(mode=0o700)
        (self.project / ".git").mkdir()
        (self.project / ".git/HEAD").touch()
        self.value = b"synthetic:" + secrets.token_hex(24).encode()
        self.phrase = secrets.token_hex(20).encode()
        self.tag = b"private-" + secrets.token_hex(8).encode()
        self.observed = bytearray()
        self.action = "check-sample"
        self.consumer = self.base / "consumer"

    def tearDown(self):
        for data in (self.tag, self.phrase, self.value):
            self.assertFalse(data in self.observed, "private input reached a public stream")
        self.assertEqual(list(self.project.iterdir()), [self.project / ".git"])
        self.assertEqual(list((self.project / ".git").iterdir()), [self.project / ".git/HEAD"])

    def client(self, *args, root=None):
        return subprocess.Popen([*CLI, *args], cwd=root or self.project, env=self.env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, start_new_session=True)

    def result(self, child, success):
        try:
            out, err = child.communicate(timeout=15)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
        self.observed.extend(out + err)
        self.assertNotIn(b"Traceback", out + err)
        self.assertEqual(child.returncode == 0, success)
        if not success:
            self.assertFalse(out.strip())
            return None
        return json.loads(out)

    @contextmanager
    def operator(self, *args, success=True, pipe=None):
        master, slave = os.openpty()
        child = None
        try:
            child = subprocess.Popen([*CLI, *args, "--vault", self.folder], cwd=self.project,
                                     stdin=slave if pipe is None else subprocess.PIPE,
                                     stdout=slave, stderr=slave, preexec_fn=controlling_terminal,
                                     env=self.env)
            if pipe is not None:
                child.stdin.write(pipe)
                child.stdin.close()
            pending = bytearray()

            def wait(text, reply=None):
                target = text.encode()
                deadline = time.monotonic() + 15
                while target not in pending:
                    self.assertLess(time.monotonic(), deadline, f"waiting for {text}")
                    self.assertIsNone(child.poll(), f"operator closed before {text}")
                    if select.select([master], [], [], 0.1)[0]:
                        chunk = os.read(master, 4096)
                        self.observed.extend(chunk)
                        pending.extend(chunk)
                del pending[:pending.index(target) + len(target)]
                if reply is not None:
                    self.assertFalse(termios.tcgetattr(slave)[3] & termios.ECHO)
                    os.write(master, reply + b"\n")

            yield wait
            self.assertEqual(child.wait(timeout=15) == 0, success)
            while select.select([master], [], [], 0)[0]:
                self.observed.extend(os.read(master, 4096))
            self.assertNotIn(b"Traceback", self.observed)
        finally:
            if child and child.poll() is None:
                child.kill()
                child.wait()
            os.close(master)
            os.close(slave)

    def populate(self, piped=False):
        with self.operator("init") as wait:
            wait("Vault passphrase: ", self.phrase)
            wait("Confirm passphrase: ", self.phrase)
        with self.operator("put", *(["--stdin"] if piped else []),
                           pipe=self.value if piped else None) as wait:
            wait("Private record tag: ", self.tag)
            wait("Vault passphrase: ", self.phrase)
            if not piped:
                wait("Record value: ", self.value)
        self.assertEqual([p.name for p in self.folder.iterdir()], ["records.djn"])
        files = (self.folder / "records.djn", self.base / ".config/djinn/keys/agent.key")
        for path in files:
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            for data in (self.tag, self.phrase, self.value):
                self.assertFalse(data in path.read_bytes(), "private data stored in the clear")

    def handler(self):
        if not shutil.which("cc", path=os.defpath):
            self.skipTest("consumer fixture needs a local C compiler")
        subprocess.run(["cc", "-x", "c", "-", "-o", self.consumer], cwd=self.base,
                       check=True, input=CONSUMER.encode(), env=self.env)
        self.consumer.chmod(0o700)
        return ["serve", self.action, "--consumer", self.consumer]

    def test_real_approval_is_once_and_project_bound(self):
        self.populate(piped=True)
        with self.operator(*self.handler()) as wait:
            wait("Offering ")
            self.result(self.client("list", root=self.base), False)
            self.assertEqual(self.result(self.client("list"), True), {"actions": [self.action]})
            self.result(self.client("use", "other"), False)
            request = self.client("use", self.action)
            wait("approve once: ", self.action.encode())
            wait("Private record tag: ", self.tag)
            wait("Vault passphrase: ", self.phrase)
            self.assertEqual(self.result(request, True), {"status": "completed"})
        self.result(self.client("use", self.action), False)
        self.result(self.client("list"), False)

    def test_decline_and_expiry_close_the_offer_without_an_unlock(self):
        args = self.handler()
        with self.operator(*args, success=False) as wait:
            wait("Offering ")
            request = self.client("use", self.action)
            wait("approve once: ", b"decline")
            self.result(request, False)
        with self.operator(*args, "--seconds", "1", success=False) as wait:
            wait("Offering ")
        self.result(self.client("list"), False)
        self.assertNotIn(b"Vault passphrase", self.observed)

    def test_rotate_and_remove_with_private_operator_input(self):
        self.populate()
        with self.operator("verify") as wait:
            wait("Vault passphrase: ", self.phrase)
        with self.operator("put", "--replace") as wait:
            wait("Private record tag: ", self.tag)
            wait("Vault passphrase: ", self.phrase)
            wait("Record value: ", self.value + b"-next")
        with self.operator("remove") as wait:
            wait("Private record tag: ", self.tag)
            wait("Vault passphrase: ", self.phrase)
            wait("Type remove to confirm: ", b"remove")
        with self.operator("inventory") as wait:
            wait("Vault passphrase: ", self.phrase)

    def test_admin_requires_terminal_and_argument_errors_hide_input(self):
        self.result(self.client("init", "--vault", self.folder), False)
        self.result(self.client("use", self.action, "--unknown", self.tag.decode()), False)
        self.assertEqual(list(self.folder.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
