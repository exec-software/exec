# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
"""Exercise the installed Djinn against an external checkout and a recording Fission."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


DJINN = Path(__file__).resolve().parents[3] / "djinn.an"
DISK = bytes(510) + b"\x55\xaa" + bytes(512)
DIGEST = sha256(DISK).hexdigest()
PROFILE = dict(os="linux", arch="x86_64", image=DIGEST, media="raw", cpus=2, memoryMiB=512,
               accel="tcg", firmware="bios", readyEvent="fixture.saved", timeout=20)
FISSION = r'''#!/usr/bin/env -S python3 -I -B
from hashlib import sha256
import json
from pathlib import Path
import sys

root = Path(__file__).parent
settings = json.loads((root / "reply.json").read_text())
args = sys.argv[1:]
if args[1] == "status":
    print(json.dumps(dict(event="host", qemu=False, native_planner=True)), flush=True)
    sys.exit(1)
mode, image = args[1], Path(args[2])
cwd = Path.cwd()
with (root / "calls.jsonl").open("a") as stream:
    print(json.dumps(dict(argv=args, cwd=str(cwd), cwd_mode=cwd.stat().st_mode & 0o077,
                          digest=sha256(image.read_bytes()).hexdigest(),
                          linked=image.is_symlink())), file=stream)

def emit(event, **values):
    print(json.dumps(dict(event=event, **values)), flush=True)

plan = dict(media="raw", profile="anomalous", bytes=image.stat().st_size, persistent=False,
            cdrom=False, memory_mib=512, cpus=2, accelerator="tcg", firmware="bios",
            boot_modes=["bios", "uefi"], uefi_variables="unused")
plan.update(settings.get("plan", {}))
if "--window" in args:
    plan.update(gpu=False, relative=False, clipboard=settings.get("clipboard", False))
emit("plan", **plan)
if mode == "inspect":
    sys.exit(0)
emit("start", state="running")
if "--expect-event" in args and not settings.get("silent"):
    emit("serial", observed=settings.get("observed", args[args.index("--expect-event") + 1]))
if mode == "verify":
    emit("status", state="running")
    emit("pause", state="paused")
    emit("resume", state="running")
if not settings.get("unfinished"):
    emit("exit" if settings.get("natural") else "shutdown", state="stopped")
sys.exit(settings.get("exit", 0))
'''


@unittest.skipUnless(sys.platform.startswith("linux"), "Fission runs on Linux")
class VmTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="Djinn VM ")
        self.addCleanup(work.cleanup)
        self.base = Path(work.name).resolve()
        self.project = self.base / "external project"
        self.home = self.base / "home"
        self.temp = self.base / "scratch"
        self.data = self.base / "local data"
        for directory in (self.project, self.home, self.temp, self.data):
            directory.mkdir(mode=0o700)
        self.provider = self.base / "fake fission"
        self.provider.write_text(FISSION)
        self.provider.chmod(0o700)
        self.log = self.base / "calls.jsonl"
        self.reply()
        self.env = dict(HOME=str(self.home), PATH=os.defpath, TMPDIR=str(self.temp),
                        XDG_DATA_HOME=str(self.data), DJINN_FISSION=str(self.provider))
        self.image = self.base / "local base.img"
        self.image.write_bytes(DISK)
        self.cached = self.data / "djinn" / "vm" / DIGEST
        self.doc = self.project / "djinn.sample.nildata"
        self.manifest(PROFILE)
        self.marker = "local unselected input"
        (self.project / ".env").write_text(self.marker)

    def reply(self, **settings):
        (self.base / "reply.json").write_text(json.dumps(settings))

    def manifest(self, fields):
        lines = ["nildata 1", "object", '  schema is "djinn.project.v1"', '  name is "sample"',
                 '  version is "v1"', "  build is an object", '    driver is "project"',
                 "  end object", "  vm is an object", "    smoke is an object"]
        lines.extend(f"      {name} is {json.dumps(value)}" for name, value in fields.items())
        lines.extend(["    end object", "  end object", "end object", ""])
        self.doc.write_text("\n".join(lines))

    def invoke(self, *args, fails=False):
        result = subprocess.run([DJINN, "vm", *args], cwd=self.project, env=self.env,
                                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                timeout=15)
        output = result.stdout + result.stderr
        self.assertNotIn("Traceback", output)
        self.assertNotIn(self.marker, output)
        if fails:
            self.assertNotEqual(result.returncode, 0, output)
            return
        self.assertEqual(result.returncode, 0, output)
        return [json.loads(line) for line in result.stdout.splitlines() if line.strip()]

    def profile(self, mode, *args, fails=False):
        return self.invoke(mode, "smoke", "--project", self.project, *args, fails=fails)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def check_cleanup(self):
        self.assertEqual(self.cached.read_bytes(), DISK)
        for call in self.calls():
            path = Path(call["argv"][2])
            self.assertTrue(path.is_absolute())
            self.assertNotIn(path, (self.image, self.cached))
            self.assertEqual(call["digest"], DIGEST)
            self.assertFalse(call["linked"])
            self.assertEqual(call["cwd_mode"], 0)
            self.assertFalse(path.exists())
            self.assertFalse(Path(call["cwd"]).exists())
        self.assertNotIn(str(self.project), self.log.read_text())
        self.assertNotIn(self.marker, self.log.read_text())

    def test_import_copies_into_private_store(self):
        reply, = self.invoke("import", self.image)
        self.assertEqual(reply["sha256"], DIGEST)
        self.assertFalse(self.cached.is_symlink())
        for path in (self.cached, self.cached.parent):
            self.assertEqual(path.stat().st_mode & 0o077, 0)
        self.image.write_bytes(b"new unrelated content")
        self.assertEqual(self.cached.read_bytes(), DISK)
        self.assertFalse(self.log.exists())

    def test_window_exit_and_disabled_clipboard(self):
        self.invoke("import", "../local base.img")
        self.reply(natural=True)
        events = self.profile("run", "--window")
        self.assertEqual(events[-1], dict(event="exit", state="stopped"))
        self.reply(clipboard=True)
        self.profile("run", "--window", fails=True)
        self.check_cleanup()

    def test_missing_host_prerequisites_still_reported(self):
        result = subprocess.run([DJINN, "vm", "status"], cwd=self.project, env=self.env,
                                capture_output=True, text=True, timeout=15)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(json.loads(result.stdout)["qemu"])

    def test_list_needs_neither_import_nor_provider(self):
        self.provider.unlink()
        self.manifest(dict(os="linux", arch="x86_64", image=DIGEST))
        reply, = self.invoke("list", "--project", self.project)
        self.assertEqual(set(reply["profiles"]), {"smoke"})
        self.assertFalse(self.cached.exists())

    def test_inspect_verify_and_interactive_run_use_private_fresh_copies(self):
        before = self.doc.read_bytes()
        self.invoke("import", self.image)
        self.image.unlink()
        for mode in ("inspect", "verify", "run"):
            with self.subTest(mode=mode):
                options = ["--window"] if mode == "run" else []
                events = self.profile(mode, *options)
                self.assertTrue(any(row.get("event") == "plan" for row in events))
                args = self.calls()[-1]["argv"]
                self.assertEqual(args[:2], ["--json", mode])
                self.assertEqual("--window" in args, mode == "run")
                expected = {"--memory": "512", "--cpus": "2", "--accel": "tcg",
                            "--firmware": "bios"}
                if mode != "inspect":
                    expected.update({"--expect-event": "fixture.saved", "--timeout": "20"})
                    self.assertIn(dict(event="serial", observed="fixture.saved"), events)
                    self.assertIn(dict(event="shutdown", state="stopped"), events)
                for key, value in expected.items():
                    self.assertEqual(args[args.index(key) + 1], value)
                self.check_cleanup()
        self.assertEqual(self.doc.read_bytes(), before)
        self.assertEqual(set(self.project.iterdir()), {self.doc, self.project / ".env"})

    def test_invalid_profile_never_starts_provider(self):
        self.invoke("import", self.image)
        for field, value in (("network", True), ("command", "echo"), ("image", "../base.img"),
                             ("image", DIGEST.upper()), ("cpus", True), ("cpus", 9),
                             ("memoryMiB", 63), ("arch", "unknown"), ("accel", "unknown"),
                             ("firmware", "unknown"), ("timeout", 301), ("readyEvent", "a b")):
            with self.subTest(field=field, value=value):
                self.manifest(dict(PROFILE, **{field: value}))
                self.profile("verify", fails=True)
        self.manifest({k: v for k, v in PROFILE.items() if k != "image"})
        self.profile("verify", fails=True)
        self.assertFalse(self.log.exists())

    def test_refuse_unselected_modes_and_unknown_guests(self):
        self.invoke("import", self.image)
        self.invoke("delete", "smoke", "--project", self.project, fails=True)
        self.invoke("run", "other", "--project", self.project, fails=True)
        self.profile("verify", "--window", fails=True)
        self.profile("run", "--network", fails=True)
        self.assertFalse(self.log.exists())

    def test_missing_changed_and_linked_images_never_reach_provider(self):
        self.profile("verify", fails=True)
        self.invoke("import", self.image)
        self.cached.chmod(0o600)
        self.cached.write_bytes(b"x" + DISK[1:])
        self.profile("verify", fails=True)
        self.cached.unlink()
        self.cached.symlink_to(self.image)
        self.profile("verify", fails=True)
        self.assertEqual(self.image.read_bytes(), DISK)
        self.assertFalse(self.log.exists())

    def test_mismatched_plan_rejects_boot_and_cleans_up(self):
        self.invoke("import", self.image)
        for field, value in (("persistent", True), ("cdrom", True), ("cpus", 1),
                             ("memory_mib", 1024), ("accelerator", "kvm"), ("firmware", "uefi"),
                             ("bytes", len(DISK) + 1), ("media", "iso")):
            with self.subTest(field=field):
                self.reply(plan={field: value})
                self.profile("verify", fails=True)
                self.check_cleanup()
                self.assertTrue(all(c["argv"][1] == "inspect" for c in self.calls()))

    def test_unconfirmed_boot_or_provider_failure_cleans_up(self):
        self.invoke("import", self.image)
        for settings in ({"silent": True}, {"observed": "other.ready"},
                         {"unfinished": True}, {"exit": 23}):
            with self.subTest(settings=settings):
                self.reply(**settings)
                self.profile("verify", fails=True)
                self.assertEqual(self.calls()[-1]["argv"][1], "verify")
                self.check_cleanup()


if __name__ == "__main__":
    unittest.main()
