# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Exercise the shipped Home command, page protocol and optional native window."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
DJINN = HERE.parents[2] / "djinn.an"
sys.path.append(str(HERE))
from home import Workspace, public_data, report, checks
from test_projects import manifest


class HomeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="home fixtures ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / "project one"
        self.repo.mkdir()
        self.env = dict(PATH=os.environ["PATH"], HOME=str(self.root), GIT_CONFIG_NOSYSTEM="1",
                        GIT_CONFIG_GLOBAL=os.devnull, DJINN_HOME_WORKSPACE=str(self.root))
        subprocess.run([HERE / "vcs-git.sh", "init", "-q", "--template=", "--initial-branch=main"],
                       cwd=self.repo, env=self.env, check=True)
        (self.repo / "selected").write_text("sample")

    def invoke(self, *args, code=0):
        result = subprocess.run([DJINN, "home", *args], env=self.env, cwd=self.root,
                                timeout=40, text=True, capture_output=True)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout[:500])
        return result.stdout

    def test_default_workspace_and_explicit_override_are_read_only(self):
        report = self.invoke("--report")
        self.assertIn("Local workspace report", report)
        self.assertIn("1 total", report)
        self.assertIn("AHEAD  BEHIND", report)
        self.assertIn("—       —  main / —", report)
        self.assertIn(str(self.repo), report)
        rows = json.loads(self.invoke("--json"))
        self.assertEqual(rows["schema"], "djinn.home.v1")
        self.assertEqual(rows["summary"]["unstaged"], 1)
        self.assertNotIn("index", rows["projects"][0])
        self.assertFalse((self.repo / ".git/index").exists())
        missing = json.loads(self.invoke("--json", "--project", "missing", code=1))
        self.assertEqual(missing["summary"]["total"], 1)
        self.assertEqual(missing["summary"]["unavailable"], 1)
        self.invoke("--setup", "--project", self.repo, code=2)
        self.invoke("--report", "--once", code=2)

    def test_vm_profiles_are_declarations_without_provider_settings(self):
        doc = manifest(self.repo, version="v1")
        original = doc.read_text()
        baseline = json.loads(self.invoke("--json"))
        self.assertNotIn("vmProfiles", baseline["summary"])
        self.assertNotIn("vmProfiles", baseline["projects"][0])
        doc.write_text(original.removesuffix("end object\n") + """  vm is an object
    "win-build" is an object
      os is "windows"
      image is "private-image-location"
    end object
    linux is an object
      os is "linux"
      tools is an array
        item is "private-tool-selection"
      end array
    end object
  end object
end object
""")
        label = "Declared VM profiles (2)    linux, win-build"
        raw = self.invoke("--json")
        result = json.loads(raw)
        self.assertEqual(result["summary"].pop("vmProfiles"), 2)
        self.assertEqual(result["projects"][0].pop("vmProfiles"), ["linux", "win-build"])
        self.assertEqual(result, baseline)
        for panel in ([], ["--checks"], ["--packages"]):
            text = self.invoke(*panel, "--report")
            self.assertIn(label, text)
            self.assertNotIn("private-", text + raw)
        workspace = Workspace(DJINN, [self.root], [])
        self.assertEqual(workspace.view().splitlines()[2].split("\t")[15], label)
        doc.write_text(original)
        workspace.command("refresh")
        self.assertEqual(len(workspace.view().splitlines()[2].split("\t")), 15)
        self.assertEqual(public_data(workspace.snapshot), baseline)
        self.assertFalse((self.repo / ".execute").exists())

    def test_controller_uses_original_file_records_and_full_paths(self):
        special = "part\n2\tfile"
        (self.repo / special).write_text("other")
        workspace = Workspace(DJINN, [self.root], [])
        lines = workspace.view().split("\n")
        self.assertEqual(len(lines), 16)
        self.assertEqual(len(lines[11].split("\t")), 3)
        changes = workspace.current["changes"]
        workspace.command("file", str(next(i for i, v in enumerate(changes) if v["path"] == special)))
        workspace.command("stage")
        self.assertEqual([c["path"] for c in workspace.current["changes"] if c["staged"]], [special])
        workspace.command("search", "other")
        self.assertIsNone(workspace.current)
        workspace.command("commit", "Should be ignored")
        workspace.command("search", "PROJECT ONE")
        self.assertEqual(workspace.current["staged"], 1)
        workspace.command("filter", "attention")
        self.assertIsNone(workspace.current)
        workspace.command("filter", "changed")
        self.assertEqual(workspace.current["name"], self.repo.name)
        self.assertFalse((self.repo / ".git/refs/heads/main").exists())

    def test_pagination_and_project_identity_survive_refresh(self):
        for i in range(6):
            (self.repo / str(i)).write_text("another")
        workspace = Workspace(DJINN, [self.root], [])
        workspace.command("file", "-")
        self.assertEqual(workspace.file, 6)
        self.assertEqual(workspace.view().split("\n")[12].split("\t")[0], "1")
        original = workspace.current
        rows = [dict(original, root=str(i), name=str(i)) for i in range(10)]
        sample = dict(projects=rows, summary=workspace.snapshot["summary"])
        with patch("home.report", return_value=sample):
            workspace.command("refresh")
            workspace.command("project", "-")
            self.assertEqual(workspace.current["root"], "9")
            workspace.command("project", "0")
            self.assertEqual(workspace.current["root"], "8")
            rows.pop(0)
            workspace.command("refresh")
            self.assertEqual(workspace.current["root"], "8")
            self.assertNotIn("index", public_data(sample)["projects"][0])

    def test_switching_tabs_reuses_one_scan_and_keeps_git_actions_intact(self):
        with patch("home.report", wraps=report) as scans, patch("home.checks", wraps=checks) as results:
            workspace = Workspace(DJINN, [self.root], [])
            base = workspace.current
            self.assertEqual((scans.call_count, results.call_count), (1, 0))
            for _ in range(3):
                workspace.command("panel")
                self.assertIn("checks", workspace.current)
                workspace.command("panel", "projects")
                self.assertIs(workspace.current, base)
                self.assertNotIn("checks", workspace.snapshot["summary"])
                self.assertNotIn("_manifest", base)
            self.assertEqual((scans.call_count, results.call_count), (1, 1))
            workspace.command("stage")
            self.assertEqual(workspace.current["staged"], 1)
            workspace.command("panel")
            self.assertEqual(workspace.current["staged"], 1)
            self.assertEqual((scans.call_count, results.call_count), (2, 2))
            (self.repo / "second").write_text("draft")
            workspace.command("refresh")
            self.assertEqual((scans.call_count, results.call_count), (3, 3))
            workspace.command("panel", "projects")
            self.assertEqual(workspace.current["unstaged"], 1)
            self.assertEqual(scans.call_count, 3)

    def test_cached_selection_cannot_stage_after_external_changes(self):
        workspace = Workspace(DJINN, [self.root], [], panel="checks")
        (self.repo / "another").write_text("draft")
        workspace.command("panel", "projects")
        workspace.command("stage")
        self.assertIn("changed", workspace.notice)
        self.assertEqual(workspace.current["staged"], 0)
        self.assertEqual(workspace.current["unstaged"], 2)

    def test_window_if_installed(self):
        if not (HERE.parent / "build/djinn-home").is_file():
            self.skipTest("run djinn build --home to include the Lambda display smoke test")
        output = self.root / "frame.png"
        self.env.update(SDL_VIDEODRIVER="dummy", ND_CAPTURE_PNG=str(output))
        self.invoke("--once")
        frame = output.read_bytes()
        self.assertTrue(frame.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(int.from_bytes(frame[16:20], "big"), 1280)
        self.assertEqual(int.from_bytes(frame[20:24], "big"), 800)
        self.invoke("--checks", "--once")
        checks = output.read_bytes()
        self.assertEqual(frame[:24], checks[:24])
        self.assertNotEqual(frame, checks)
        self.invoke("--packages", "--once")
        packages = output.read_bytes()
        self.assertEqual(frame[:24], packages[:24])
        self.assertNotIn(packages, (frame, checks))


if __name__ == "__main__":
    unittest.main()
