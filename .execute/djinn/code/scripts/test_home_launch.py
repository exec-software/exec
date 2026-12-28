# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Black-box launcher checks with private worktrees and a stand-in Djinn command."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time
import unittest


SCRIPTS = Path(__file__).resolve().parent
LAUNCHER = SCRIPTS.parents[3] / "djinn"
PROVIDERS = ("home_launch.py", "home_runs.py", "home_history.py", "vcs_git.py", "vcs-git.sh")


class HomeLaunchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="djinn home launcher ")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.kit = self.folder / "starter"
        self.scripts = self.kit / ".execute/djinn/code/scripts"
        self.scripts.mkdir(parents=True)
        for name in PROVIDERS:
            shutil.copy(SCRIPTS / name, self.scripts / name)
        self.launcher = self.kit / "djinn"
        shutil.copy(LAUNCHER, self.launcher)
        tool = self.kit / ".execute/djinn.an"
        tool.write_text(r"""#!/bin/sh
set -eu
printf 'once\n' >> "$TRACE"
IFS= read -r line
printf '%s\n' "$PWD" "$line" "$@" "$PYTHONPATH"
printf 'diagnostic\n' >&2
exit "$STATUS"
""")
        tool.chmod(0o700)
        self.repo = self.folder / "app [one]"
        self.state = self.folder / "state"
        self.trace = self.folder / "calls"
        self.env = dict(HOME=str(self.folder), PATH=os.defpath, GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_CONFIG_NOSYSTEM="1", XDG_STATE_HOME=str(self.state),
                        TRACE=str(self.trace), PYTHONPATH=str(self.repo))
        subprocess.run(["git", "init", "--quiet", "--template=", self.repo],
                       env=self.env, check=True)
        (self.repo / ".execute").mkdir()
        # The selected checkout must never supply the launcher's providers.
        (self.repo / "home_runs.py").write_text("raise SystemExit(91)\n")

    def command(self, *args, cwd=None, status=0):
        cwd = cwd or self.repo
        self.trace.unlink(missing_ok=True)
        result = subprocess.run(
            [self.launcher, *args], cwd=cwd, env=dict(self.env, STATUS=str(status)),
            input="from caller\n", capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertEqual(self.trace.read_text(), "once\n")
        self.assertEqual(result.stdout.splitlines(),
                         [str(cwd), "from caller", *args, str(self.repo)])
        self.assertEqual(result.stderr, "diagnostic\n")

    def events(self):
        name = hashlib.sha256(os.fsencode(self.repo)).hexdigest() + ".json"
        return json.loads((self.state / "djinn/home" / name).read_bytes())

    def test_plain_commands_keep_working_directory_and_exit_status(self):
        subdir = self.repo / "source"
        subdir.mkdir()
        self.command("check")
        self.command("ci", cwd=subdir, status=23)
        self.command("build", cwd=subdir)
        self.assertCountEqual([(item["action"], item["code"]) for item in self.events()],
                              [("check", 0), ("ci", 23), ("build", 0)])

    def test_explicit_project_uses_original_relative_argument(self):
        self.command("ci", "--project", "../app [one]", cwd=self.kit)
        event, = self.events()
        self.assertEqual((event["action"], event["result"]), ("ci", "passed"))

    def test_implicit_build_never_credits_unmanaged_nested_repository(self):
        nested = self.repo / "vendor"
        subprocess.run(["git", "init", "--quiet", "--template=", nested],
                       env=self.env, check=True)
        subdir = nested / "src"
        subdir.mkdir()
        self.command("check", cwd=subdir)
        (self.repo / ".execute").rmdir()
        (self.repo / "djinn.app.nildata").touch()
        self.command("build", cwd=nested, status=19)
        self.assertFalse(self.state.exists())
        self.command("check", cwd=self.repo)
        self.assertEqual(len(self.events()), 1)

    def test_foreground_cancellation_reaps_the_only_child(self):
        tool = self.kit / ".execute/djinn.an"
        tool.write_text('#!/bin/sh\necho "$$" >> "$TRACE"\nexec sleep 30\n')
        for sig in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(sig=sig):
                self.trace.unlink(missing_ok=True)
                with subprocess.Popen([self.launcher, "build"], cwd=self.repo, env=self.env,
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.PIPE) as process:
                    child = None
                    try:
                        deadline = time.monotonic() + 5
                        while time.monotonic() < deadline and process.poll() is None:
                            if self.trace.exists() and self.trace.stat().st_size:
                                child = int(self.trace.read_text())
                                break
                            time.sleep(.01)
                        self.assertIsNotNone(child, "sleeper did not start")
                        process.send_signal(sig)
                        _, errors = process.communicate(timeout=5)
                        self.assertEqual(process.returncode, 128 + sig, errors)
                        self.assertEqual(errors, b"")
                        self.assertEqual(self.trace.read_text().splitlines(), [str(child)])
                        with self.assertRaises(ProcessLookupError):
                            os.kill(child, 0)
                        child = None
                    finally:
                        if child is not None:
                            try:
                                os.kill(child, signal.SIGKILL)
                            except ProcessLookupError:
                                pass
                        if process.poll() is None:
                            process.kill()
        self.assertCountEqual([row["code"] for row in self.events()], [130, 143])

    def test_git_file_marker_and_linked_project(self):
        metadata = (self.repo / ".git").rename(self.folder / "metadata")
        (self.repo / ".git").write_text(f"gitdir: {metadata}\n")
        (self.kit / "alias").symlink_to(self.repo)
        self.command("build", "--project", "alias", cwd=self.kit)
        self.assertFalse(self.state.exists())
        self.command("check", "--project", str(self.repo), cwd=self.kit)
        event, = self.events()
        self.assertEqual(event["action"], "check")

    def test_other_forms_and_unknown_projects_pass_through(self):
        nested = self.repo / "nested"
        nested.mkdir()
        (nested / "djinn.child.nildata").touch()
        for args in (("build", "--home"), ("build", "--dashboard"), ("build", "check"),
                     ("build", "--project", ".", "--home"), ("check", "--project", ""),
                     ("check", "--project", "absent"), ("ci", "--project", "nested"),
                     ("ci", "--project"), ("audit", "--staged"), ("run", "--", "two words")):
            self.command(*args, status=17)
        self.command("check", cwd=nested)
        self.command("ci", cwd=self.folder)
        self.assertFalse(self.state.exists())

    def test_incomplete_installation_and_linked_providers_pass_through(self):
        for name in PROVIDERS:
            source = self.scripts / name
            moved = source.rename(self.folder / name)
            self.command("build")
            source.symlink_to(moved)
            self.command("check", status=3)
            source.unlink()
            moved.rename(source)
        (self.scripts / "home_history.py").write_text("from missing_provider import record\n")
        self.command("ci")
        self.assertFalse(self.state.exists())

    def test_original_command_runs_without_python(self):
        tools = self.folder / "minimal"
        tools.mkdir()
        (tools / "dirname").symlink_to(shutil.which("dirname"))
        self.env["PATH"] = str(tools)
        self.command("build", status=8)
        self.assertFalse(self.state.exists())

    def test_unavailable_history_cannot_repeat_or_override_command(self):
        self.env["XDG_STATE_HOME"] = str(self.repo / "inside")
        self.command("ci", status=13)
        self.command("check")
        self.assertFalse((self.repo / "inside").exists())


if __name__ == "__main__":
    unittest.main()
