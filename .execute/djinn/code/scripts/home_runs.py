# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Measure one real Djinn invocation. Never store child output in local history."""

import os
from pathlib import Path
import re
import signal
import subprocess
import time

from home_history import record
from vcs_git import Git, Refused, git_env


ACTIONS = ("check", "build", "ci", "audit")


def _snapshot(tool, root):
    """A status probe is best effort. It cannot prevent an ordinary CLI build."""
    try:
        git = Git(root, tool, discover=False)
        git.env.update(GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_OPTIONAL_LOCKS="0",
                       GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.fsmonitor", GIT_CONFIG_VALUE_0="false")
        status = git.status()
        return status["revision"] or "", not status["changes"]
    except (OSError, ValueError, RuntimeError, StopIteration, KeyError, Refused, subprocess.SubprocessError):
        return "", False


def _audit(tool, root, env):
    # Accept only the staged gate's own preamble and summary. Drain all output
    # in bounded chunks without persisting file names, examples or diagnostics.
    with subprocess.Popen([tool, "audit", "--staged"], cwd=root, env=env,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as child:
        first = child.stdout.readline(256).rstrip()
        summary = child.stdout.readline(256).rstrip()
        errors = 0
        seen = 0
        for part in iter(lambda: child.stdout.readline(65536), b""):
            if part.startswith(b"  ["):
                seen += 1
                if b"] audit-error:" in part:
                    errors += 1
        code = child.wait()
    if first == b"djinn audit: scanning the complete Git index for secrets":
        if code == 0 and not seen and summary == "djinn audit: clean — no findings".encode():
            return 0, "passed", 0
        matched = re.fullmatch(rb"djinn audit: ([1-9][0-9]{0,8}) finding\(s\)", summary)
        if code == 1 and matched and int(matched[1]) == seen:
            return code, "incomplete" if errors else "failed", seen - errors
    return code or 1, "incomplete", None


def _foreground(tool, argv):
    # A terminal job must retain its foreground group. With redirected stdio
    # the launcher can also relay cancellation to an entire recipe group.
    separate = not any(os.isatty(fd) for fd in (0, 1, 2))
    child = None
    pending = None

    def forward(signum, frame):
        nonlocal pending
        if child is None:
            pending = signum
        elif child.poll() is None:
            try:
                if separate:
                    os.killpg(child.pid, signum)
                else:
                    child.send_signal(signum)
            except ProcessLookupError:
                pass

    saved = {sig: signal.signal(sig, forward) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        with subprocess.Popen([tool, *argv], start_new_session=separate) as child:
            if pending:
                forward(pending, None)
            return child.wait()
    finally:
        for sig, handler in saved.items():
            signal.signal(sig, handler)


def run(tool: Path, root: Path, action: str, *, foreground=False, argv=None):
    """Execute once. Foreground launcher calls preserve argv, cwd, environment and stdio."""
    if action not in ACTIONS or (foreground and (not argv or action == "audit")):
        raise ValueError("unsupported Home action")
    before, clean = _snapshot(tool, root)
    started = time.monotonic_ns()
    findings = None
    try:
        if foreground:
            code = _foreground(tool, argv)
            result = "failed" if code else "passed"
        elif action == "audit":
            code, result, findings = _audit(tool, root, git_env())
        else:
            code = subprocess.run([tool, action, "--project", root], cwd=root, env=git_env(),
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL).returncode
            result = "failed" if code else "passed"
    except (OSError, subprocess.SubprocessError):
        code, result = 1, "incomplete"
    duration = (time.monotonic_ns() - started) // 1000000
    stamp = time.time_ns() // 1000000
    if code < 0:
        code, result = 128 - code, "incomplete"
    after, still_clean = _snapshot(tool, root)
    event = dict(action=action, result=result, code=code, stamp=stamp, duration=duration,
                 revision=before, findings=findings,
                 clean=bool(before and before == after and clean and still_clean))
    return event, record(root, event)
