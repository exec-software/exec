# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
"""Exercise a real, disposable native operation with generated in-memory input only."""

import hashlib
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

if sys.platform == "linux":
    sys.path.append(str(Path(__file__).resolve().parent))
    import vault_consumer as consumer


_HANDLER = r"""
#include <fcntl.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <unistd.h>
#ifndef NO_MARKER
const char contract[] = "DJINN_VAULT_CONSUMER_V1";
#endif
int main(int argc, char **argv, char **env) {
    char cwd[32];
    struct stat input, out, err, sink;
    struct rlimit limit;
    if (argc != 1 || strcmp(argv[0], "djinn-vault-consumer") || env[0]) return 1;
    if (!getcwd(cwd, sizeof cwd) || strcmp(cwd, "/") || getsid(0) != getpid()) return 2;
    if (getrlimit(RLIMIT_CORE, &limit) || limit.rlim_cur || limit.rlim_max) return 3;
    if (fstat(0, &input) || !S_ISFIFO(input.st_mode)) return 4;
    if (stat("/dev/null", &sink) || fstat(1, &out) || fstat(2, &err)
        || sink.st_rdev != out.st_rdev || sink.st_rdev != err.st_rdev) return 5;
    for (int n = 3; n < 256; ++n) if (fcntl(n, F_GETFD) >= 0) return 6;
#ifdef STALL
    for (;;) pause();
#endif
#ifdef EARLY_EXIT
    return 0;
#endif
    unsigned char block[4096], check = 0;
    ssize_t n, total = 0;
    while ((n = read(0, block, sizeof block)) > 0) {
        if (write(1, block, n) != n || write(2, block, n) != n) return 7;
        total += n;
        for (ssize_t i = 0; i < n; ++i) check += block[i];
    }
    return n < 0 || !total || check;
}
"""


def sample(size=4096):
    data = os.urandom(size - 1)
    return data + bytes([-sum(data) % 256])


@unittest.skipUnless(sys.platform == "linux" and shutil.which("cc"),
                     "the native Linux operation fixture requires cc")
class ConsumerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn consumer ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / "project"
        self.folder = self.root / "private"
        self.project.mkdir(mode=0o700)
        self.folder.mkdir(mode=0o700)
        self.file = self.folder / "operation"

    def compile(self, *flags):
        subprocess.run(["cc", "-O2", "-x", "c", *flags, "-", "-o", self.file],
                       input=_HANDLER.encode(), check=True, timeout=20)
        self.file.chmod(0o700)

    def prepare(self):
        return consumer.prepare(self.file, self.project)

    def invoke(self, pin, value, timeout=3):
        return consumer.invoke(self.file, self.project, pin, value, timeout)

    def test_only_anonymous_stdin_is_delivered_and_only_a_boolean_returns(self):
        self.compile()
        pin = self.prepare()
        self.assertEqual(pin, hashlib.sha256(self.file.read_bytes()).hexdigest())
        with patch.dict(os.environ, DJINN_SYNTHETIC_SENTINEL="must not be inherited"):
            self.assertIs(self.invoke(pin, sample(1048576)), True)
            self.assertIs(self.invoke(pin, bytes([0, 10, 246])), True)
            self.assertIs(self.invoke(pin, bytes([1])), False)
        self.assertEqual(list(self.folder.iterdir()), [self.file])
        self.assertFalse(list(self.project.iterdir()))

    def test_replacement_invalidates_approval_before_launch(self):
        self.compile()
        pin = self.prepare()
        self.compile("-DEARLY_EXIT")
        with patch.object(consumer.subprocess, "Popen") as start:
            with self.assertRaises(ValueError) as caught:
                self.invoke(pin, sample())
            self.assertNotIn(str(self.folder), str(caught.exception))
            self.assertNotIn(pin, str(caught.exception))
            start.assert_not_called()

    def test_approved_snapshot_survives_a_late_in_place_change(self):
        self.compile()
        pin = self.prepare()
        start = subprocess.Popen

        def replace(*args, **kwargs):
            self.file.write_bytes(b"changed")
            fd, = kwargs["pass_fds"]
            with self.assertRaises(PermissionError):
                os.pwrite(fd, b"changed", 0)
            return start(*args, **kwargs)

        with patch.object(consumer.subprocess, "Popen", side_effect=replace):
            self.assertIs(self.invoke(pin, sample()), True)
        with self.assertRaises(ValueError):
            self.prepare()

    def test_deadline_covers_a_full_pipe_and_reaps_the_process_group(self):
        self.compile("-DSTALL")
        pin = self.prepare()
        value = sample(1048576)
        with patch.object(consumer.os, "killpg", wraps=os.killpg) as kill:
            began = time.monotonic()
            self.assertIs(self.invoke(pin, value, 0.3), False)
            self.assertLess(time.monotonic() - began, 1.5)
            kill.assert_called_once()
            leader, sig = kill.call_args.args
            self.assertEqual(sig, signal.SIGKILL)
        with self.assertRaises(ChildProcessError):
            os.waitpid(leader, os.WNOHANG)
        with self.assertRaises(ProcessLookupError):
            os.killpg(leader, 0)

    def test_early_success_and_invalid_inputs_are_refused(self):
        self.compile("-DEARLY_EXIT")
        pin = self.prepare()
        self.assertIs(self.invoke(pin, sample(64)), False)
        self.assertIs(self.invoke(pin, sample(1048576)), False)
        with patch.object(consumer.subprocess, "Popen") as start:
            for value in (b"", bytes(1048577), "text"):
                with self.assertRaises(ValueError):
                    self.invoke(pin, value)
            for timeout in (0, -1, 31, True, float("nan"), float("inf")):
                with self.assertRaises(ValueError):
                    self.invoke(pin, sample(), timeout)
            start.assert_not_called()

    def test_non_handlers_links_and_unsafe_permissions_are_refused(self):
        self.compile("-DNO_MARKER")
        with self.assertRaises(ValueError):
            self.prepare()
        with self.file.open("ab") as stream:
            stream.write(b"DJINN_VAULT_CONSUMER_V1\0")
        with self.assertRaises(ValueError):
            self.prepare()
        self.file.write_bytes(b"#!/bin/sh\n# DJINN_VAULT_CONSUMER_V1\0" + bytes(90))
        with self.assertRaises(ValueError):
            self.prepare()
        self.compile()
        for mode in (0o770, 0o707, 0o600, 0o4700, 0o2700):
            self.file.chmod(mode)
            with self.assertRaises(ValueError):
                self.prepare()
        self.file.chmod(0o700)
        self.folder.chmod(0o755)
        with self.assertRaises(ValueError):
            self.prepare()
        self.folder.chmod(0o700)
        link = self.root / "alias"
        link.symlink_to(self.folder)
        for path in (link / self.file.name, Path(self.file.name), self.folder / ".." / "private"
                     / self.file.name):
            with self.assertRaises(ValueError):
                consumer.prepare(path, self.project)
        target = self.folder / "original"
        self.file.rename(target)
        self.file.symlink_to(target)
        with self.assertRaises(ValueError):
            self.prepare()
        self.file.unlink()
        self.file.hardlink_to(target)
        with self.assertRaises(ValueError):
            self.prepare()

    def test_project_git_and_forge_paths_are_refused(self):
        self.compile()
        with self.assertRaises(ValueError):
            consumer.prepare(self.file, self.root)
        (self.root / ".git").mkdir()
        self.prepare()  # Empty discovery boundary, no worktree.
        (self.root / ".git/HEAD").touch()
        with self.assertRaises(ValueError):
            self.prepare()
        (self.root / ".git/HEAD").unlink()
        (self.root / ".exec/refs").mkdir(parents=True)
        with self.assertRaises(ValueError):
            self.prepare()


if __name__ == "__main__":
    unittest.main()
