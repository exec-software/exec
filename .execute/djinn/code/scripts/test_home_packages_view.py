# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Exercise the Packages view and launcher on disposable Git checkouts."""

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
LAUNCHER = HERE.parents[3] / "djinn"
sys.path.append(str(HERE))
from home import Workspace
from test_projects import manifest


class PackagesViewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="Home packages ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.work = self.home / "workspace"
        env = dict(HOME=temp.name, PATH=os.defpath, XDG_STATE_HOME=str(self.home / "state"),
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="",
                   GIT_CEILING_DIRECTORIES=temp.name, GIT_TERMINAL_PROMPT="0")
        isolated = patch.dict(os.environ, env, clear=True)
        isolated.start()
        self.addCleanup(isolated.stop)
        self.repo = self.checkout("app one")
        self.out = self.repo / ".execute/djinn-void/packages"
        self.stage = self.out / "sample-app-v1-rc.1"
        self.archive = self.out / (self.stage.name + ".tar.gz")

    def git(self, root, *args):
        return subprocess.check_output(
            [HERE / "vcs-git.sh", "-C", root, "-c", "user.name=Local",
             "-c", "user.email=fixture@example.invalid", *args],
            timeout=15, stderr=subprocess.PIPE, text=True,
        ).strip()

    def checkout(self, name):
        root = self.work / name
        (root / "src").mkdir(parents=True)
        self.git(root, "init", "-q", "--template=", "--initial-branch=main")
        (root / ".gitignore").write_text("/.execute/djinn-void/\n")
        (root / "src/example").write_text("fixture source text\n")
        (root / "build.py").write_text(
            "from pathlib import Path\n(Path.home() / 'ran-build').touch()\n"
        )
        manifest(root, packageFiles=["src"], command=["python3", "build.py"])
        self.git(root, "add", "--", ".")
        self.git(root, "commit", "-qm", "Local fixture")
        return root

    def invoke(self, *args, code=0):
        result = subprocess.run([LAUNCHER, "home", *args], cwd=self.home, timeout=45,
                                stdin=subprocess.DEVNULL, capture_output=True, text=True)
        output = result.stdout + result.stderr
        self.assertNotIn("Traceback", output)
        self.assertNotIn("fixture source text", output)
        self.assertNotIn("djinn package: ", output)
        self.assertEqual(result.returncode, code, output[:400])
        return output

    def snapshot(self):
        data = json.loads(self.invoke("--packages", "--workspace", self.work, "--json"))
        self.assertEqual(data["schema"], "djinn.home.packages.v1")
        totals = data["summary"]["packages"]
        self.assertTrue({"total", "source", "install", "present", "missing", "partial", "unsafe",
                         "unsupported", "unavailable", "attention", "canPackage", "bytes"} <= totals.keys())
        for row in data["projects"]:
            self.assertFalse({"index", "_manifest", "_output", "checks"} & row.keys())
            self.assertTrue({"state", "declaration", "kind", "name", "version", "driver", "inputs",
                             "bytes", "stage", "archive", "stageExists", "archiveExists",
                             "tagged", "canPackage", "attention"} <= row["package"].keys())
        return totals, [row["package"] for row in data["projects"]]

    def test_reports_are_read_only_and_explicit_action_targets_one_root(self):
        other = self.checkout("app two")
        self.git(self.repo, "tag", "v1-rc.1")
        counts, (first, second) = self.snapshot()
        self.assertEqual([counts[k] for k in ("total", "source", "missing", "canPackage")], [2] * 4)
        self.assertEqual((first["kind"], first["name"], first["version"], first["inputs"]),
                         ("source", "sample-app", "v1-rc.1", 1))
        self.assertEqual((first["declaration"], first["tagged"], second["tagged"]),
                         ("matched", True, False))
        self.assertIsNone(first["bytes"])
        report = self.invoke("--packages", "--project", self.repo, "--report")
        self.assertIn("v1-rc.1", report)
        self.assertIn("missing", report.lower())
        self.assertFalse((self.repo / ".execute").exists())
        output = self.invoke("--run", "package", "--project", self.repo)
        self.assertNotIn(str(self.archive), output)
        counts, (first, second) = self.snapshot()
        self.assertEqual((first["state"], second["state"]), ("present", "missing"))
        self.assertTrue(first["stageExists"] and first["archiveExists"])
        self.assertEqual(self.repo / first["stage"], self.stage)
        self.assertEqual(self.repo / first["archive"], self.archive)
        self.assertEqual(first["bytes"], self.archive.stat().st_size)
        self.assertEqual((counts["present"], counts["missing"], counts["bytes"]), (1, 1, first["bytes"]))
        self.assertEqual((self.stage / "src/example").read_text(), "fixture source text\n")
        self.assertFalse((other / ".execute").exists())
        self.assertFalse((self.home / "ran-build").exists())
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")

    def test_selector_and_view_combinations_cannot_dispatch(self):
        project = ["--project", self.repo]
        for args in ([], ["--workspace", self.work], ["--project", self.repo / "src"],
                     project * 2, [*project, "--workspace", self.work], [*project, "--packages"],
                     [*project, "--checks"], [*project, "--json"]):
            with self.subTest(args=args):
                self.invoke("--run", "package", *args, code=2)
        self.invoke("--checks", "--packages", "--report", *project, code=2)
        self.assertFalse((self.repo / ".execute").exists())

    def test_package_failure_withholds_driver_diagnostics(self):
        manifest(self.repo, packageFiles=["absent-input"])
        self.git(self.repo, "commit", "-qam", "Declare absent input")
        output = self.invoke("--run", "package", "--project", self.repo, code=1)
        self.assertNotIn("absent-input", output)
        self.assertNotIn("untracked source package input", output)
        self.assertFalse(self.archive.exists())

    def test_switches_use_cached_projections_and_isolate_actions(self):
        other = self.checkout("app two")
        view = Workspace(DJINN, [self.work], [])
        view.command("project", "+")
        view.command("package")
        view.command("panel")
        self.assertIn("checks", view.current)
        view.command("package")
        view.command("panel")
        package_row = view.current
        self.assertEqual(package_row["root"], str(other))
        self.assertEqual(package_row["package"]["state"], "missing")
        lines = view.view().splitlines()
        self.assertEqual(len(lines), 16)
        self.assertEqual(lines[0].split("\t")[-1], "packages")
        self.assertEqual(lines[2].split("\t")[5:12],
                         ["sample-app", "v1-rc.1", "project", "matched", "source", "missing", "1"])
        self.assertEqual(lines[11].split("\t"), [package_row["package"]["stage"], "0"])
        self.assertEqual(lines[12].split("\t")[:2], [package_row["package"]["archive"], "0"])
        with patch("home.report", side_effect=AssertionError("unexpected workspace scan")):
            for action in ("stage", "unstage", "commit", "sync", "check", "ci", "build", "audit"):
                view.command(action)
            view.command("package", str(self.repo))
            view.command("panel")
            self.assertNotIn("package", view.current)
            self.assertNotIn("_output", view.current)
            view.command("panel", "-")
            self.assertIs(view.current, package_row)
            view.command("panel", "checks")
            self.assertNotIn("package", view.current)
            view.command("panel", "packages")
            self.assertIs(view.current, package_row)
        self.assertFalse((other / ".execute").exists())
        view.command("filter", "missing")
        view.command("package")
        self.assertTrue((other / self.archive.relative_to(self.repo)).is_file())
        self.assertFalse(self.out.exists())
        self.assertEqual(view.filter, "all")
        self.assertEqual(view.current["root"], str(other))
        self.assertEqual(view.current["package"]["state"], "present")
        self.assertFalse((self.home / "ran-build").exists())

    def test_refresh_reveals_partial_output_and_keeps_it_in_attention(self):
        view = Workspace(DJINN, [self.work], [], panel="packages")
        self.stage.mkdir(parents=True)
        view.command("panel", "projects")
        view.command("panel", "packages")
        self.assertEqual(view.current["package"]["state"], "missing")
        view.command("refresh")
        view.command("filter", "attention")
        self.assertEqual(view.current["package"]["state"], "partial")
        view.command("filter", "missing")
        self.assertIsNone(view.current)
        self.assertEqual(view.view().splitlines()[11:13], ["-", "-"])
        view.command("package")
        self.assertFalse(self.archive.exists())


if __name__ == "__main__":
    unittest.main()
