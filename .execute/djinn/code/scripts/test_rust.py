# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Black-box tests of the installed bundle with a dependency-free offline crate."""

import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import unittest


DJINN = Path(__file__).resolve().parents[3] / "djinn.an"
CANON = '''nildata 1
object
  schema is "djinn.project.v1"
  name is "forge"
  version is "v0.1.0"
  tags is an array
    item is "rust"
  end array
end object
'''
CARGO = '''[package]
name = "fixture"
version = "0.1.0"
edition = "2021"
'''
SOURCE = '''fn main() {
    println!("app-args={:?}", std::env::args().skip(1).collect::<Vec<_>>());
    assert!(std::path::Path::new("Cargo.toml").is_file());
    if std::env::args().any(|arg| arg == "--fixture-exit") {
        std::process::exit(17);
    }
}
#[test]
fn actual_test() {
    assert_eq!(2 + 2, 4);
}
'''
CI_SOURCE = '''fn main() {}

#[test]
fn actual_ci_test() {
    assert_eq!(env!("CARGO_PKG_NAME"), "fixture");
}
'''


class RustTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="djinn cargo ")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.root = self.folder / "managed crate"
        self.target = self.root / ".execute/djinn-void/cargo-target"
        self.canon = self.root / "djinn.forge.nildata"
        self.lock = self.root / "Cargo.lock"
        self.source = self.root / "src/main.rs"
        for area in ("djinn-hoard", "djinn-runtime/warehouse", "djinn/code/scripts"):
            (self.root / ".execute" / area).mkdir(parents=True)
        self.source.parent.mkdir()
        (self.root / "license").write_text("Execute Software\n")
        (self.root / "version").write_text("v0.1.0\n")
        (self.root / "Cargo.toml").write_text(CARGO)
        self.source.write_text(SOURCE)
        self.canon.write_text(CANON)
        self.env = {
            "HOME": str(self.folder),
            "PATH": os.environ["PATH"],
            "RUSTUP_HOME": os.environ.get("RUSTUP_HOME", str(Path.home() / ".rustup")),
            "CARGO_HOME": str(self.folder / "cargo"),
            "CARGO_NET_OFFLINE": "true",
            "CARGO_TARGET_DIR": str(self.folder / "wrong-target"),
            "CARGO_BUILD_BUILD_DIR": str(self.folder / "wrong-build"),
        }
        if "RUSTUP_TOOLCHAIN" in os.environ:
            self.env["RUSTUP_TOOLCHAIN"] = os.environ["RUSTUP_TOOLCHAIN"]
        subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=self.root,
                       env=self.env, check=True, timeout=60, capture_output=True)

    def invoke(self, *args, cwd=None, expected=0):
        done = subprocess.run([DJINN, *args], cwd=cwd or self.root, env=self.env,
                              text=True, capture_output=True, timeout=60)
        output = done.stdout + done.stderr
        self.assertEqual(done.returncode, expected, output[:1200])
        return output

    def test_real_locked_cargo_uses_selected_project_and_managed_target(self):
        # A target repo's provider and embedded Djinn manifest must be ignored.
        scripts = self.root / ".execute/djinn/code/scripts"
        (scripts / "rust.py").write_text("raise SystemExit(39)\n")
        (scripts.parent / "nil.project.nildata").write_text("not a NIL application\n")
        before = self.lock.read_bytes()
        self.invoke("check", "--project", self.root, cwd=self.folder)
        self.assertIn("actual_test", self.invoke("build", "test"))
        self.invoke("build", "--project", self.root / "Cargo.toml", cwd=self.folder)
        self.assertTrue((self.target / "debug/fixture").is_file())
        output = self.invoke("run", "--project", self.root, "--", "--locked", "two words",
                             "--target-dir", "elsewhere", cwd=self.folder)
        self.assertIn('app-args=["--locked", "two words", "--target-dir", "elsewhere"]', output)
        self.invoke("run", "--", "--fixture-exit", expected=17)
        self.assertEqual(before, self.lock.read_bytes())
        for path in (self.folder / "wrong-target", self.folder / "wrong-build",
                     self.root / "elsewhere", self.root / "target"):
            self.assertFalse(path.exists())

    def test_ci_checks_builds_and_runs_unit_and_doc_tests_in_order(self):
        self.source.write_text(CI_SOURCE)
        (self.source.parent / "lib.rs").write_text(
            "/// ```\n/// assert_eq!(fixture::number(), 3);\n/// ```\n"
            "pub fn number() -> u8 {\n    3\n}\n")
        before = self.lock.read_bytes()
        output = self.invoke("ci", "--project", self.root, cwd=self.folder)
        self.assertEqual(
            [line.split()[-1] for line in output.splitlines() if line.startswith("djinn ci: cargo ")],
            ["metadata", "fmt", "clippy", "check", "test", "build"],
        )
        self.assertIn("actual_ci_test", output)
        self.assertIn("src/lib.rs - number", output)
        self.assertTrue((self.target / "debug/fixture").is_file())
        self.assertEqual(self.lock.read_bytes(), before)
        for path in (self.folder / "wrong-target", self.folder / "wrong-build", self.root / "target"):
            self.assertFalse(path.exists())

    def test_ci_rejects_cargo_version_mismatch_before_formatting(self):
        (self.root / "version").write_text("v0.1.1\n")
        self.canon.write_text(CANON.replace("v0.1.0", "v0.1.1"))
        output = self.invoke("ci", expected=1)
        self.assertIn("root Cargo package version", output)
        self.assertNotIn("djinn ci: cargo fmt", output)

    def test_ci_rejects_an_enclosing_workspace(self):
        (self.folder / "Cargo.toml").write_text(
            '[workspace]\nmembers = ["managed crate"]\nresolver = "2"\n')
        (self.folder / "Cargo.lock").write_bytes(self.lock.read_bytes())
        output = self.invoke("ci", expected=1)
        self.assertIn("Cargo workspace", output)
        self.assertNotIn("djinn ci: cargo fmt", output)

    def test_ci_covers_nondefault_workspace_members(self):
        self.source.write_text(CI_SOURCE)
        (self.root / "Cargo.toml").write_text(
            CARGO + '\n[workspace]\nmembers = ["extra"]\ndefault-members = ["."]\n')
        member = self.root / "extra"
        (member / "src").mkdir(parents=True)
        (member / "Cargo.toml").write_text(CARGO.replace("fixture", "extra").replace("0.1.0", "3.0.0"))
        (member / "src/lib.rs").write_text(
            '#[test]\nfn nondefault_member() {\n    panic!("member test ran");\n}\n')
        subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=self.root,
                       env=self.env, check=True, timeout=60, capture_output=True)
        output = self.invoke("ci", expected=101)
        self.assertIn("member test ran", output)
        self.assertNotIn("djinn ci: cargo build", output)

    def test_ci_rejects_stale_lock_without_rewriting_it(self):
        self.source.write_text(CI_SOURCE)
        self.lock.write_text(self.lock.read_text().replace('version = "0.1.0"', 'version = "0.0.1"'))
        before = self.lock.read_bytes()
        output = self.invoke("ci", expected=101)
        self.assertIn("--locked", output)
        self.assertEqual(before, self.lock.read_bytes())
        self.assertNotIn("djinn ci: cargo test", output)

    def test_ci_format_failure_preserves_source_and_stops_before_clippy(self):
        unformatted = "fn main( ){ }\n"
        self.source.write_text(unformatted)
        output = self.invoke("ci", expected=1)
        self.assertIn("djinn ci: cargo fmt failed", output)
        self.assertNotIn("djinn ci: cargo clippy", output)
        self.assertEqual(self.source.read_text(), unformatted)

    def test_ci_denies_lints_and_stops_before_check(self):
        self.source.write_text("fn main() {\n    let unused_number = 3;\n}\n")
        output = self.invoke("ci", expected=101)
        self.assertIn("djinn ci: cargo clippy failed", output)
        self.assertNotIn("djinn ci: cargo check", output)

    def test_ci_failed_test_stops_before_build(self):
        self.source.write_text(CI_SOURCE.replace('"fixture"', '"different"'))
        output = self.invoke("ci", expected=101)
        self.assertIn("djinn ci: cargo test failed", output)
        self.assertNotIn("djinn ci: cargo build", output)

    def test_stale_lock_and_compile_failures_reach_the_caller(self):
        before = self.lock.read_bytes()
        manifest = self.root / "Cargo.toml"
        manifest.write_text(CARGO.replace("0.1.0", "0.1.1"))
        for action in ("build", "check", "test", "run"):
            self.assertIn("--locked", self.invoke(action, expected=101))
            self.assertEqual(before, self.lock.read_bytes())
        manifest.write_text(CARGO)
        self.source.write_text('compile_error!("fixture failure");\nfn main() {}\n')
        self.assertIn("fixture failure", self.invoke("check", expected=101))

    def test_audit_blocks_all_actions_before_cargo_even_when_disabled(self):
        options = "  audit is an object\n    enabled is false\n    gateBuild is false\n  end object\n"
        self.canon.write_text(CANON.replace("end object\n", options + "end object\n"))
        marker = "gh" + "p_" + secrets.token_hex(18)
        (self.root / ".env").write_text(marker)
        for action in ("build", "check", "test", "run", "ci"):
            output = self.invoke(action, expected=1)
            self.assertIn("github-token", output)
            self.assertNotIn(marker, output)
            self.assertFalse(self.target.exists())

    def test_reject_missing_or_ambiguous_rust_declarations(self):
        for bad in (CANON.replace('"rust"', '"ny"'), CANON.replace('"forge"', '"wrong"'),
                    CANON.replace("project.v1", "project.v2"), CANON.replace('"rust"', "42")):
            self.canon.write_text(bad)
            self.invoke("check", expected=1)
        self.canon.unlink()
        self.invoke("check", expected=1)
        self.canon.write_text(CANON)
        extra = self.root / "djinn.second.nildata"
        extra.write_text(CANON)
        self.invoke("check", expected=1)
        extra.unlink()
        self.invoke("live", expected=1)
        self.invoke("build", "--target-dir", "other", expected=1)
        self.lock.unlink()
        self.assertIn("Cargo.lock", self.invoke("test", expected=1))
        self.assertFalse(self.lock.exists())
        (self.root / "Cargo.toml").unlink()
        self.assertIn("Cargo.toml", self.invoke("run", expected=1))
        self.assertFalse(self.target.exists())

    def test_refuse_linked_artifact_directory(self):
        elsewhere = self.folder / "outside"
        elsewhere.mkdir()
        self.target.parent.mkdir()
        self.target.symlink_to(elsewhere, target_is_directory=True)
        self.invoke("build", expected=1)
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_inspect_preserves_exact_required_cargo_names_only(self):
        self.invoke("inspect")
        (self.root / "Cargo.TOML").write_text("unrelated\n")
        self.assertIn("Cargo.TOML", self.invoke("inspect", expected=2))


if __name__ == "__main__":
    unittest.main()
