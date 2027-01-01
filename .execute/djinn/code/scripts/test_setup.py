# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Exercise bootstrap in disposable checkouts, never in the caller's Git repository."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[4]
STARTER = REPO / "djinn.execute.nildata"


class SetupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn setup ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.command("git", "init", "--quiet", "--template=")
        self.setup = self.root / "setup.sh"
        shutil.copy(REPO / "setup.sh", self.setup)
        self.starter = self.root / STARTER.name
        self.canon = self.root / "djinn.sample-app.nildata"
        self.hook = self.root / ".git/hooks/pre-commit"
        self.hook.parent.mkdir(exist_ok=True)
        for area in (
            "void", "templates", "licensing", "api", "archive", "hoard",
            "runtime/audits", "runtime/logs", "runtime/warehouse",
        ):
            (self.root / ".execute" / f"djinn-{area}").mkdir(parents=True)
        self.scripts = self.root / ".execute/djinn/code/scripts"
        self.scripts.mkdir(parents=True)
        for name in ("vcs-git.sh", "vcs_objects.py"):
            shutil.copy(Path(__file__).with_name(name), self.scripts)
        self.tool = self.root / ".execute/djinn.an"
        self.tool.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit 17\n', encoding="utf-8")
        self.tool.chmod(0o755)

    def command(self, *args, expected=0):
        result = subprocess.run(
            args, cwd=self.root, env=self.env, text=True, capture_output=True, timeout=30,
        )
        self.assertEqual(result.returncode, expected, result)
        return result.stdout + result.stderr

    def bootstrap(self, *args, expected=0):
        return self.command(self.setup, "--without-forge", *args, expected=expected)

    def forge_fixture(self):
        installer = self.scripts / "install-forge.py"
        installer.write_text("""
from pathlib import Path
import json, sys
assert sys.flags.isolated and sys.dont_write_bytecode
Path(__file__).with_name("arguments.json").write_text(json.dumps(sys.argv[1:]))
""")
        self.tool.write_text("""#!/bin/sh
set -eu
test "$*" = "vcs --backend forge init"
test -d "$HOME"
case "$HOME" in "$PWD/.execute/djinn-void/forge-home."*) ;; *) exit 2 ;; esac
test ! -e .exec
mkdir -p .exec/refs
printf 'ref: heads/main\\n' > .exec/refs/HEAD
""")
        return self.scripts / "arguments.json", self.root / ".exec/refs/HEAD"

    def test_default_installs_and_initializes_once_with_private_home(self):
        arguments, head = self.forge_fixture()
        self.command(self.setup)
        self.assertEqual(json.loads(arguments.read_text()), [])
        self.assertEqual(head.read_bytes(), b"ref: heads/main\n")
        original = head.stat().st_ino
        self.tool.write_text("#!/bin/sh\nexit 19\n")
        # A second install may verify the binary but must never run init.
        mirror = str(self.root / "local mirror")
        self.command(self.setup, "--offline", "--forge-source", mirror)
        self.assertEqual(json.loads(arguments.read_text()), ["--source", mirror, "--offline"])
        self.assertEqual(head.stat().st_ino, original)
        self.assertEqual(list((self.root / ".execute/djinn-void").iterdir()), [])

    def test_forge_bypass_and_failure_do_not_initialize(self):
        arguments, head = self.forge_fixture()
        self.bootstrap()
        self.assertFalse(arguments.exists())
        self.assertFalse(head.parent.parent.exists())
        self.command(self.setup, "--forge-source", expected=2)
        self.command(self.setup, "--forge-source=", expected=2)
        self.bootstrap("--forge-source", "mirror", expected=2)
        (self.scripts / "install-forge.py").write_text("raise SystemExit(1)")
        self.command(self.setup, "--install-hook", expected=1)
        self.assertFalse(head.parent.parent.exists())
        self.assertFalse(self.hook.exists())

    def test_existing_forge_state_is_never_reset(self):
        arguments, head = self.forge_fixture()
        head.parent.mkdir(parents=True)
        self.command(self.setup, expected=1)
        for content in (b"ref: heads/topic\n", b"ref: heads/main", b"ref: heads/main\n\n"):
            head.write_bytes(content)
            self.command(self.setup, expected=1)
            self.assertEqual(head.read_bytes(), content)
        head.unlink()
        target = self.root / "elsewhere"
        target.write_bytes(b"ref: heads/main\n")
        head.symlink_to(target)
        self.command(self.setup, expected=1)
        self.assertTrue(head.is_symlink())
        self.assertFalse(arguments.exists())

    def check_canon(self):
        self.assertEqual(list(self.root.glob("djinn.*.nildata")), [self.canon])
        expected = STARTER.read_text().replace('name is "execute"', 'name is "sample-app"')
        self.assertEqual(self.canon.read_text(), expected)
        self.assertIn('  version is "v1"', self.canon.read_text().splitlines())
        self.assertFalse(self.hook.exists())

    def test_rolling_build_numbers_in_starter_and_hoard(self):
        version = (REPO / "version").read_text().removesuffix("\n")
        self.assertRegex(version, r"^v[1-9][0-9]*$")
        self.assertIn(f'  version is "{version}"', STARTER.read_text().splitlines())
        hoard = REPO / ".execute/djinn-hoard"
        for guide in ("agents.md", "bootstrap.md", "charter.md", "layout.md", "versioning.md"):
            with self.subTest(guide=guide):
                text = (hoard / guide).read_text()
                self.assertEqual(text, (REPO / "docs" / guide).read_text())
                for label in re.findall(r'(?<![\w.])v[0-9]+(?:[.][0-9]+)*(?:[-+][a-zA-Z0-9.-]+)?', text):
                    self.assertRegex(label, r"^v[1-9][0-9]*$")
        for build in range(1, 7):
            self.assertIn(f"`v{build}`", (hoard / "versioning.md").read_text())

    def test_first_run_renames_only_the_original_starter(self):
        shutil.copy(STARTER, self.starter)
        self.bootstrap("--name", "sample-app")
        self.check_canon()
        edited = self.canon.read_text().replace("sweepMinutes is 30", "sweepMinutes is 15")
        self.canon.write_text(edited)
        self.bootstrap("--name=sample-app")
        self.assertEqual(self.canon.read_text(), edited)

    def test_new_canon_uses_the_starter_audit_policy(self):
        self.bootstrap("--name=sample-app")
        self.check_canon()
        self.command(REPO / ".execute/djinn.an", "audit")
        manifest = self.root / ".execute/djinn-runtime/audits/integrity-manifest.nildata"
        self.assertTrue(manifest.is_file(), "Djinn did not load the integrity detector")

    def test_customized_and_ambiguous_projects_are_preserved(self):
        edited = STARTER.read_text().replace("sweepMinutes is 30", "sweepMinutes is 5")
        self.starter.write_text(edited)
        self.bootstrap("--name=sample-app", expected=1)
        self.assertFalse(self.canon.exists())
        self.assertEqual(self.starter.read_text(), edited)
        self.canon.write_text("already here")
        self.bootstrap("--name=sample-app", expected=1)
        self.assertEqual(self.starter.read_text(), edited)
        self.assertEqual(self.canon.read_text(), "already here")

    def test_invalid_name(self):
        for args in (("--name",), ("--name=",), ("--name", "../outside"), ("--name", 'bad"')):
            self.bootstrap(*args, expected=2)
        self.assertEqual(list(self.root.glob("djinn.*.nildata")), [])

    def test_opt_in_hook_runs_staged_gate_and_propagates_failure(self):
        self.bootstrap()
        self.assertFalse(self.hook.exists())
        self.bootstrap("--install-hook")
        inode = self.hook.stat().st_ino
        self.bootstrap("--install-hook")
        self.assertEqual(self.hook.stat().st_ino, inode)
        self.assertEqual(self.command(self.hook, expected=17), "audit\n--staged\n")
        self.assertEqual(self.command("git", "hook", "run", "pre-commit", expected=17),
                         "audit\n--staged\n")

    def test_hook_uses_local_snapshot_until_explicit_refresh(self):
        self.bootstrap("--install-hook")
        self.tool.write_text("#!/bin/sh\nexit 19\n")
        self.command("git", "hook", "run", "pre-commit", expected=17)
        self.bootstrap("--install-hook")
        self.command("git", "hook", "run", "pre-commit", expected=19)
        self.tool.unlink()
        self.command("git", "hook", "run", "pre-commit", expected=19)

    def test_hook_requires_the_reviewed_snapshot(self):
        self.bootstrap("--install-hook")
        snapshot, = (p for p in self.hook.parent.glob("djinn-audit-*") if p.suffix != ".py")
        snapshot.chmod(0o700)
        snapshot.write_text("#!/bin/sh\nexit 19\n")
        self.assertIn("missing or changed", self.command(self.hook, expected=1))
        self.bootstrap("--install-hook", expected=1)
        self.assertTrue(snapshot.read_text().endswith("exit 19\n"))
        snapshot.unlink()
        self.command(self.hook, expected=1)
        self.bootstrap("--install-hook")
        self.command(self.hook, expected=17)

    def test_hook_independently_pins_and_refreshes_the_object_reader(self):
        self.bootstrap("--install-hook")
        old, = self.hook.parent.glob("djinn-audit-*.objects.py")
        source = self.scripts / "vcs_objects.py"
        self.assertEqual(old.read_bytes(), source.read_bytes())
        source.write_text("# reviewed new reader\n")
        self.command(self.hook, expected=17)
        self.bootstrap("--install-hook")
        new, = (p for p in self.hook.parent.glob("djinn-audit-*.objects.py") if p != old)
        self.assertEqual(new.read_bytes(), source.read_bytes())
        self.assertNotEqual(new.read_bytes(), old.read_bytes())
        new.chmod(0o600)
        new.write_text("# modified after installation\n")
        self.assertIn("reader missing or changed", self.command(self.hook, expected=1))
        self.bootstrap("--install-hook", expected=1)
        new.unlink()
        self.command(self.hook, expected=1)
        self.bootstrap("--install-hook")
        self.command(self.hook, expected=17)

    def test_exact_bundle_only_hook_upgrade_and_custom_hook_refusal(self):
        old = r'''#!/bin/sh
# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
digest=PLACEHOLDER
scanner="$(dirname -- "$0")/djinn-audit-$digest"
if [ -L "$scanner" ] || [ ! -f "$scanner" ] || [ ! -x "$scanner" ] ||
        ! actual="$(sha256sum < "$scanner")" || [ "${actual%% *}" != "$digest" ]; then
    printf '%s\n' 'Djinn scanner missing or changed. Reinstall the hook from a reviewed kit.' >&2
    exit 1
fi
exec "$scanner" audit --staged
'''.replace("PLACEHOLDER", "a" * 64)
        custom = old + "# my extra check\n"
        self.hook.write_text(custom)
        self.hook.chmod(0o700)
        self.bootstrap("--install-hook", expected=1)
        self.assertEqual(self.hook.read_text(), custom)
        self.hook.write_text(old)
        self.bootstrap("--install-hook")
        self.assertIn("objects_digest=", self.hook.read_text())
        self.command(self.hook, expected=17)

    def test_only_the_previous_stock_hook_is_upgraded(self):
        self.hook.write_text("#!/bin/sh\n# Copyright (C) MMVIII - MMXXVI Execute Software.  "
                             "All rights reserved.\nexec ./.execute/djinn.an audit --staged\n")
        self.hook.chmod(0o700)
        self.bootstrap("--install-hook")
        self.assertIn("digest=", self.hook.read_text())
        self.tool.unlink()
        self.command(self.hook, expected=17)

    def test_bootstrap_keeps_writes_inside_ordinary_directories(self):
        destination = self.root / "unrelated"
        destination.mkdir()
        audit = self.root / ".execute/djinn-runtime/audits"
        audit.rmdir()
        audit.symlink_to(destination, target_is_directory=True)
        self.bootstrap(expected=1)
        self.assertEqual(list(destination.iterdir()), [])
        audit.unlink()
        audit.mkdir()
        (self.root / "docs").mkdir()
        doc = self.root / "docs/guide.md"
        other = destination / "other"
        other.write_text("unchanged")
        (self.root / ".execute/djinn-hoard/guide.md").write_text("new")
        doc.symlink_to(other)
        self.bootstrap(expected=1)
        self.assertEqual(other.read_text(), "unchanged")
        doc.unlink()
        os.link(other, doc)
        self.bootstrap()
        self.assertEqual(other.read_text(), "unchanged")
        self.assertEqual(doc.read_text(), "new")

    def test_hook_refuses_existing_file_and_symlink(self):
        self.hook.write_text("custom hook")
        self.bootstrap("--install-hook", expected=1)
        self.assertEqual(self.hook.read_text(), "custom hook")
        self.hook.unlink()
        target = self.root / "missing"
        self.hook.symlink_to(target)
        self.bootstrap("--install-hook", expected=1)
        self.assertTrue(self.hook.is_symlink())
        self.assertFalse(target.exists())

    def test_custom_hook_location_is_respected(self):
        custom = self.root / "other hooks"
        custom.mkdir()
        self.command("git", "config", "core.hooksPath", str(custom))
        self.bootstrap("--install-hook", expected=1)
        self.assertFalse(self.hook.exists())
        self.assertEqual(list(custom.iterdir()), [])
        self.assertEqual(self.command("git", "config", "--get", "core.hooksPath").strip(),
                         str(custom))

    def test_launcher_preserves_caller_directory_arguments_and_status(self):
        launcher = self.root / "djinn"
        shutil.copy(REPO / "djinn", launcher)
        caller = self.root / "project with spaces"
        caller.mkdir()
        self.tool.write_text('#!/bin/sh\npwd\nprintf "%s\\n" "$@"\nexit 17\n')
        result = subprocess.run([launcher, "run", "--", "--project", "two words", ""],
                                cwd=caller, env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 17)
        self.assertEqual(result.stdout.splitlines(), [str(caller), "run", "--", "--project", "two words", ""])
        self.tool.unlink()
        self.assertIn("missing or unusable", self.command(launcher, "build", expected=1))

    def test_git_only_setup_requires_the_bundle_before_renaming(self):
        self.tool.unlink()
        output = self.bootstrap("--name", "sample-app", expected=1)
        self.assertIn("restore .execute/djinn.an", output)
        self.assertFalse(self.canon.exists())
        self.assertNotIn("runtime layout ready", output)

    def test_hook_requires_executable_and_local_worktree(self):
        self.tool.chmod(0o644)
        self.bootstrap("--install-hook", expected=1)
        self.assertFalse(self.hook.exists())
        self.tool.chmod(0o755)
        nested = self.root / "child"
        nested.mkdir()
        shutil.copy(self.setup, nested)
        shutil.copytree(self.root / ".execute", nested / ".execute")
        self.command(nested / "setup.sh", "--without-forge", "--install-hook", expected=1)
        self.assertFalse(self.hook.exists())


if __name__ == "__main__":
    unittest.main()
