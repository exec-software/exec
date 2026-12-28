# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Black-box CI checks with disposable projects and an SDK that only records argv."""

import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import unittest


DJINN = Path(__file__).resolve().parents[3] / "djinn.an"
VERSION = "v1-rc.1"
STAGES = ("check", "test", "build")
PROJECT = """nildata 1
object
  schema is "djinn.project.v1"
  name is "sample"
  version is "v1-rc.1"
  tags is an array
    item is "matrix"
  end array
end object
"""
APPLICATION = """nildata 1
object
  schema is "nil.project.v1"
  name is "sample"
  entry is "src/main.matrix"
  outputDirectory is "build"
end object
"""
PROBE = r'''#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

with open(os.environ["CI_CALLS"], "a", encoding="utf-8") as log:
    print(json.dumps([Path(sys.argv[0]).name, *sys.argv[1:]]), file=log)
if sys.argv[1:2] == [os.environ.get("CI_FAIL_STAGE")]:
    sys.exit(int(os.environ["CI_FAIL_CODE"]))
'''


class CiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn ci ")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.root = self.folder / "selected project"
        self.runtime = self.root / ".execute/djinn-runtime"
        (self.runtime / "warehouse").mkdir(parents=True)
        (self.root / ".execute/djinn-hoard").mkdir()
        (self.root / "license").write_text("Execute Software\n")
        self.version = self.root / "version"
        self.version.write_text(VERSION + "\n")
        self.canon = self.root / "djinn.sample.nildata"
        self.canon.write_text(PROJECT)
        self.app = self.root / "nil.project.nildata"
        self.app.write_text(APPLICATION)
        self.source = self.root / "src/main.matrix"
        self.source.parent.mkdir()
        self.source.write_text("!!! synthetic application\n")

        self.sdk = self.folder / "fake sdk"
        (self.sdk / "nilstd").mkdir(parents=True)
        (self.sdk / "nilstd/prelude.ny").touch()
        for name in ("nilbuild", "nilcompiler"):
            tool = self.sdk / name
            tool.write_text(PROBE)
            tool.chmod(0o700)
        self.log = self.folder / "calls.jsonl"
        self.env = {
            "HOME": str(self.folder),
            "PATH": os.defpath,
            "NIL_SDK": str(self.sdk),
            "CI_CALLS": str(self.log),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_ALLOW_PROTOCOL": "",
            "GIT_NO_LAZY_FETCH": "1",
        }
        self.canary = secrets.token_hex(18)

    def invoke(self, *args, cwd=None, code=0, stages=()):
        self.log.unlink(missing_ok=True)
        result = subprocess.run(
            [DJINN, *args], cwd=cwd or self.root, env=self.env,
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30,
        )
        output = result.stdout + result.stderr
        calls = self.log.read_text() if self.log.exists() else ""
        self.assertFalse(self.canary in output + calls, "synthetic credential disclosed")
        self.assertEqual(result.returncode, code, output[:1000])
        self.assertEqual(
            [json.loads(line) for line in calls.splitlines()],
            [["nilbuild", stage, "--project", str(self.app), "--sdk", str(self.sdk), "--locked"]
             for stage in stages],
        )
        return output

    def test_implicit_root_from_subdirectory(self):
        self.invoke("ci", cwd=self.source.parent, stages=STAGES)

    def test_explicit_root_overrides_unrelated_managed_cwd(self):
        other = self.folder / "different project"
        (other / ".execute").mkdir(parents=True)
        (other / "WrongName").touch()
        self.invoke("ci", "--project", self.root, cwd=other, stages=STAGES)
        record, = (self.runtime / "audits").glob("ci-*.nildata")
        receipt = record.read_text()
        self.assertIn('project is "sample"\n', receipt)
        self.assertIn(f'version is "{VERSION}"\n', receipt)
        self.assertIn('exitCode is 0\n', receipt)
        self.assertFalse((other / ".execute/djinn-runtime").exists())

    def test_each_tool_failure_stops_the_pipeline_and_preserves_its_status(self):
        for index, stage in enumerate(STAGES):
            with self.subTest(stage=stage):
                code = 17 + index
                self.env.update(CI_FAIL_STAGE=stage, CI_FAIL_CODE=str(code))
                self.invoke("ci", code=code, stages=STAGES[:index + 1])
                self.assertTrue(any(f"exitCode is {code}\n" in item.read_text()
                                    for item in (self.runtime / "audits").glob("ci-*.nildata")))

    def test_audit_cannot_be_disabled_and_runs_before_inspection(self):
        disabled = """  audit is an object
    enabled is false
    gateBuild is false
  end object
"""
        self.canon.write_text(PROJECT.replace("end object\n", disabled + "end object\n"))
        (self.root / "WrongName").touch()
        (self.root / ".env").write_text("gh" + "p_" + self.canary + "\n")
        out = self.invoke("ci", "--project", self.root, cwd=self.folder, code=1)
        self.assertIn("github-token", out)
        record, = (self.runtime / "audits").glob("ci-*.nildata")
        self.assertIn('project is "unverified"\n', record.read_text())
        self.assertNotIn("version is ", record.read_text())
        for file in self.runtime.rglob("*"):
            if file.is_file():
                self.assertFalse(self.canary.encode() in file.read_bytes(), "runtime disclosure")

    def test_clean_worktree_cannot_hide_a_staged_credential(self):
        def git(*args):
            subprocess.run(
                ["git", *args], cwd=self.root, env=self.env, stdin=subprocess.DEVNULL,
                capture_output=True, timeout=15, check=True,
            )

        git("init", "--quiet", "--template=")
        self.source.write_text("gh" + "p_" + self.canary + "\n")
        git("add", "--", "src/main.matrix")
        self.source.write_text("!!! safe working copy\n")
        # A calling agent's alternate index cannot hide the selected index.
        self.env["GIT_INDEX_FILE"] = str(self.folder / "empty-index")
        out = self.invoke("ci", "--project", self.root, cwd=self.folder, code=1)
        self.assertIn("github-token", out)

    def test_inspection_checks_selected_root_before_versions(self):
        (self.root / "WrongName").touch()
        self.version.write_text("v2-rc.1\n")
        out = self.invoke("ci", "--project", self.root, cwd=self.folder, code=2)
        self.assertIn("WrongName", out)

    def test_versions_must_exist_parse_and_match(self):
        for label, version, project in (
            ("mismatch", "v2-rc.1\n", PROJECT),
            ("invalid even when equal", "broken\n", PROJECT.replace(VERSION, "broken")),
            ("multiple lines", VERSION + "\n" + VERSION + "\n", PROJECT),
            ("missing file", None, PROJECT),
            ("empty file", "", PROJECT),
            ("missing field", VERSION, PROJECT.replace(f'  version is "{VERSION}"\n', "")),
            ("non-text field", VERSION, PROJECT.replace(f'"{VERSION}"', "1")),
        ):
            with self.subTest(label=label):
                if version is None:
                    self.version.unlink()
                else:
                    self.version.write_text(version)
                self.canon.write_text(project)
                self.invoke("ci", code=1)

    def test_project_identity_must_be_unique_and_match_the_filename(self):
        self.canon.unlink()
        self.invoke("ci", code=1)
        for invalid in (PROJECT.replace('"sample"', '"other"'),
                        PROJECT.replace("djinn.project.v1", "djinn.project.v2")):
            self.canon.write_text(invalid)
            self.invoke("ci", code=1)
        self.canon.write_text(PROJECT)
        (self.root / "djinn.second.nildata").write_text(PROJECT.replace('"sample"', '"second"'))
        self.invoke("ci", code=1)

    def test_embedded_tool_is_not_the_application(self):
        self.app.unlink()
        embedded = self.root / ".execute/djinn/code/nil.project.nildata"
        embedded.parent.mkdir(parents=True)
        embedded.write_text(APPLICATION.replace('"sample"', '"djinn"'))
        for action in ("ci", "check", "build", "test", "run", "live"):
            with self.subTest(action=action):
                self.assertIn("bundled manifest", self.invoke(action, code=1))
        self.invoke("build", "--dashboard", code=1)
        self.invoke("build", "--home", code=1)

    def test_unknown_extra_and_incomplete_arguments_do_not_launch_tools(self):
        for args in (
            ("--unknown",), ("--no-gate",), ("--accept-integrity",), ("build",),
            ("--project",), ("--project", self.root, "extra"),
            ("--project", self.root / "Cargo.toml"), ("--project", self.app),
            ("--project", self.root, "--project", self.root),
        ):
            with self.subTest(args=args):
                self.invoke("ci", *args, code=1)

    def test_ci_never_accepts_integrity_drift(self):
        policy = """  audit is an object
    enabled is true
    detectors is an array
      item is "secrets"
      item is "integrity"
    end array
    gateBuild is true
  end object
"""
        self.canon.write_text(PROJECT.replace("end object\n", policy + "end object\n"))
        self.invoke("audit", "--accept-integrity")
        baseline = self.runtime / "audits/integrity-manifest.nildata"
        before = baseline.read_bytes()
        self.source.write_text("!!! local edits awaiting review\n")
        for _ in range(2):
            self.assertIn("integrity:", self.invoke("ci", code=1))
            self.assertEqual(baseline.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
