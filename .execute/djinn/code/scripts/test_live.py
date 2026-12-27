# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Exercise the bundled Djinn with disposable managed projects and SDK layouts."""

import json
import os
from pathlib import Path
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from zipfile import ZipFile


KIT = Path(__file__).resolve().parents[4]
DJINN = KIT / ".execute/djinn.an"
DEFAULT_SDK = KIT.parent / "exec-nil-framework"
SDK = Path(os.environ.get("NIL_SDK") or DEFAULT_SDK).resolve()
BIN = SDK / "build/bin" if (SDK / "build/bin").is_dir() else SDK
STD = SDK / "nilstd/src" if (SDK / "nilstd/src").is_dir() else SDK / "nilstd"


class LiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn live ")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.root = self.folder / "selected project"
        (self.root / ".execute/djinn-runtime").mkdir(parents=True)
        self.entry = self.root / "src/main.hvb"
        self.entry.parent.mkdir()
        self.deps = self.root / "another include"
        self.deps.mkdir()
        self.manifest = self.root / "nil.project.nildata"
        self.manifest.write_text('''nildata 1
object
  schema is "nil.project.v1"
  name is "live_sample"
  entry is "src/main.hvb"
  includePaths is an array
    item is "another include"
  end array
  outputDirectory is ".execute/build"
end object
''')
        self.env = dict(os.environ, NIL_SDK=str(SDK))

    def command(self, action, *args, code=0):
        done = subprocess.run([DJINN, action, "--project", self.root, *args],
                              capture_output=True, text=True, timeout=60,
                              cwd=self.folder, env=self.env)
        output = done.stdout + done.stderr
        self.assertEqual(done.returncode, code, output[:1500])
        return output

    def watch_changes(self, matrix, expected, *, signal_group):
        # Wait for each actual checkpoint, never sleep in hopes of a reload.
        event_file = self.root / ("graph.jsonl" if signal_group else "line.jsonl")
        target = (["--live-probe", "main", "1"] if signal_group else
                  ["--live-source", "another include/scale.matrix", "--live-line", "3"])
        cmd = [DJINN, "live", *target, "--live-events", event_file.name, "--", "--live"]
        with subprocess.Popen(cmd, cwd=self.root, env=self.env,
                              start_new_session=True, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            events, pending = [], b""

            def wait_at(generation):
                nonlocal pending
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    if not select.select([child.stderr], [], [], 0.25)[0]:
                        continue
                    chunk = os.read(child.stderr.fileno(), 8192)
                    if not chunk:
                        self.fail(f"app exited before checkpoint {generation}: {events}")
                    pending += chunk
                    lines = pending.split(b"\n")
                    pending = lines.pop()
                    for line in lines:
                        event = json.loads(line)
                        events.append(event)
                        if event["event"] == "waiting" and event["generation"] == generation:
                            return event["pid"]
                self.fail(f"missing checkpoint {generation}: {events}")

            try:
                pid = wait_at(1)
                matrix.write_text(matrix.read_text().replace("times 2", "times 3"))
                self.assertEqual(wait_at(2), pid)
                if signal_group:
                    os.killpg(child.pid, signal.SIGINT)
                else:
                    child.terminate()
                output, err = child.communicate(timeout=10)
            finally:
                if child.poll() is None:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.communicate()
            self.assertEqual([line for line in output.splitlines() if line.isdigit()], expected)
            events.extend(json.loads(line) for line in (pending + err).splitlines())
            self.assertEqual(events[-1]["event"], "stopped", events)
            self.assertEqual(events[-1]["status"], 0, events)
            self.assertEqual(events, [json.loads(line) for line in event_file.read_text().splitlines()])
            self.assertEqual(event_file.stat().st_mode & 0o077, 0)
            probes = [event for event in events if event["event"] == "probe"]
            self.assertEqual([event["generation"] for event in probes], [1, 2], events)
            if signal_group:
                self.assertEqual(probes[0]["root"], 1)
            else:
                self.assertEqual(probes[0]["line"], 3)
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    def install_probe(self, source):
        sdk = self.folder / "installed tools"
        sdk.mkdir()
        for name in ("nilbuild", "nilcompiler"):
            (sdk / name).symlink_to(BIN / name)
        (sdk / "nilstd").symlink_to(STD)
        self.entry.write_bytes(b"")
        with ZipFile(sdk / "hive.zip", "w") as archive:
            archive.writestr("hive/__init__.py", "")
            archive.writestr("hive/live.py", source)
        self.env.update(NIL_SDK=str(sdk), PYTHONPATH=str(self.root))
        return sdk

    @unittest.skipUnless((BIN / "nilbuild").is_file(), "set NIL_SDK to a built SDK")
    def test_private_event_socket_and_startup_retry(self):
        self.install_probe(r'''
import json, socket, sys
fd = int(sys.argv[sys.argv.index("--events-fd") + 1])
with socket.socket(fileno=fd) as channel:
    channel.settimeout(5)
    with channel.makefile("rb") as reader:
        packet = reader.readline(64).decode().strip()
    channel.sendall(json.dumps([packet, sys.argv[1:]]).encode() + b"\n")
''')
        client, endpoint = socket.socketpair()
        with client, endpoint:
            client.settimeout(5)
            client.sendall(b"probe packet\n")
            fd = endpoint.fileno()
            args = ["--live-wait-for-fix", "--live-events-fd", "application value"]
            cmd = [DJINN, "live", "--project", self.root, "--live-wait-for-fix",
                   "--live-events-fd", str(fd), "--live-args", "--", *args]
            done = subprocess.run(cmd, cwd=self.folder, env=self.env, pass_fds=(fd,),
                                  capture_output=True, text=True, timeout=30)
            endpoint.close()
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            with client.makefile("rb") as stream:
                self.assertEqual(json.loads(stream.readline()), ["probe packet", [
                    str(self.entry), "-I", str(self.root), "-I", str(self.deps),
                    "--wait-for-fix", "--events-fd", str(fd), "--", *args,
                ]])
                self.assertEqual(stream.read(1), b"")
        self.assertIn("--live-events-fd FD", self.command("live", "--live-events-fd", code=1))

    @unittest.skipUnless((BIN / "nilbuild").is_file(), "set NIL_SDK to a built SDK")
    def test_foreground_and_installed_sdk(self):
        # Use the actual project driver and the SDK archive layout. The probe
        # waits on stdin so buffered-until-exit output cannot pass the test.
        sdk = self.install_probe('''
import json, os, sys
print("ready", file=sys.stderr, flush=True)
print(json.dumps([os.getcwd(), os.environ["NIL_SDK"], sys.argv[1:], input()]))
raise SystemExit(23)
''')
        # Neither cwd nor PYTHONPATH should override the selected provider.
        for directory in (self.root, self.folder):
            (directory / "hive.py").write_text("raise SystemExit(88)")
        args = ["--live-probe", "--project", "keep these spaces", "", "x'&$();", "--"]
        cmd = [DJINN, "live", "--project", self.manifest, "--live-args", "--", *args]
        with subprocess.Popen(cmd, cwd=self.folder, env=self.env, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as child:
            try:
                self.assertTrue(select.select([child.stderr], [], [], 15)[0], "delayed stderr")
                self.assertEqual(child.stderr.readline(), "ready\n")
                output, err = child.communicate("interactive input\n", timeout=15)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.communicate()
        self.assertEqual(child.returncode, 23, output + err)
        meta = next(line for line in output.splitlines() if line.startswith("["))
        self.assertEqual(json.loads(meta), [
            str(self.root), str(sdk),
            [str(self.entry), "-I", str(self.root), "-I", str(self.deps), "--", *args],
            "interactive input",
        ])
        self.assertIn("expected --live-probe", self.command("live", "--live-probe", "main", code=1))
        (sdk / "hive.zip").unlink()
        self.assertIn("missing hive.live", self.command("live", code=1))
        self.env["PATH"] = str(self.folder)
        self.assertIn("cannot start 'python3'", self.command("live", code=1))

    @unittest.skipUnless((BIN / "niltest").is_file() and
                         ((SDK / "hive.zip").is_file() or (SDK / "hive").is_dir()),
                         "set NIL_SDK to a mixed-source SDK with niltest")
    def test_mixed_project(self):
        sys.path.insert(0, str(SDK if (SDK / "hive").is_dir() else SDK / "hive.zip"))
        self.addCleanup(sys.path.pop, 0)
        import hive

        @hive.fn
        def main():
            hive.show(hive.call("bridge::answer"))
            return 0

        @hive.test("Hivemind calls Ny and Matrix")
        def mixed():
            hive.check(hive.call("bridge::answer") == 42)

        self.entry.write_bytes(hive.unit(hive.link("bridge"), main, mixed))
        (self.deps / "bridge.ny").write_text("""module bridge
import scale
pub fn answer() -> i64
    return scale::twice(21)
end fn
""")
        matrix = self.deps / "scale.matrix"
        matrix.write_text("""book scale
public twice receives raw as number returns number begin paragraph
    give raw times 2
end paragraph
""")
        # Run the same mixed-language program through the managed CI entry
        # point. Neither the tool version nor the SDK version is the app's.
        (self.root / ".execute/djinn-hoard").mkdir()
        (self.root / ".execute/djinn-runtime/warehouse").mkdir()
        (self.root / "license").write_text("Execute Software\n")
        (self.root / "version").write_text("v3-rc.2\n")
        (self.root / "djinn.mixed.nildata").write_text("""nildata 1
object
  schema is "djinn.project.v1"
  name is "mixed"
  version is "v3-rc.2"
  tags is an array
    item is "hivemind"
    item is "ny"
    item is "matrix"
  end array
end object
""")
        result = self.command("ci")
        self.assertIn("mixed v3-rc.2", result)
        self.assertIn("1 passed", result)
        self.assertIn("djinn ci: nil build", result)
        self.assertIn("42", self.command("run").splitlines())
        # A normal return keeps the VM open to rerun main on the next edit.
        self.watch_changes(matrix, [b"42", b"63"], signal_group=True)
        self.assertIn("63", self.command("run").splitlines())
        self.assertIn("1 failed", self.command("test", code=1))
        matrix.write_text(matrix.read_text().replace("times 3", "times 2"))

        @hive.fn(name="main")
        def interactive():
            count = hive.cell(0)

            def tick():
                hive.break_if(hive.reload_point() == 0)
                count.v = count.v + 1
                hive.show(hive.call("bridge::answer") + count.v.cast("i64"))

            hive.loop(tick)
            return 0

        self.entry.write_bytes(hive.unit(hive.link("bridge"), interactive))
        # A cooperative loop preserves its counter over the same dependency edit.
        self.watch_changes(matrix, [b"43", b"65"], signal_group=False)


if __name__ == "__main__":
    unittest.main()
