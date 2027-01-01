# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
"""Run the actual launcher against disposable projects on either development host."""

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE))
from test_projects import manifest
import windows


class WindowsBuildTests(unittest.TestCase):
    def test_reject_foreign_or_truncated_interpreter_before_invoking_sdk(self):
        with tempfile.TemporaryDirectory() as tmp:
            invalid = Path(tmp).resolve() / "vm.exe"
            with patch("windows.sdk_path", return_value=invalid.parent), patch("windows.subprocess.run") as run:
                for data in (b"MZ", b"\x7fELF" + bytes(200), b"MZ" + bytes(300)):
                    invalid.write_bytes(data)
                    with self.assertRaisesRegex(ValueError, "x64 Windows"):
                        windows.build(["--interpreter", str(invalid)])
                run.assert_not_called()

    def test_compiler_failure_preserves_host_and_prior_windows_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            output = root / "void" / "windows" / "djinn.exe"
            output.parent.mkdir(parents=True)
            output.write_bytes(b"previous")
            vm = root / "interpreter.exe"
            vm.write_bytes(b"MZ" + bytes(58) + (64).to_bytes(4, "little") +
                           b"PE\0\0\x64\x86" + bytes(18) + b"\x0b\x02")

            def fail(argv, **options):
                if "build" in argv:
                    self.assertNotEqual(options["cwd"], HERE.parent)
                    self.assertIn("--locked", argv)
                    self.assertEqual(argv[-1], vm)
                    raise subprocess.CalledProcessError(23, argv)

            with patch("windows.sdk_path", return_value=root), patch("windows.OUTPUT", output), \
                    patch("windows.subprocess.run", side_effect=fail):
                with self.assertRaises(subprocess.CalledProcessError):
                    windows.build(["--interpreter", str(vm)])
            self.assertEqual(output.read_bytes(), b"previous")
            self.assertEqual(list(output.parent.iterdir()), [output])

    def test_direct_executables_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for program in ("compile.bat", "compile.cmd", "compile.ps1"):
                (root / program).touch()
                with self.assertRaises(ValueError):
                    windows.executable("./" + program, root)
            with patch.dict(os.environ, PATH="."):
                (root / "compile.exe").touch()
                with self.assertRaises(ValueError):
                    windows.executable("compile", root)


class LauncherTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="Djinn host ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "project Ω"
        self.root.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0", HOME=temp.name,
                        XDG_STATE_HOME=str(self.root.parent / "state"))
        kit = HERE.parents[3]
        if os.name == "nt":
            from vcs_git import windows_git
            self.git = windows_git()
            self.cli = [shutil.which("pwsh.exe"), "-NoProfile", "-NonInteractive", "-File", kit / "djinn.ps1"]
        else:
            self.git = shutil.which("git")
            self.cli = [kit / "djinn"]

    def commit(self, root=None):
        for args in (["init", "--template=", "-q", "--initial-branch=main"],
                     ["add", "--", "."], ["commit", "-qm", "Fixture"]):
            subprocess.run([self.git, "-c", "user.name=Local", "-c", "user.email=fixture@example.invalid",
                            "-c", "core.autocrlf=false", *args], check=True, cwd=root or self.root, env=self.env)

    def invoke(self, *args, code=0):
        r = subprocess.run([*self.cli, *args], cwd=self.root.parent, env=self.env, timeout=120,
                           stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace")
        self.assertEqual(r.returncode, code, (r.stdout + r.stderr)[-1200:])
        return r.stdout

    def test_vm_list_reads_profiles_without_a_host_provider(self):
        (self.root / "djinn.demo.nildata").write_text(f"""nildata 1
object
  schema is "djinn.project.v1"
  name is "demo"
  version is "v1"
  vm is an object
    desktop is an object
      os is "windows"
      arch is "x86_64"
      image is "{'a' * 64}"
    end object
  end object
end object
""")
        self.env["DJINN_FISSION"] = str(self.root / "missing")
        result = json.loads(self.invoke("vm", "list", "--project", self.root))
        self.assertEqual(result["profiles"]["desktop"]["os"], "windows")
        if os.name == "nt":
            self.invoke("vm", "verify", "desktop", "--project", self.root, code=1)

    def test_home_checks_read_multiple_release_versions(self):
        second = self.root.parent / "second project"
        second.mkdir()
        manifest(self.root)
        manifest(second, name="other-app", version="v2-rc.3")
        self.commit()
        self.commit(second)
        report = json.loads(self.invoke("home", "--workspace", self.root.parent, "--checks", "--json"))
        self.assertEqual(report["summary"]["checks"]["total"], 2)
        versions = {Path(row["root"]): row["checks"]["release"]["version"] for row in report["projects"]}
        self.assertEqual(versions, {self.root: "v1-rc.1", second: "v2-rc.3"})

    def test_native_reports_recipes_and_reproducible_source_package(self):
        (self.root / "src").mkdir()
        (self.root / ".gitignore").write_bytes(b"/.execute/djinn-void/\n")
        script = self.root / "src" / "build task.py"
        script.write_bytes(b'import sys\nassert sys.argv[2:] == ["a & b", ""]\nsys.exit(int(sys.argv[1]))\n')
        def recipe(exit_code):
            return ["python3", "src/build task.py", str(exit_code), "a & b", ""]
        manifest(self.root, packageFiles=["src"], command=recipe(0), test=recipe(23))
        self.commit()
        project = ("--project", self.root)
        self.assertEqual(json.loads(self.invoke("vcs", "status", *project))["changes"], [])
        self.assertEqual(json.loads(self.invoke("vcs", "conflicts", self.root))["state"], "clear")
        for verb in ("inspect", "check", "build"):
            self.invoke(verb, *project)
        self.invoke("test", *project, code=23)
        self.assertFalse((self.root / ".execute").exists())
        for mode in ((), ("--checks",), ("--packages",)):
            row = json.loads(self.invoke("home", *project, *mode, "--json"))["projects"][0]
            self.assertEqual(row["state"], "clean")
        self.assertEqual(row["package"]["state"], "missing")
        self.invoke("home", *project, "--run", "package")
        package = json.loads(self.invoke("home", *project, "--packages", "--json"))["projects"][0]["package"]
        self.assertEqual(package["state"], "present")
        archive = self.root / package["archive"]
        before = sha256(archive.read_bytes()).digest()
        with tarfile.open(archive) as files:
            member = "sample-app-v1-rc.1/src/build task.py"
            self.assertEqual(files.extractfile(member).read(), script.read_bytes())
        self.invoke("package", *project)
        self.assertEqual(before, sha256(archive.read_bytes()).digest())
        self.assertEqual(json.loads(self.invoke("vcs", "status", *project))["changes"], [])

    def test_native_cmake_check_test_and_install(self):
        manifest(self.root, driver="cmake", version="v1.0.0")
        (self.root / "VERSION").write_bytes(b"1.0.0\n")
        (self.root / "LICENSE").write_bytes(b"Execute Software\n")
        (self.root / "CMakeLists.txt").write_bytes(
            b"cmake_minimum_required(VERSION 3.20)\nproject(sample LANGUAGES NONE)\nenable_testing()\n"
            b"add_test(NAME example COMMAND \"\x24{CMAKE_COMMAND}\" -E true)\n"
            b"install(FILES VERSION DESTINATION share)\n")
        self.commit()
        for verb in ("ci", "package"):
            self.invoke(verb, "--project", self.root)
        stage = self.root / ".execute/djinn-void/packages/sample-app-v1.0.0"
        self.assertEqual((stage / "share/VERSION").read_bytes(), b"1.0.0\n")


if __name__ == "__main__":
    unittest.main()
