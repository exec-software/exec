# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Exercise Djinn's native NIL dispatch without installing or downloading an SDK."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parent
KIT = SCRIPTS.parents[3]
DJINN = KIT / ".execute/djinn.an"
DRIVER = """#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FIXTURE_LOG"], "a") as stream:
    print(json.dumps(sys.argv[1:]), file=stream)
sys.exit(int(os.environ.get("FIXTURE_EXIT", "0")))
"""
COMPILER = """#!/usr/bin/env python3
import os, sys
from pathlib import Path
assert os.environ["NIL_STRICT_BOUNDS"] == "1"
assert (Path(sys.argv[2]) / "prelude.ny").is_file()
Path(sys.argv[sys.argv.index("-o") + 1]).write_text("test bundle")
"""


def fake_sdk(root, tree=False):
    tools = root / "build/bin" if tree else root
    library = root / ("nilstd/src" if tree else "nilstd")
    tools.mkdir(parents=True)
    library.mkdir(parents=True)
    # Mirror the public stdlib capabilities checked by the bootstrap script.
    apis = (
        "directory_names", "directory_exists", "escape_text", "read_regular_bytes",
        "from_bytes", "to_json", "run_foreground", "first_match", "capture_named",
        "run_wait", "read_line_option", "inspect_rooted_directory", "is_input_terminal",
        "begin_raw", "read_available", "end_raw", "full_match", "read_verified_rooted_snapshot",
    )
    (library / "prelude.ny").write_text("".join(f"pub fn {api}()\n" for api in apis))
    for name, code in (("nilbuild", DRIVER), ("nilcompiler", COMPILER), ("nilinterpreter", DRIVER)):
        if tree:
            (root / name).mkdir()  # Real source trees have these directories.
        (tools / name).write_text(code)
        (tools / name).chmod(0o700)
    return root


class NilDispatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="djinn nil ")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.root = self.folder / "managed app"
        self.execute = self.root / ".execute"
        self.code = self.execute / "djinn/code"
        self.log = self.folder / "calls.jsonl"
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.folder),
                    "FIXTURE_LOG": str(self.log)}
        for name in ("djinn/code", "djinn-hoard", "djinn-void", "djinn-api", "djinn-templates",
                     "djinn-licensing", "djinn-archive", "djinn-runtime/logs",
                     "djinn-runtime/audits", "djinn-runtime/warehouse"):
            (self.execute / name).mkdir(parents=True, exist_ok=True)
        self.manifest = self.root / "nil.project.nildata"
        for path in (self.manifest, self.code / self.manifest.name):
            shutil.copyfile(SCRIPTS.parent / self.manifest.name, path)
        (self.root / "src").mkdir()

    def command(self, *args, expected=0):
        done = subprocess.run([DJINN, *args], cwd=self.root / "src", env=self.env,
                              text=True, capture_output=True, timeout=30)
        output = done.stdout + done.stderr
        self.assertEqual(done.returncode, expected, output[:1000])
        self.assertNotIn("usage: djinn refactor", output)
        return output

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_direct_and_legacy_verbs_use_the_application_and_keep_argument_boundaries(self):
        sdk = fake_sdk(self.folder / "flat sdk")
        self.env["NIL_SDK"] = str(sdk)
        expected = []
        for prefix in ([], ["build"]):
            for action in ("build", "test", "check", "run"):
                extra = ["--", "--project", "two words"] if action == "run" else []
                self.command(*prefix, action, *extra)
                expected.append([action, "--project", str(self.manifest), "--sdk", str(sdk), *extra])
        self.assertEqual(self.calls(), expected)

    def test_run_distinguishes_project_selection_from_forwarded_project_arguments(self):
        sdk = fake_sdk(self.folder / "flat sdk")
        self.env["NIL_SDK"] = str(sdk)
        other = self.folder / "another app"
        (other / ".execute/djinn-runtime/warehouse").mkdir(parents=True)
        manifest = other / self.manifest.name
        shutil.copyfile(self.manifest, manifest)
        expected = []
        for prefix in ([], ["build"]):
            self.command(*prefix, "run", "--project", other, "--", "--project", "app option")
            expected.append(["run", "--project", str(manifest), "--sdk", str(sdk),
                             "--", "--project", "app option"])
            self.command(*prefix, "run", "--", "--project", other)
            expected.append(["run", "--project", str(self.manifest), "--sdk", str(sdk),
                             "--", "--project", str(other)])
            self.command(*prefix, "run", "--project", self.folder / "absent", expected=1)
            self.command(*prefix, "run", "--project", expected=1)
        self.assertEqual(self.calls(), expected)

    def test_tree_sdk_and_nested_application_precede_embedded_tool(self):
        sdk = fake_sdk(self.folder / "framework", tree=True)
        self.env["NIL_SDK"] = str(sdk)
        (self.root / "code").mkdir()
        nested = self.root / "code" / self.manifest.name
        self.manifest.rename(nested)
        self.command("check")
        nested.unlink()
        shutil.copyfile(KIT / "djinn.execute.nildata", self.root / "djinn.execute.nildata")
        self.command("test")
        self.assertEqual(self.calls(), [
            ["check", "--project", str(nested), "--sdk", str(sdk)],
            ["test", "--project", str(self.code / self.manifest.name), "--sdk", str(sdk)],
        ])

    def test_installed_sdk_and_driver_failure(self):
        sdk = fake_sdk(self.execute / "djinn-runtime/nil-sdk/bin")
        self.env["FIXTURE_EXIT"] = "23"
        self.command("test", expected=23)
        self.command("build", "check", expected=23)
        self.assertEqual(self.calls(), [
            [verb, "--project", str(self.manifest), "--sdk", str(sdk)] for verb in ("test", "check")
        ])

    def test_new_and_legacy_siblings_choose_the_matching_package_then_source_or_sdk(self):
        legacy = fake_sdk(self.folder / "exec-nil-framework", tree=True)
        self.command("check")
        framework = self.folder / "exec-nilf"
        installed = fake_sdk(framework / "sdk")
        self.command("check")
        packages = framework / ".execute/djinn-void/packages"
        current = fake_sdk(packages / "nilf-v2.1.0")
        fake_sdk(packages / "nilf-v3.0.0")
        (framework / "VERSION").write_text("2.1.0\n")
        self.command("check")
        self.env["NIL_SDK"] = str(framework)
        self.command("check")
        (framework / "VERSION").write_text("2.1.1\n")
        self.command("check")
        self.env["NIL_SDK"] = str(self.folder / "missing")
        self.command("check", expected=1)
        self.assertEqual([call[-1] for call in self.calls()],
                         list(map(str, (legacy, installed, current, current, installed))))

    def test_launcher_sdk_precedes_packages_and_falls_back_when_incomplete(self):
        framework = self.folder / "exec-nilf"
        output = framework / ".execute/djinn-void"
        package = fake_sdk(output / "packages/nilf-v1.0.0")
        (framework / "VERSION").write_text("1.0.0\n")
        generation = fake_sdk(output / ".sdk.store/versions/active")
        link = output / "sdk"
        link.symlink_to(generation.relative_to(output))
        self.command("build")
        (generation / "nilcompiler").unlink()
        self.command("build")
        self.assertEqual([call[-1] for call in self.calls()], [str(link), str(package)])

    def test_dashboard_checks_and_builds_the_correct_locked_manifest(self):
        sdk = fake_sdk(self.folder / "flat sdk")
        self.env["NIL_SDK"] = str(sdk)
        shutil.copyfile(KIT / "djinn.execute.nildata", self.root / "djinn.execute.nildata")
        target = self.code / "nil.dashboard.project.nildata"
        shutil.copyfile(SCRIPTS.parent / target.name, target)
        self.assertIn("install NIL Web", self.command("build", "--dashboard", expected=1))
        (self.execute / "djinn-runtime/nil-web/src/nilweb").mkdir(parents=True)
        self.command("build", "--dashboard")
        self.assertEqual(self.calls(), [
            [verb, "--project", str(target), "--sdk", str(sdk), "--locked"]
            for verb in ("check", "build")
        ])

    def test_home_requires_explicit_local_inputs_and_locks_both_phases(self):
        sdk = fake_sdk(self.folder / "flat sdk")
        self.env["NIL_SDK"] = str(sdk)
        shutil.copyfile(KIT / "djinn.execute.nildata", self.root / "djinn.execute.nildata")
        target = self.code / "nil.home.project.nildata"
        shutil.copyfile(SCRIPTS.parent / target.name, target)
        self.assertIn("home --setup", self.command("build", "--home", expected=1))
        for path in ("lambda/surface/scene.ny", "nildisplay/package.matrix",
                     "nildisplay/types.matrix", "linux-nested.so"):
            source = self.execute / "djinn-void/home-sdk" / path
            source.parent.mkdir(parents=True, exist_ok=True)
            source.touch()
        self.command("build", "--home")
        self.assertEqual(self.calls(), [
            [verb, "--project", str(target), "--sdk", str(sdk), "--locked"]
            for verb in ("check", "build")
        ])

    def test_bootstrap_uses_split_package_and_supports_uninstalled_cmake_builds(self):
        script = self.code / "scripts/build.sh"
        script.parent.mkdir()
        shutil.copyfile(SCRIPTS / "build.sh", script)
        framework = self.folder / "exec-nilf"
        build = fake_sdk(framework, tree=True)
        package = fake_sdk(framework / ".execute/djinn-void/packages/nilf-v2.1.0")
        (framework / "VERSION").write_text("2.1.0\n")
        fake_sdk(self.folder / "exec-nil-framework", tree=True)

        def expect(compiler):
            run = subprocess.run(["sh", script], cwd=self.folder, env=self.env,
                                 text=True, capture_output=True, check=True)
            self.assertIn(f"({compiler})", run.stdout)

        expect(package / "nilcompiler")
        active = fake_sdk(framework / ".execute/djinn-void/sdk")
        expect(active / "nilcompiler")
        (active / "nilinterpreter").unlink()
        expect(package / "nilcompiler")
        (package / "nilinterpreter").chmod(0o600)
        expect(build / "build/bin/nilcompiler")
        (package / "nilinterpreter").chmod(0o700)
        (framework / "VERSION").write_text("2.1.1\n")
        expect(build / "build/bin/nilcompiler")
        previous = build / "build/bin"
        for location in (".execute/djinn-void/cmake/bin", "build/cmake/bin"):
            tools = build / location
            tools.parent.mkdir(parents=True, exist_ok=True)
            previous.rename(tools)
            expect(tools / "nilcompiler")
            previous = tools
        (previous / "nilinterpreter").unlink()
        installed = fake_sdk(framework / "sdk")
        expect(installed / "nilcompiler")

    def test_invalid_selection_or_usage_never_invokes_the_driver(self):
        fake_sdk(self.execute / "djinn-runtime/nil-sdk")
        self.env["NIL_SDK"] = str(self.folder / "absent")
        self.command("check", expected=1)
        del self.env["NIL_SDK"]
        self.command("test", "extra", expected=1)
        self.command("build", "check", "extra", expected=1)
        self.command("clean")
        self.command("build", "clean")
        self.assertFalse(self.log.exists())

    def test_setup_creates_a_valid_field_name_and_preserves_project_edits(self):
        script = self.root / "setup.sh"
        shutil.copyfile(KIT / "setup.sh", script)
        shutil.copy(DJINN, self.execute / "djinn.an")
        canon = self.root / "djinn.atlas.nildata"
        cmd = ["sh", script, "--without-forge", "--offline", "--name", "atlas"]
        subprocess.run(cmd, cwd=self.folder, env=self.env, capture_output=True, check=True)
        self.assertIn('inSourceDebug is "code"', canon.read_text())
        edited = canon.read_text().replace("v1-rc.1", "v2-rc.1")
        canon.write_text(edited)
        subprocess.run(cmd, cwd=self.folder, env=self.env, capture_output=True, check=True)
        self.assertEqual(canon.read_text(), edited)

    def test_bootstrap_resolves_flat_and_source_framework_layouts(self):
        script = self.code / "scripts/build.sh"
        script.parent.mkdir()
        shutil.copyfile(SCRIPTS / "build.sh", script)
        bundle = self.execute / "djinn.an"
        for tree in (False, True):
            self.env["NIL_SDK"] = str(fake_sdk(self.folder / f"sdk {tree}", tree))
            subprocess.run(["sh", script], cwd=self.folder, env=self.env, capture_output=True, check=True)
            self.assertEqual(bundle.read_text(), "test bundle")
            self.assertTrue(os.access(bundle, os.X_OK))
            bundle.unlink()

    def test_old_sdk_cannot_replace_an_existing_bundle(self):
        script = self.code / "scripts/build.sh"
        script.parent.mkdir()
        shutil.copyfile(SCRIPTS / "build.sh", script)
        sdk = fake_sdk(self.folder / "old sdk")
        self.env["NIL_SDK"] = str(sdk)
        prelude = sdk / "nilstd/prelude.ny"
        prelude.write_text(prelude.read_text().replace("pub fn run_foreground", ""))
        bundle = self.execute / "djinn.an"
        bundle.write_text("previous bundle")
        result = subprocess.run(["sh", script], cwd=self.folder, env=self.env, capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(bundle.read_text(), "previous bundle")


if __name__ == "__main__":
    unittest.main()
