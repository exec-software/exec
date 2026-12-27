# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Offline black-box tests for a CMake project and an independently versioned source unit."""

import os
from pathlib import Path
import secrets
import subprocess
import tarfile
import tempfile
import unittest


DJINN = Path(__file__).resolve().parents[3] / "djinn.an"
ROOT = """nildata 1
object
  schema is "djinn.project.v1"
  name is "suite"
  version is "v1.0.0"
  build is an object
    driver is "cmake"
    units is an array
      item is "units/calc"
    end array
  end object
end object
"""
UNIT = """nildata 1
object
  schema is "djinn.project.v1"
  name is "calc"
  version is "v3-rc.2"
  build is an object
    driver is "cmake-unit"
    target is "answer"
    testRegex is "^calc[.]answer$"
    packageFiles is an array
      item is "src/main.cpp"
      item is "src/value.hpp"
    end array
  end object
end object
"""
CMAKE = """cmake_minimum_required(VERSION 3.20)
project(suite VERSION 1.0.0 LANGUAGES CXX)
include(GNUInstallDirs)
include(CTest)
if(NOT BUILD_TESTING OR NOT CMAKE_BUILD_TYPE STREQUAL "Release")
  message(FATAL_ERROR "expected a Release build with tests enabled")
endif()
add_executable(answer units/calc/src/main.cpp)
set_target_properties(answer PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin")
install(TARGETS answer RUNTIME DESTINATION "${CMAKE_INSTALL_BINDIR}")
add_test(NAME calc.answer COMMAND answer)
"""


class CMakeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn cmake tests ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.canary = secrets.token_hex(18)
        self.root = self.home / "project with spaces"
        self.unit = self.root / "units/calc"
        self.void = self.root / ".execute/djinn-void"
        self.build = self.void / "cmake"
        self.env = {
            "HOME": str(self.home), "TMPDIR": str(self.home), "PATH": os.defpath,
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CEILING_DIRECTORIES": str(self.home), "GIT_ALLOW_PROTOCOL": "file",
            "GIT_TERMINAL_PROMPT": "0", "CMAKE_BUILD_PARALLEL_LEVEL": "2",
        }
        for path in (self.root / ".execute/djinn-runtime/warehouse",
                     self.root / ".execute/djinn-hoard", self.unit / "src"):
            path.mkdir(parents=True)
        (self.root / "LICENSE").write_text("Execute Software\n")
        (self.root / "VERSION").write_text("1.0.0\n")
        (self.root / "djinn.suite.nildata").write_text(ROOT)
        (self.root / "CMakeLists.txt").write_text(CMAKE)
        (self.unit / "license").write_text("Execute Software\n")
        (self.unit / "version").write_text("v3-rc.2\n")
        (self.unit / "djinn.calc.nildata").write_text(UNIT)
        (self.unit / "src/main.cpp").write_text(
            '#include "value.hpp"\nint main() { return answer == 42 ? 0 : 1; }\n'
        )
        (self.unit / "src/value.hpp").write_text("constexpr int answer = 42;\n")
        for folder in (self.root, self.unit, self.unit / "src"):
            (folder / "unrelated.txt").write_text("unselected fixture\n")

    def command(self, *args, cwd=None, ok=True):
        result = subprocess.run(
            args, cwd=cwd or self.home, env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=90,
        )
        output = result.stdout + result.stderr
        self.assertFalse(self.canary in output, "synthetic credential disclosed in output")
        self.assertNotIn("Traceback", output)
        self.assertEqual(result.returncode == 0, ok, (args, result.returncode, output[-1800:]))
        return (output if args[0] == DJINN else result.stdout).strip()

    def djinn(self, verb, project=None, **opts):
        selection = ["--project", project] if project else []
        return self.command(DJINN, verb, *selection, **opts)

    def test_redacted_finding_blocks_configuration_and_packaging(self):
        (self.unit / "src/value.hpp").write_text(
            "constexpr int answer = 42;\n// gh" + "p_" + self.canary + "\n"
        )
        marker = self.root / "configure-started"
        (self.root / "CMakeLists.txt").write_text(
            'file(WRITE "${CMAKE_CURRENT_SOURCE_DIR}/configure-started" "started")\n' + CMAKE
        )
        for action in ("check", "build", "test", "ci", "package"):
            with self.subTest(action=action):
                output = self.djinn(action, self.root, ok=False)
                self.assertIn("CMake audit: possible", output)
                self.assertIn("line 2", output)
                self.assertFalse(marker.exists())
                self.assertFalse((self.build / "CMakeCache.txt").exists())
        self.assertIn("CMake audit: possible", self.djinn("package", self.unit, ok=False))
        for runtime in self.root.rglob(".execute"):
            for file in runtime.rglob("*"):
                if file.is_file():
                    self.assertFalse(self.canary.encode() in file.read_bytes(), "runtime disclosure")

    def test_root_build_ci_and_install(self):
        self.djinn("inspect", self.root)
        self.djinn("check", self.root)
        self.assertTrue((self.build / "CMakeCache.txt").is_file())
        self.djinn("build", cwd=self.root)
        self.command(self.build / "bin/answer")
        self.djinn("test", self.root)
        self.djinn("ci", self.root)
        self.djinn("package", self.root)
        stage = self.void / "packages/suite-v1.0.0"
        self.command(stage / "answer")
        self.assertFalse(list(stage.rglob("unrelated.txt")))
        self.assertFalse((self.root / "CMakeCache.txt").exists())

    def test_legacy_selection_from_outside_and_one_version_file(self):
        self.command(DJINN, "build", "check", "--project", self.unit)
        self.assertTrue((self.build / "CMakeCache.txt").exists())
        alternate = self.root / "version"
        if not alternate.exists():
            alternate.write_text("v1.0.0\n")
            self.assertIn("exactly one", self.djinn("inspect", self.root, ok=False))

    def test_unit_uses_parent_target_and_only_its_matching_tests(self):
        self.assertFalse((self.unit / ".execute").exists())
        self.assertFalse((self.unit / "CMakeLists.txt").exists())
        (self.root / "CMakeLists.txt").write_text(
            CMAKE + 'add_custom_target(unrelated ALL COMMAND "${CMAKE_COMMAND}" -E touch '
            '"${CMAKE_BINARY_DIR}/unrelated-built")\n'
            'add_test(NAME other.failure COMMAND "${CMAKE_COMMAND}" -E false)\n'
        )
        self.djinn("build", self.unit)
        self.command(self.build / "bin/answer")
        self.assertFalse((self.build / "unrelated-built").exists())
        self.djinn("test", cwd=self.unit / "src")
        self.djinn("ci", self.unit)
        self.djinn("ci", self.root, ok=False)
        self.assertIn("other.failure", (self.build / "Testing/Temporary/LastTest.log").read_text())

    def check_source_package(self, unit, files):
        stage = unit / ".execute/djinn-void/packages/calc-v3-rc.2"
        archive = stage.with_name(stage.name + ".tar.gz")
        selected = {"djinn.calc.nildata", "version", "license"} | files
        self.assertEqual({p.relative_to(stage).as_posix() for p in stage.rglob("*") if p.is_file()},
                         selected)
        with tarfile.open(archive, "r:gz") as tar:
            self.assertEqual(sorted(m.name for m in tar if m.isfile()),
                             sorted(f"{stage.name}/{path}" for path in selected))
            for path in selected:
                expected = (unit / path).read_bytes()
                self.assertEqual((stage / path).read_bytes(), expected)
                self.assertEqual(tar.extractfile(f"{stage.name}/{path}").read(), expected)
        return archive

    def test_standalone_unit_package_is_reproducible_and_contains_only_selected_files(self):
        unit = self.unit.rename(self.home / "detached unit")
        self.djinn("inspect", unit)
        self.djinn("package", cwd=unit)
        archive = self.check_source_package(unit, {"src/main.cpp", "src/value.hpp"})
        original = archive.read_bytes()
        os.utime(unit / "src/main.cpp", (123456789, 123456789))
        self.djinn("package", unit)
        self.assertEqual(archive.read_bytes(), original)

    def test_selected_directory_uses_git_files_and_explicit_file(self):
        unit = self.unit.rename(self.home / "standalone Git unit")
        (unit / "djinn.calc.nildata").write_text(
            UNIT.replace("src/main.cpp", "src").replace("src/value.hpp", "guide.txt")
        )
        (unit / "guide.txt").write_text("fixture guide\n")
        (unit / "src/nested").mkdir()
        (unit / "src/nested/more.hpp").write_text("// tracked nested source\n")
        self.command("git", "-C", unit, "init", "--quiet", "--template=", "--initial-branch=main")
        files = {"src/main.cpp", "src/value.hpp", "src/nested/more.hpp", "guide.txt"}
        self.command("git", "-C", unit, "add", "--", "license", "version", "djinn.calc.nildata",
                     "unrelated.txt", *sorted(files))
        # A tracked sibling is outside the selection. The untracked file is inside it.
        self.assertTrue((unit / "src/unrelated.txt").is_file())
        self.djinn("package", unit)
        self.check_source_package(unit, files)

    def test_missing_unit_and_version_mismatches_prevent_ci(self):
        for file, change in (
            (self.root / "VERSION", "1.0.1\n"),
            (self.unit / "version", "v3-rc.3\n"),
            (self.root / "djinn.suite.nildata", ROOT.replace('item is "units/calc"',
                                                             'item is "units/missing"')),
        ):
            with self.subTest(file=file.name):
                original = file.read_bytes()
                file.write_text(change)
                self.djinn("ci", self.root, ok=False)
                file.write_bytes(original)
        self.assertFalse((self.build / "bin/answer").exists())

    def test_empty_test_set_or_unmatched_unit_selector_is_an_error(self):
        (self.unit / "djinn.calc.nildata").write_text(UNIT.replace("^calc[.]answer$", "^absent$"))
        self.djinn("test", self.unit, ok=False)
        (self.unit / "djinn.calc.nildata").write_text(UNIT)
        (self.root / "CMakeLists.txt").write_text(CMAKE.partition("add_test(")[0])
        self.djinn("ci", self.root, ok=False)

    def test_reject_unknown_options_and_out_of_unit_package_selection(self):
        self.command(DJINN, "ci", "--project", cwd=self.root, ok=False)
        self.command(DJINN, "ci", "--project", self.root, "--unknown-option", ok=False)
        self.assertFalse((self.build / "CMakeCache.txt").exists())
        (self.unit / "djinn.calc.nildata").write_text(
            UNIT.replace("src/value.hpp", "../../unrelated.txt")
        )
        self.djinn("package", self.unit, ok=False)
        self.assertFalse((self.unit / ".execute/djinn-void/packages/calc-v3-rc.2").exists())

    def test_ci_and_package_refuse_a_submodule_checkout_different_from_the_parent_index(self):
        def git(repo, *args):
            return self.command("git", "-C", repo, "-c", "user.name=Fixture",
                                "-c", "user.email=fixture@example.invalid", *args)

        origin = self.unit.rename(self.home / "local source")
        for repo in (origin, self.root):
            git(repo, "init", "--quiet", "--template=", "--initial-branch=main")
        git(origin, "add", "--", ".")
        tree = git(origin, "write-tree")
        first = git(origin, "commit-tree", tree, "-m", "Pinned fixture")
        git(origin, "update-ref", "refs/heads/main", first)
        git(self.root, "submodule", "add", "--quiet", "--", origin, "units/calc")
        self.djinn("ci", self.root)
        self.djinn("package", self.unit)
        archive = self.check_source_package(self.unit, {"src/main.cpp", "src/value.hpp"})
        before = archive.stat().st_mtime_ns, archive.read_bytes()
        # Same source tree, different commit. Only the parent's gitlink fixes the revision.
        second = git(self.unit, "commit-tree", tree, "-p", first, "-m", "Other revision")
        git(self.unit, "checkout", "--quiet", "--detach", second)
        for action, project in (("ci", self.root), ("package", self.root), ("package", self.unit)):
            with self.subTest(action=action, project=project.name):
                output = self.djinn(action, project, ok=False)
                self.assertIn("submodule revision differs", output)
        self.assertEqual((archive.stat().st_mtime_ns, archive.read_bytes()), before)
        self.assertFalse((self.void / "packages/suite-v1.0.0").exists())


if __name__ == "__main__":
    unittest.main()
