# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Run the bundled CLI against standalone sources without installing a kit."""

import json
import os
from pathlib import Path
import runpy
import secrets
import shutil
import subprocess
import tarfile
import tempfile
import unittest


DJINN = Path(__file__).resolve().parents[3] / "djinn.an"


def manifest(root, name="sample-app", driver="project", version="v1-rc.1", **build):
    lines = ["nildata 1", "object", '  schema is "djinn.project.v1"',
             f'  name is "{name}"', f'  version is "{version}"',
             "  build is an object", f'    driver is "{driver}"']
    for field, value in build.items():
        if isinstance(value, list):
            lines.append(f"    {field} is an array")
            lines.extend("      item is " + json.dumps(arg) for arg in value)
            lines.append("    end array")
        else:
            lines.append(f"    {field} is " + json.dumps(value))
    lines += ["  end object", "end object", ""]
    path = root / f"djinn.{name}.nildata"
    path.write_text("\n".join(lines))
    return path


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="standalone kit ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "existing checkout"
        self.src = self.root / "Source Files"
        self.src.mkdir(parents=True)
        self.implementation = self.src / "Main.py"
        self.implementation.write_text("raise SystemExit('workload must never start')\n")
        self.out = self.root / ".execute/djinn-void/packages"
        self.env = dict(HOME=str(self.home), PATH=os.defpath, GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file",
                        GIT_CEILING_DIRECTORIES=str(self.home), GIT_TERMINAL_PROMPT="0")
        self.git(self.root, "init", "-q", "--template=", "--initial-branch=main")

    def git(self, root, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Local", "-c", "user.email=fixture@example.invalid", *args],
            cwd=root, env=self.env, text=True, stderr=subprocess.STDOUT,
        ).strip()

    def invoke(self, verb, root=None, *, expect=0, implicit=False, private=None):
        project = root or self.root
        command = [DJINN, verb] + ([] if implicit else ["--project", project])
        proc = subprocess.run(command, cwd=project if implicit else self.home, env=self.env,
                              text=True, capture_output=True, timeout=45)
        output = proc.stdout + proc.stderr
        if private:
            self.assertFalse(private in output, "found protected value in output")
        self.assertNotIn("Traceback", output)
        self.assertEqual(proc.returncode, expect, output[:600])
        return output

    def test_minimal_manifest_has_no_default_commands_or_setup(self):
        manifest(self.root)
        self.invoke("inspect")
        self.invoke("check", self.src, implicit=True)
        for verb in ("build", "test", "prepare", "ci", "package"):
            self.invoke(verb, expect=1)
        self.assertFalse((self.root / ".execute").exists())
        self.assertFalse((self.root / "version").exists())
        self.assertFalse((self.root / "license").exists())

    def test_private_license_and_tracked_snapshot_survive_repackaging(self):
        terms = self.root / "Terms.txt"
        terms.write_text("Internal trial. All rights reserved.\n")
        version = self.root / "RELEASE"
        version.write_text("3.1.0\n")
        doc = manifest(self.root, version="v3.1.0", licenseFile=terms.name,
                       versionFile=version.name, packageFiles=[self.src.name])
        self.git(self.root, "add", "--", ".")
        (self.src / "ignored.py").write_text("# scratch\n")
        (self.root / "unselected.md").write_text("outside the allowlist\n")
        self.git(self.root, "add", "unselected.md")
        self.invoke("inspect")
        self.invoke("check")
        self.assertFalse(self.out.exists())
        self.invoke("package")
        stage = self.out / "sample-app-v3.1.0"
        archive = self.out / (stage.name + ".tar.gz")
        before = archive.read_bytes()
        with tarfile.open(archive) as tar:
            selected = [doc, self.implementation, terms, version]
            expected = {stage.name + "/" + str(p.relative_to(self.root)) for p in selected}
            self.assertEqual(set(tar.getnames()), expected)
            for p in selected:
                relative = p.relative_to(self.root)
                self.assertEqual(tar.extractfile(stage.name + "/" + str(relative)).read(), p.read_bytes())
                self.assertEqual((stage / relative).read_bytes(), p.read_bytes())
        self.invoke("package")
        self.assertEqual(before, archive.read_bytes())
        self.implementation.write_text("# unstaged edit\n")
        self.invoke("package", expect=1)
        self.assertEqual(before, archive.read_bytes())
        version.write_text("9.0.0\n")
        self.invoke("check", expect=1)

    def test_commands_are_separate_explicit_and_literal(self):
        script = self.root / "Run task.py"
        script.write_text("import sys, pathlib, json\n"
                          "pathlib.Path(sys.argv[1]).write_text(json.dumps(sys.argv[2:]))\n"
                          "sys.exit(23 if sys.argv[1] == 'test.log' else 0)\n")
        extra = ["two words", "$HOME", "a;b", "*"]
        manifest(self.root, command=["python3", script.name, "build.log", *extra],
                 test=["python3", script.name, "test.log"], packageFiles=[script.name])
        self.git(self.root, "add", "--", ".")
        for verb in ("inspect", "check", "package"):
            self.invoke(verb)
        self.assertFalse(list(self.root.glob("*.log")))
        self.invoke("test", expect=23)
        self.assertTrue((self.root / "test.log").is_file())
        self.assertFalse((self.root / "build.log").exists())
        self.invoke("build")
        self.assertEqual(json.loads((self.root / "build.log").read_text()), extra)
        manifest(self.root, command=["sh", "-c", "exit 0"])
        self.invoke("check", expect=1)

    def test_synthetic_finding_prevents_a_recipe_or_package(self):
        token = "gh" + "p_" + secrets.token_hex(18)
        self.implementation.write_text("# " + token + "\n")
        manifest(self.root, command=["touch", "unexpected"], packageFiles=[self.src.name])
        self.git(self.root, "add", "--", ".")
        for verb in ("inspect", "check", "build", "package"):
            output = self.invoke(verb, expect=1, private=token)
            self.assertIn("provider token", output)
        self.assertFalse((self.root / "unexpected").exists())
        self.assertFalse(self.out.exists())

    def test_independent_mounted_and_detached_archives_match(self):
        unit = self.home / "unit"
        unit.mkdir()
        self.git(unit, "init", "-q", "--template=", "--initial-branch=main")
        (unit / "library.rs").write_text("pub fn answer() -> u8 { 42 }\n")
        manifest(unit, "sample-unit", "project-unit", "v5", packageFiles=["library.rs"])
        self.git(unit, "add", ".")
        self.git(unit, "commit", "-qm", "Local source")
        mount = "components/sample"
        manifest(self.root, units=[mount], packageFiles=[self.src.name])
        self.git(self.root, "submodule", "add", "-q", str(unit), mount)
        self.git(self.root, "add", ".")
        child = self.root / mount
        self.assertIn("sample-unit v5", self.invoke("inspect"))
        self.invoke("check")
        self.invoke("package")
        self.invoke("package", unit)
        self.invoke("package", child)
        archive = ".execute/djinn-void/packages/sample-unit-v5.tar.gz"
        self.assertEqual((unit / archive).read_bytes(), (child / archive).read_bytes())
        self.git(child, "commit", "--allow-empty", "-qm", "Changed revision")
        self.invoke("check", expect=1)
        self.invoke("package", child, expect=1)

    def test_prepare_installs_only_requested_local_wheel(self):
        helper = runpy.run_path(str(Path(__file__).with_name("test_project_python.py")))
        digest = helper["wheel"](self.root / "local wheels")
        lock = self.root / "requirements.lock"
        lock.write_text(helper["PIN"] + "--hash=sha256:" + digest + "\n")
        manifest(self.root, pythonRequirements=lock.name, pythonWheels="local wheels")
        self.invoke("check")
        self.assertFalse((self.root / ".execute").exists())
        self.invoke("prepare")
        script = self.out.parent / "python/sample-app-v1-rc.1/bin/djinn-fixture"
        self.assertEqual(subprocess.check_output([script], cwd=self.home, env=self.env,
                                                 text=True).strip(), "offline fixture")
        self.invoke("prepare", expect=1)
        self.assertTrue(script.is_file())

    @unittest.skipUnless(shutil.which("cargo") and shutil.which("rustc"), "Rust toolchain unavailable")
    def test_explicit_workspace_build_and_test_keep_lock(self):
        self.env.update(PATH=os.environ["PATH"], CARGO_HOME=str(self.home / "cargo"),
                        RUSTUP_HOME=os.environ.get("RUSTUP_HOME", str(Path.home() / ".rustup")),
                        RUSTUP_AUTO_INSTALL="0", CARGO_NET_OFFLINE="true")
        if "RUSTUP_TOOLCHAIN" in os.environ:
            self.env["RUSTUP_TOOLCHAIN"] = os.environ["RUSTUP_TOOLCHAIN"]
        member = self.root / "sample"
        (member / "src").mkdir(parents=True)
        (self.root / "Cargo.toml").write_text('[workspace]\nmembers=["sample"]\nresolver="2"\n')
        (member / "Cargo.toml").write_text('[package]\nname="sample-app"\nversion="0.1.0"\nedition="2021"\n')
        (member / "src/lib.rs").write_text('#[test]\nfn works() { assert_eq!(2 + 2, 4); }\n')
        subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=self.root, env=self.env,
                       check=True, timeout=30)
        lock = (self.root / "Cargo.lock").read_bytes()
        manifest(self.root, cargoWorkspace=True)
        self.invoke("check")
        self.assertFalse((self.root / ".execute").exists())
        self.invoke("build")
        self.assertTrue((self.out.parent / "cargo-target/debug/libsample_app.rlib").is_file())
        self.assertIn("1 passed", self.invoke("test"))
        self.assertEqual((self.root / "Cargo.lock").read_bytes(), lock)

    def test_optional_dependencies_are_validated_without_execution(self):
        manifest(self.root, cargoWorkspace=True)
        self.invoke("check", expect=1)
        (self.root / "Cargo.toml").write_text("[workspace]\nmembers = []\n")
        (self.root / "Cargo.lock").write_text("version = 3\n")
        self.invoke("check")
        lock = self.root / "requirements.lock"
        manifest(self.root, pythonRequirements=lock.name)
        lock.write_text("sample>=1.0\n")
        self.invoke("check", expect=1)
        lock.write_text("sample==1.0 --hash=sha256:" + "1" * 64 + "\n")
        self.invoke("check")
        self.assertFalse((self.root / ".execute").exists())


if __name__ == "__main__":
    unittest.main()
