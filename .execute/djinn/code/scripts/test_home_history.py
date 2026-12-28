# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Offline coverage of run summaries and existing managed CI receipts."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from home_history import history, record


EPOCH = 1798467804000


def sample(stamp=1000, **fields):
    return dict(dict(action="ci", result="passed", revision="a" * 40, clean=True,
                     stamp=EPOCH + stamp, duration=50, code=0, findings=None), **fields)


class HomeHistoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="djinn history ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / "checkout"
        self.root.mkdir()
        self.state = self.home / "state"
        self.folder = self.state / "djinn/home"
        self.receipts = self.root / ".execute/djinn-runtime/audits"
        env = patch.dict(os.environ, HOME=str(self.home), XDG_STATE_HOME=str(self.state))
        clock = patch("home_history.time.time_ns", return_value=(EPOCH + 100000) * 1000000)
        clock.start()
        self.addCleanup(clock.stop)
        env.start()
        self.addCleanup(env.stop)

    def receipt(self, stamp, code, verified=True):
        self.receipts.mkdir(parents=True, exist_ok=True)
        stamp += EPOCH
        path = self.receipts / f"ci-{stamp}.nildata"
        project = 'project is "example"\nversion is "v1-rc.1"\n' if verified else 'project is "unverified"\n'
        path.write_text('schema is "execute.audit.v1"\nevent is "ci"\n' + project +
                        f'exitCode is {code}\nstamp is "{stamp}"\n')
        return path

    def test_empty_read_and_isolation(self):
        self.assertEqual(history(self.root), [])
        self.assertFalse(self.state.exists())
        self.assertTrue(record(self.root, sample()))
        other = self.home / "other"
        other.mkdir()
        self.assertEqual(history(other), [])
        self.assertEqual(history(self.root), [sample()])
        self.assertEqual(list(self.root.iterdir()), [])
        path, = self.folder.iterdir()
        self.assertEqual(stat.S_IMODE(self.folder.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertNotIn("checkout", path.name + path.read_text())

    def test_fallback_and_project_local_refusal(self):
        os.environ["XDG_STATE_HOME"] = str(self.root / "state")
        self.assertFalse(record(self.root, sample()))
        self.assertEqual(list(self.root.iterdir()), [])
        self.state.mkdir()
        (self.state / ".git").mkdir()
        os.environ["XDG_STATE_HOME"] = str(self.state / "nested")
        self.assertFalse(record(self.root, sample()))
        self.assertFalse((self.state / "nested").exists())
        os.environ["XDG_STATE_HOME"] = "relative"
        self.assertTrue(record(self.root, sample()))
        self.assertTrue((self.home / ".local/state/djinn/home").is_dir())
        del os.environ["XDG_STATE_HOME"]
        self.assertEqual(history(self.root), [sample()])

    def test_default_state_below_empty_home_marker_only(self):
        del os.environ["XDG_STATE_HOME"]
        marker = self.home / ".git"
        marker.mkdir()
        self.assertTrue(record(self.root, sample()))
        self.assertEqual(history(self.root), [sample()])
        (marker / "HEAD").write_text("ref: refs/heads/main\n")
        self.assertFalse(record(self.root, sample(2)))
        self.assertEqual(history(self.root), [])
        (marker / "HEAD").unlink()
        marker.rmdir()
        marker.symlink_to(self.root)
        self.assertFalse(record(self.root, sample(3)))
        self.assertEqual(history(self.root), [])

    def test_concurrent_writers_and_history_limit(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertTrue(all(pool.map(lambda i: record(self.root, sample(i)), range(20))))
        self.assertEqual(history(self.root), [sample(i) for i in reversed(range(20))])
        self.assertTrue(record(self.root, sample(21, action="check", revision="b" * 64)))
        self.receipt(20, 1, verified=False)
        self.assertEqual([r["stamp"] - EPOCH for r in history(self.root)], list(range(21, 1, -1)))
        path, = self.folder.iterdir()
        self.assertEqual(len(json.loads(path.read_bytes())), 20)

    def test_legacy_ci_is_historical_and_not_counted_twice(self):
        self.receipt(333, 17, verified=False)
        self.receipt(952, 0)
        self.receipt(999, 0)
        self.receipt(1200, 0)
        self.assertTrue(record(self.root, sample()))
        events = history(self.root)
        self.assertEqual([row["stamp"] - EPOCH for row in events], [1200, 1000, 952, 333])
        self.assertEqual(events[1], sample())
        self.assertEqual(events[-1], sample(333, result="failed", code=17, revision="",
                                            clean=False, duration=None))
        self.assertEqual(history(self.root), events)

    def test_legacy_refuses_unexpected_fields_and_links(self):
        self.receipt(1, 1)
        self.receipt(1 - EPOCH, 0)
        self.receipt(100001, 0)
        self.receipt(253402300799999 - EPOCH, 0)
        self.receipt(2, 5).rename(self.receipts / "ci-3.nildata")
        self.receipt(4, 256)
        self.receipt(5, 0).write_text("unreadable result")
        path = self.receipt(6, 0)
        path.write_text(path.read_text() + 'extra is "not for the report"\n')
        original = self.receipt(7, 0).rename(self.home / "outside")
        (self.receipts / f"ci-{EPOCH + 7}.nildata").symlink_to(original)
        os.mkfifo(self.receipts / f"ci-{EPOCH + 8}.nildata")
        self.assertEqual([row["stamp"] - EPOCH for row in history(self.root)], [1])
        moved = self.receipts.rename(self.home / "moved")
        self.receipts.symlink_to(moved)
        self.assertEqual(history(self.root), [])

    def test_malformed_events_rejected_on_write_and_read(self):
        self.assertTrue(record(self.root, sample(action="audit", result="failed", code=1, findings=2)))
        path, = self.folder.iterdir()
        for invalid in (sample(command="hidden"), sample(action="run"), sample(revision="hidden"),
                        sample(clean=1), dict(sample(), stamp=False), sample(code=256), sample(code=True),
                        sample(duration=-1), sample(findings=True), sample(result="ok"), {},
                        sample(code=1), sample(result="failed"), sample(revision=""),
                        sample(action="audit", findings=1), sample(action="audit", findings=False),
                        sample(action="audit", findings=None), sample(action="ci", findings=0)):
            with self.subTest(event=invalid):
                self.assertFalse(record(self.root, invalid))
                path.write_text(json.dumps([invalid]))
                self.assertEqual(history(self.root), [])
        for bogus in ("[", "[]" * 5000, '[{"action":"ci","action":"build"}]'):
            path.write_text(bogus)
            self.assertEqual(history(self.root), [])
            self.assertFalse(record(self.root, sample()))
            self.assertEqual(path.read_text(), bogus)

    def test_private_history_refuses_links_and_open_permissions(self):
        outside = self.home / "outside"
        outside.mkdir()
        self.state.symlink_to(outside)
        self.assertFalse(record(self.root, sample()))
        self.assertEqual(list(outside.iterdir()), [])
        self.state.unlink()
        self.assertTrue(record(self.root, sample()))
        path, = self.folder.iterdir()
        self.folder.chmod(0o755)
        self.assertEqual(history(self.root), [])
        self.folder.chmod(0o700)
        path.chmod(0o644)
        self.assertEqual(history(self.root), [])
        path.chmod(0o600)
        original = path.rename(outside / "data")
        path.symlink_to(original)
        self.assertFalse(record(self.root, sample(999)))
        self.assertEqual(history(self.root), [])
        self.assertEqual(json.loads(original.read_bytes()), [sample()])

    def test_invalid_or_unavailable_state_home_does_not_break_actions(self):
        os.environ["XDG_STATE_HOME"] = str(self.state / ".." / "elsewhere")
        self.assertFalse(record(self.root, sample()))
        self.assertEqual(history(self.root), [])
        del os.environ["XDG_STATE_HOME"]
        with patch("home_history.Path.home", side_effect=RuntimeError("home unavailable")):
            self.assertFalse(record(self.root, sample()))
            self.assertEqual(history(self.root), [])
        for home in ("relative", ""):
            os.environ["HOME"] = home
            self.assertFalse(record(self.root, sample()))
            self.assertEqual(history(self.root), [])

    def test_admissible_audit_results(self):
        runs = [sample(3, action="audit", findings=0),
                sample(2, action="audit", result="failed", code=1, findings=2),
                sample(1, action="audit", result="incomplete", code=1, findings=None)]
        for event in runs:
            self.assertTrue(record(self.root, event))
        self.assertEqual(history(self.root), runs)

    def test_failed_atomic_replace_keeps_previous_result(self):
        self.assertTrue(record(self.root, sample()))
        with patch("home_history.os.replace", side_effect=OSError()):
            self.assertFalse(record(self.root, sample(1200, action="build")))
        self.assertEqual(history(self.root), [sample()])
        self.assertEqual(len(list(self.folder.iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
