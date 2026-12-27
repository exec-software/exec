# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Offline recipe checks in temporary projects, with no user Cargo configuration."""

import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parent))
from project_recipes import run_recipe, validate_recipes


SCRIPT = '''import json
from pathlib import Path
import sys

with Path("calls.jsonl").open("a") as log:
    print(json.dumps([str(Path.cwd()), sys.stdin.read(), sys.argv[1:]]), file=log)
raise SystemExit(int(sys.argv[1]))
'''


class RecipeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="djinn recipes ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home / "project with spaces"
        self.root.mkdir()
        self.project = SimpleNamespace(root=self.root, build={})
        self.output = self.root / "calls.jsonl"
        self.target = self.root / ".execute/djinn-void/cargo-target"
        (self.root / "test program.py").write_text(SCRIPT)
        self.runner = [sys.executable, "-I", "-B", "test program.py"]

    def test_argv_is_literal_and_build_and_test_are_independent(self):
        args = ["0", "", "two words", "$HOME", "a;b", "-c", "*.txt", "λ"]
        self.project.build = {"command": self.runner + args, "test": self.runner + ["23"]}
        cwd = Path.cwd()
        validate_recipes(self.project)
        self.assertFalse(self.output.exists())
        run_recipe(self.project, "build")
        self.assertEqual(json.loads(self.output.read_text()), [str(self.root), "", args])
        with self.assertRaises(subprocess.CalledProcessError) as error:
            run_recipe(self.project, "test")
        self.assertEqual(error.exception.returncode, 23)
        self.assertEqual(len(self.output.read_text().splitlines()), 2)
        self.assertEqual(Path.cwd(), cwd)
        self.assertFalse(self.target.exists())

    def test_absent_actions_and_inspection_never_imply_work(self):
        with patch("project_recipes.subprocess.run") as invoke:
            validate_recipes(self.project)
            self.project.build = {"test": self.runner + ["0"], "cargoWorkspace": False}
            validate_recipes(self.project)
            for action in ("build", "ci", "inspect", "check", "install"):
                with self.assertRaises(ValueError):
                    run_recipe(self.project, action)
            self.project.build = {"command": self.runner + ["0"]}
            with self.assertRaises(ValueError):
                run_recipe(self.project, "test")
            invoke.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_shapes_shells_interpolation_and_inline_code_rejected_before_running(self):
        for bad in ([], None, 0, "echo value", [""], ["-x"], ["tool", None],
                    ["tool", "\0"], ["sh", "setup.sh"], ["/bin/bash", "-lc", "true"],
                    ["env", "sh", "-c", "true"], ["pwsh.exe", "-Command", "true"],
                    ["python3", "-I", "-c", "print(0)"], ["node", "--eval=0"],
                    ["python3", "-X", "dev", "-c", "print(0)"], ["sh -c true"],
                    ["tool", "$(pwd)"], ["cargo", "install", "sample"]):
            with self.subTest(bad=bad):
                self.project.build = {"command": self.runner + ["0"], "test": bad}
                with self.assertRaises(ValueError):
                    run_recipe(self.project, "build")
        self.assertFalse(self.output.exists())

    def test_argument_audit_covers_both_recipes_and_redacts_findings(self):
        canary = secrets.token_hex(18)
        for suffix in (["gh" + "p_" + canary], ["--password", canary], ["--token", canary],
                       ["--api-key" + "=" + canary], ["https://u:" + canary + "@example.invalid"]):
            self.project.build = {"command": self.runner + ["0"], "test": self.runner + suffix}
            with self.assertRaises(ValueError) as error:
                run_recipe(self.project, "build")
            self.assertNotIn(canary, str(error.exception))
        self.assertFalse(self.output.exists())

    def test_cargo_requires_a_boolean_and_no_competing_recipe(self):
        for value in (0, 1, "true", [], None):
            self.project.build = {"cargoWorkspace": value}
            with self.assertRaisesRegex(ValueError, "boolean"):
                validate_recipes(self.project)
        for field in ("command", "test"):
            self.project.build = {"cargoWorkspace": True, field: self.runner + ["0"]}
            with self.assertRaisesRegex(ValueError, "combined"):
                validate_recipes(self.project)

    def test_cargo_requires_local_regular_inputs_and_unlinked_output(self):
        self.project.build = {"cargoWorkspace": True}
        elsewhere = self.home / "outside"
        elsewhere.mkdir()
        for name in ("Cargo.toml", "Cargo.lock"):
            path = self.root / name
            with self.assertRaises(ValueError):
                validate_recipes(self.project)
            (elsewhere / name).write_text("fixture")
            path.symlink_to(elsewhere / name)
            with self.assertRaises(ValueError):
                validate_recipes(self.project)
            path.unlink()
            path.write_text("fixture")
        validate_recipes(self.project)
        self.assertFalse((self.root / ".execute").exists())
        with patch("project_recipes.subprocess.run") as invoke:
            for directory in (self.target.parent.parent, self.target.parent, self.target):
                directory.symlink_to(elsewhere, target_is_directory=True)
                with self.assertRaises(ValueError):
                    run_recipe(self.project, "build")
                directory.unlink()
                directory.mkdir()
            invoke.assert_not_called()
        self.assertEqual(sorted(p.name for p in elsewhere.iterdir()), ["Cargo.lock", "Cargo.toml"])

    def test_cargo_recipe_is_exact_and_never_runs_for_other_actions(self):
        self.project.build = {"cargoWorkspace": True}
        for name in ("Cargo.toml", "Cargo.lock"):
            (self.root / name).touch()
        with patch("project_recipes.subprocess.run") as invoke:
            validate_recipes(self.project)
            for action in ("check", "inspect", "install", "ci"):
                with self.assertRaises(ValueError):
                    run_recipe(self.project, action)
            invoke.assert_not_called()
            self.assertFalse(self.target.exists())
            for action in ("build", "test"):
                run_recipe(self.project, action)
                args, options = invoke.call_args
                self.assertEqual(args[0], ["cargo", action, "--workspace", "--locked", "--offline"])
                self.assertEqual(options["cwd"], self.root)
                self.assertTrue(options["check"])
                self.assertFalse(options.get("shell", False))
                for key in ("CARGO_TARGET_DIR", "CARGO_BUILD_BUILD_DIR"):
                    self.assertEqual(options["env"][key], str(self.target))
            self.assertEqual(invoke.call_count, 2)

    @unittest.skipUnless(shutil.which("cargo") and shutil.which("rustc"), "Rust toolchain unavailable")
    def test_real_offline_workspace_build_then_test(self):
        self.project.build = {"cargoWorkspace": True}
        member = self.root / "sample"
        (member / "src").mkdir(parents=True)
        (self.root / "Cargo.toml").write_text('[workspace]\nmembers=["sample"]\nresolver="2"\n')
        (member / "Cargo.toml").write_text(
            '[package]\nname="recipe-fixture"\nversion="0.1.0"\nedition="2021"\n')
        (member / "src/lib.rs").write_text(
            '#[test]\nfn run() { std::fs::write("test-ran", "ok").unwrap(); }\n')
        env = dict(PATH=os.environ["PATH"], HOME=str(self.home), TMPDIR=str(self.home),
                   CARGO_HOME=str(self.home / "cargo-home"), CARGO_NET_OFFLINE="true",
                   RUSTUP_HOME=os.environ.get("RUSTUP_HOME", str(Path.home() / ".rustup")),
                   RUSTUP_AUTO_INSTALL="0")
        if "RUSTUP_TOOLCHAIN" in os.environ:
            env["RUSTUP_TOOLCHAIN"] = os.environ["RUSTUP_TOOLCHAIN"]
        with patch.dict(os.environ, env, clear=True):
            subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=self.root,
                           stdin=subprocess.DEVNULL, timeout=30, check=True)
            lock = (self.root / "Cargo.lock").read_bytes()
            run_recipe(self.project, "build")
            self.assertTrue((self.target / "debug/librecipe_fixture.rlib").is_file())
            self.assertFalse((member / "test-ran").exists())
            run_recipe(self.project, "test")
            self.assertEqual((member / "test-ran").read_text(), "ok")
            self.assertEqual((self.root / "Cargo.lock").read_bytes(), lock)
            self.assertFalse((self.root / "target").exists())


if __name__ == "__main__":
    unittest.main()
