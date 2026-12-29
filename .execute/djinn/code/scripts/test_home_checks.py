# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""End-to-end Home reports and explicit actions using disposable local projects."""

import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
DJINN = HERE.parents[2] / "djinn.an"
sys.path.append(str(HERE))
from home import Workspace
from home_history import history, record
from test_projects import manifest


class HomeChecksTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="home checks ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.work = self.home / "workspace"
        self.repo = self.work / "app one"
        self.calls = self.home / "calls"
        self.state = self.home / "state"
        env = dict(HOME=temp.name, PATH=os.defpath, XDG_STATE_HOME=str(self.state),
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="",
                   GIT_CEILING_DIRECTORIES=temp.name, GIT_TERMINAL_PROMPT="0")
        isolated = patch.dict(os.environ, env, clear=True)
        isolated.start()
        self.addCleanup(isolated.stop)
        self.init(self.repo)
        self.version = self.repo / "VERSION"
        self.version.write_text("1.0.0\n")
        self.document = manifest(self.repo, version="v1.0.0", versionFile="VERSION",
                                 command=["python3", "build task.py"])
        (self.repo / "build task.py").write_text(
            "import os, pathlib, sys\n"
            "with (pathlib.Path.home() / 'calls').open('a') as trace:\n"
            "    print(pathlib.Path.cwd(), file=trace)\n"
            "print('private build stdout')\n"
            "print('private build stderr', file=sys.stderr)\n"
            "sys.exit(int(os.environ.get('FIXTURE_EXIT', '0')))\n"
        )
        self.commit()

    def git(self, *args, root=None):
        return subprocess.check_output(
            [HERE / "vcs-git.sh", "-C", root or self.repo, "-c", "user.name=Local",
             "-c", "user.email=fixture@example.invalid", *args],
            timeout=15, stderr=subprocess.PIPE, text=True,
        ).strip()

    def init(self, root):
        root.mkdir(parents=True)
        self.git("init", "-q", "--template=", "--initial-branch=main", root=root)

    def commit(self):
        self.git("add", "--", ".")
        self.git("commit", "-qm", "Local fixture")

    def invoke(self, *args, code=0):
        result = subprocess.run([DJINN, "home", *args], cwd=self.home, timeout=45,
                                capture_output=True, text=True)
        output = result.stdout + result.stderr
        if hasattr(self, "canary"):
            self.assertFalse(self.canary in output, "raw index data escaped into Home output")
        self.assertNotIn("private build", output)
        self.assertNotIn("Traceback", output)
        self.assertEqual(result.returncode, code, output[:400])
        return output

    def snapshot(self):
        raw = self.invoke("--project", self.repo, "--checks", "--json")
        data = json.loads(raw)
        self.assertEqual(data["schema"], "djinn.home.checks.v1")
        row, = data["projects"]
        self.assertNotIn("index", row)
        self.assertNotIn("_manifest", raw)
        return data["summary"]["checks"], row["checks"]

    def action(self, action, code=0):
        return self.invoke("--run", action, "--project", self.repo, code=code)

    def test_explicit_actions_record_only_summaries_at_clean_head(self):
        self.git("tag", "v1.0.0")
        counts, info = self.snapshot()
        self.assertEqual(counts["tagged"], 1)
        self.assertEqual(info["actions"], ["check", "build", "audit"])
        self.assertEqual(info["history"], [])
        self.assertFalse(self.state.exists())
        self.assertIn("passed", self.action("check"))
        self.assertFalse(self.calls.exists())
        self.assertIn("passed", self.action("build"))
        self.assertIn("Findings in index: 0", self.action("audit"))
        self.assertEqual(self.calls.read_text().splitlines(), [str(self.repo)])
        counts, info = self.snapshot()
        self.assertEqual([counts[k] for k in ("check", "build", "audit", "ci")], [1, 1, 1, 0])
        self.assertEqual([e["action"] for e in info["history"]], ["audit", "build", "check"])
        self.assertTrue(all(e["scope"] == "current" for e in info["history"]))
        text = self.invoke("--checks", "--report", "--project", self.repo)
        self.assertIn("RECENT RUNS (UTC)", text)
        self.assertIn("0 found", text)
        self.assertIn("v1.0.0", text)
        self.assertNotIn("private build", next(self.state.rglob("*.json")).read_text())

    def test_runs_require_one_exact_checkout_and_an_available_action(self):
        child = self.repo / "src"
        child.mkdir()
        for selection in ([], ["--workspace", self.work], ["--project", child],
                          ["--project", self.repo, "--project", self.repo],
                          ["--project", self.repo, "--checks"],
                          ["--project", self.repo, "--workspace", self.work]):
            self.invoke("--run", "build", *selection, code=2)
        self.assertIn("unavailable", self.action("ci", code=1))
        manifest(self.repo)
        self.assertEqual(self.snapshot()[1]["actions"], ["check", "audit"])
        self.assertIn("unavailable", self.action("build", code=1))
        self.document.unlink()
        self.assertEqual(self.snapshot()[1]["actions"], ["audit"])
        self.assertIn("unavailable", self.action("check", code=1))
        self.assertFalse(self.calls.exists())
        self.assertFalse(self.state.exists())

    def test_failed_clean_run_dirty_run_and_changed_revision_are_distinct(self):
        os.environ["FIXTURE_EXIT"] = "23"
        self.assertIn("exit 23", self.action("build", code=23))
        counts, info = self.snapshot()
        self.assertEqual((counts["failed"], info["latest"]["build"]), (1, "failed"))
        change = self.repo / "draft"
        change.write_text("work in progress")
        counts, info = self.snapshot()
        self.assertEqual((counts["failed"], info["latest"]["build"]), (0, "working"))
        self.action("check")
        change.unlink()
        self.assertEqual(self.snapshot()[1]["latest"]["check"], "working")
        self.git("commit", "--allow-empty", "-qm", "New revision")
        counts, info = self.snapshot()
        self.assertEqual((counts["failed"], counts["check"]), (0, 0))
        self.assertEqual([e["scope"] for e in info["history"]], ["stale", "stale"])

    def test_index_findings_withhold_content_and_ignore_clean_worktree_replacement(self):
        # Only a generated scanner canary enters this temporary index.
        self.canary = secrets.token_hex(18)
        sample = self.repo / "draft"
        sample.write_text("gh" + "p_" + self.canary + "\n")
        self.git("add", "--", sample.name)
        sample.write_text("local replacement\n")
        self.assertIn("Findings in index: 1", self.action("audit", code=1))
        counts, info = self.snapshot()
        event, = info["history"]
        self.assertEqual((event["result"], event["findings"]), ("failed", 1))
        self.assertEqual((event["scope"], counts["findings"]), ("working", 0))
        self.assertEqual((counts["workingFindings"], counts["workingAlerts"]), (1, 1))
        self.assertTrue(info["workingAlert"] and info["attention"])
        report = self.invoke("--checks", "--report", "--project", self.repo)
        self.assertIn("1 found", report)
        stored = next(self.state.rglob("*.json")).read_text()
        self.assertFalse(self.canary in stored, "raw index data escaped into Home history")

    def test_scan_errors_are_not_counted_as_credential_findings(self):
        for name in ("first-link", "second-link"):
            (self.repo / name).symlink_to("VERSION")
        self.commit()
        message = self.action("audit", code=1)
        self.assertIn("incomplete", message)
        self.assertIn("Findings in index: 0", message)
        counts, info = self.snapshot()
        self.assertEqual((counts["failed"], counts["findings"], counts["audit"]), (1, 0, 0))
        self.assertEqual(info["latest"]["audit"], "incomplete")
        self.assertNotIn("first-link", message + json.dumps(info))

    def test_changed_selection_or_version_refuses_build_before_execution(self):
        workspace = Workspace(DJINN, [], [self.repo], panel="checks")
        self.version.write_text("1.0.1\n")
        workspace.command("build")
        self.assertIn("changed", workspace.notice)
        counts, info = self.snapshot()
        self.assertEqual((counts["versionIssues"], info["release"]["state"]), (1, "mismatch"))
        self.assertEqual(info["actions"], ["audit"])
        workspace.command("filter", "attention")
        self.assertEqual(workspace.current["root"], str(self.repo))
        self.assertIn("unavailable", self.action("build", code=1))
        self.assertFalse(self.calls.exists())
        self.assertEqual(history(self.repo), [])

    def test_modified_recipe_changed_again_before_confirmation(self):
        self.document.write_text(self.document.read_text() + "\n")
        workspace = Workspace(DJINN, [], [self.repo], panel="checks")
        self.document.write_text(self.document.read_text().replace("build task.py", "another.py"))
        workspace.command("build")
        self.assertIn("manifest changed", workspace.notice)
        self.assertFalse(self.calls.exists())
        self.assertEqual(history(self.repo), [])

    def test_shared_cmake_unit_cannot_certify_parent_build(self):
        manifest(self.repo, version="v1.0.0", driver="cmake-unit")
        self.commit()
        event = dict(action="ci", result="passed", code=0, revision=self.git("rev-parse", "HEAD"),
                     clean=True, stamp=1700000000000, duration=90, findings=None)
        self.assertTrue(record(self.repo, event))
        counts, info = self.snapshot()
        self.assertEqual(info["actions"], ["audit"])
        self.assertEqual((counts["ci"], info["latest"]["ci"]), (0, "unverified"))
        self.assertIn("unavailable", self.action("ci", code=1))

    def test_project_paging_and_panel_switch_preserve_selection(self):
        for i in range(8):
            self.init(self.work / f"unit-{i}")
        workspace = Workspace(DJINN, [self.work], [], panel="checks")
        workspace.command("project", "-")
        page = workspace.view().splitlines()
        self.assertEqual(page[0].split("\t")[3:5], ["9", "9"])
        self.assertEqual(page[3].split("\t")[1:3], ["unit-7", "unmanaged"])
        self.assertEqual(page[4:11], ["-"] * 7)
        workspace.command("panel", "projects")
        self.assertEqual(workspace.current["name"], "unit-7")
        workspace.command("project", "+")
        self.assertEqual(workspace.current["root"], str(self.repo))

    def test_checks_panel_controls_and_history_paging(self):
        revision = self.git("rev-parse", "HEAD")
        for i in range(6):
            event = dict(action="build", result="failed", code=i + 1, revision=revision,
                         clean=True, stamp=1700000000000 + i, duration=90, findings=None)
            self.assertTrue(record(self.repo, event))
        workspace = Workspace(DJINN, [self.work], [])
        workspace.command("build")
        self.assertFalse(self.calls.exists())
        workspace.command("panel")
        workspace.command("filter", "failed")
        page = workspace.view().splitlines()
        self.assertEqual(len(page), 16)
        self.assertEqual(page[0].split("\t")[-1], "checks")
        self.assertEqual(page[2].split("\t")[9:11], ["1", "6"])
        self.assertIn("exit 6", page[11])
        workspace.command("history", "+")
        page = workspace.view().splitlines()
        self.assertIn("exit 1", page[11])
        self.assertEqual(page[12:], ["-"] * 4)
        workspace.command("history", "-")
        self.assertIn("exit 6", workspace.view().splitlines()[11])
        workspace.command("build")
        self.assertIn("passed", workspace.notice)
        self.assertIsNone(workspace.current)
        self.assertEqual(self.calls.read_text().splitlines(), [str(self.repo)])
        workspace.command("panel", "projects")
        self.assertEqual(workspace.current["root"], str(self.repo))
        self.assertNotIn("checks", workspace.current)
        self.assertEqual(workspace.view().splitlines()[0].split("\t")[-1], "projects")


if __name__ == "__main__":
    unittest.main()
