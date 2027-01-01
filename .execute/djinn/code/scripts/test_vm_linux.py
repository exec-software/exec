# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
"""Guest input selection, newc contents and optional end-to-end checks with a real Fission."""

import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE))
import vm_inputs
import vm_linux


def members(archive):
    result = {}
    pos = 0
    while pos < len(archive):
        if archive[pos:pos + 6] != b"070701":
            raise ValueError("expected newc header")
        fields = [int(archive[i:i + 8], 16) for i in range(pos + 6, pos + 110, 8)]
        pos += 110
        name = archive[pos:pos + fields[11] - 1].decode()
        pos = (pos + fields[11] + 3) & ~3
        result[name] = (fields[1], fields[2], archive[pos:pos + fields[6]])
        pos = (pos + fields[6] + 3) & ~3
    return result


@unittest.skipUnless(sys.platform == "linux", "Linux media preparation")
class GuestTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="Djinn guest ")
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.root = self.base / "project"
        self.root.mkdir()
        self.work = self.base / "job"
        self.work.mkdir(mode=0o700)
        self.doc = self.root / "djinn.sample.nildata"
        self.doc.write_text("project\n")
        self.bin = self.base / "local file"
        self.bin.write_bytes(b"offline tool")
        env = patch.dict(os.environ, XDG_DATA_HOME=str(self.base / "data"))
        env.start()
        self.addCleanup(env.stop)
        pin = vm_inputs.import_file(self.bin)["sha256"]
        self.recipe = dict(os="linux", arch="x86_64", kernel=pin, busybox=pin,
                           tools={"probe": pin}, sources=["src"], libraries={"probe.so.1": pin},
                           check=["/opt/bin/probe", "two words", "", "$(false)"])
        (self.root / "src").mkdir()
        self.selected = self.root / "src/check.sh"
        self.selected.write_text("exit 0\n")
        self.selected.chmod(0o755)
        (self.root / "elsewhere").write_text("unused")
        self.git("init", "--template=", "-q")
        self.git("add", "--", ".")

    def git(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        subprocess.run(["git", *args], cwd=self.root, env=env, check=True)

    def prepare(self):
        return vm_inputs.prepare(vm_inputs.validate(self.recipe), self.doc, self.work)

    def test_unpack_only_pinned_tools_and_audited_selection_as_non_root(self):
        (self.root / "src/untracked").write_text("leave on host")
        with patch.object(vm_linux, "build_iso") as build:
            self.prepare()
        _, _, box, tools, sources, check, libs = build.call_args.args
        buffer = io.BytesIO()
        vm_linux._initramfs(buffer, box, tools, sources, check, libs)
        tree = members(buffer.getvalue())
        contents = {k for k in tree if k.startswith("work/")}
        self.assertEqual(contents, {"work/src", "work/src/check.sh"})
        self.assertEqual(tree["work/src/check.sh"], (stat.S_IFREG | 0o755, 1000, b"exit 0\n"))
        self.assertEqual(tree["opt/bin/probe"][1:], (0, self.bin.read_bytes()))
        self.assertEqual(tree["lib64/probe.so.1"][1:], (0, self.bin.read_bytes()))
        self.assertEqual(tree["check.argv"][2].split(b"\0")[:-1], [x.encode() for x in check])
        self.assertNotIn(b"$(false)", tree["init"][2] + tree["check"][2])
        accounts = tree["etc/shadow"][2].splitlines()
        self.assertTrue(all(row.split(b":")[1] == b"!" for row in accounts))
        self.assertNotIn(b"djinn.ready", tree["check"][2])

    def test_distinguish_home_directory_from_worktrees_and_bare_git_storage(self):
        marker = self.base / ".git"
        marker.mkdir()
        self.assertTrue(vm_inputs.outside_checkout(self.work))
        self.assertFalse(vm_inputs.outside_checkout(self.root / "data"))
        self.assertFalse(vm_inputs.outside_checkout(self.root / ".git" / "data"))
        (marker / "HEAD").touch()
        self.assertFalse(vm_inputs.outside_checkout(self.work))
        (marker / "HEAD").unlink()
        marker.rmdir()
        marker.write_text("gitdir: /external/path")
        self.assertFalse(vm_inputs.outside_checkout(self.work))

    def test_renamed_vault_input_cannot_enter_the_cache(self):
        existing = set(vm_inputs.store().iterdir())
        for magic in (b"DJINNBK1", b"DJINNBR1"):
            self.bin.write_bytes(magic + bytes(40))
            with self.assertRaisesRegex(ValueError, "vault"):
                vm_inputs.import_file(self.bin)
            self.assertEqual(set(vm_inputs.store().iterdir()), existing)

    def test_invalid_guest_fields_fail_before_assembly(self):
        for change in (dict(image=self.recipe["kernel"]), dict(os="other"), dict(firmware="uefi"),
                       dict(tools={"../outside": self.recipe["kernel"]}), dict(libraries={"x": ""}),
                       dict(check="run"), dict(check=[]), dict(check=["run", "bad\narg"]),
                       dict(sources=[".execute"]), dict(sources=["../out"]), dict(memoryMiB=256)):
            with self.subTest(fields=list(change)), self.assertRaises(ValueError):
                vm_inputs.validate({**self.recipe, **change})

    def test_refuse_unstaged_input_and_tracked_links(self):
        self.selected.write_text("updated\n")
        with self.assertRaisesRegex(ValueError, "Git index"):
            self.prepare()
        self.selected.unlink()
        self.selected.symlink_to("../elsewhere")
        self.git("add", "--", "src")
        with tempfile.TemporaryDirectory(dir=self.base) as tmp:
            self.work = Path(tmp)
            with self.assertRaisesRegex(ValueError, "links"):
                self.prepare()

    def test_scans_snapshot_before_media_builder(self):
        with patch.object(vm_inputs, "audit_file", side_effect=ValueError("blocked")) as scan, \
                patch.object(vm_linux, "build_iso") as build:
            with self.assertRaisesRegex(ValueError, "blocked"):
                self.prepare()
            self.assertEqual(scan.call_args.args, (self.work / "sources/src/check.sh",))
            build.assert_not_called()

    @unittest.skipUnless(os.getenv("DJINN_TEST_VM_KERNEL") and os.getenv("DJINN_TEST_VM_BUSYBOX"),
                         "choose trusted local Linux inputs to boot a real guest")
    def test_real_linux_readiness_and_failed_check(self):
        cli = HERE.parents[2] / "djinn.an"
        scratch = self.base / "scratch"
        scratch.mkdir(mode=0o700)
        env = dict(os.environ, TMPDIR=str(scratch))
        def invoke(*args):
            return subprocess.run([cli, "vm", *args], env=env, cwd=self.root, text=True,
                                  capture_output=True, stdin=subprocess.DEVNULL, timeout=120)
        def add(variable):
            result = invoke("import", os.environ[variable])
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)["sha256"]

        kernel = add("DJINN_TEST_VM_KERNEL")
        box = add("DJINN_TEST_VM_BUSYBOX")
        self.doc.write_text(f'''nildata 1
object
  schema is "djinn.project.v1"
  name is "sample"
  version is "v1"
  vm is an object
    linux is an object
      os is "linux"
      arch is "x86_64"
      kernel is "{kernel}"
      busybox is "{box}"
      tools is an object
        uname is "{box}"
      end object
      sources is an array
        item is "src"
      end array
      check is an array
        item is "/bin/sh"
        item is "src/check.sh"
        item is "two words"
      end array
    end object
  end object
end object
''')
        self.selected.write_text('''set -eu
test "$(id -u)" = 1000
test "$(/opt/bin/uname -m)" = x86_64
test "$1" = "two words"
test ! -e /work/elsewhere
''')
        self.git("add", "--", ".")
        for success in (True, False):
            if not success:
                self.selected.write_text("exit 17\n")
                self.git("add", "--", "src")
            result = invoke("verify", "linux")
            self.assertEqual(result.returncode == 0, success, result.stderr)
            records = [json.loads(line) for line in result.stdout.splitlines() if line]
            self.assertTrue(any(row.get("event") == "start" for row in records))
            self.assertEqual(any(row.get("observed") == "djinn.ready" for row in records), success)
            self.assertEqual(list(scratch.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
