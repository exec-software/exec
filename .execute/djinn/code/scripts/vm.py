# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
"""Dispatch offline, foreground Fission sessions from the installed Djinn bundle."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import platform
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from cmake_driver import require
from vm_inputs import digest, import_file, outside_checkout, prepare, project_profiles


def emit(record):
    print(json.dumps(record, separators=(",", ":")), flush=True)


def provider():
    choice = os.environ.get("DJINN_FISSION")
    if choice is None:
        choice = shutil.which("fission", path=os.pathsep.join(
            p for p in os.get_exec_path() if os.path.isabs(p)))
    require(choice and Path(choice).is_absolute() and Path(choice).is_file()
            and os.access(choice, os.X_OK),
            "install Fission or set DJINN_FISSION to its absolute executable path")
    return choice


def observations(command, work, timeout, interactive=False):
    """Bound the whole operation, including planner startup and output after the serial event."""
    deadline = time.monotonic() + timeout
    child = subprocess.Popen(command, cwd=work, env=dict(os.environ, TMPDIR=str(work)),
                             stdin=None if interactive else subprocess.DEVNULL,
                             stdout=subprocess.PIPE, start_new_session=True)
    try:
        pending = b""
        while True:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([child.stdout], [], [], left)[0]:
                raise ValueError("Fission exceeded the session deadline")
            block = os.read(child.stdout.fileno(), 16384)
            if not block:
                break
            pending += block
            while b"\n" in pending:
                line, pending = pending.split(b"\n", 1)
                event = json.loads(line)
                require(isinstance(event, dict) and isinstance(event.get("event"), str),
                        "invalid Fission observation")
                yield event
            require(len(pending) <= 65536, "oversized Fission observation")
        require(not pending, "incomplete Fission observation")
        code = child.wait(timeout=max(0, deadline - time.monotonic()))
        require(code == 0, f"Fission exited with status {code}")
    finally:
        child.stdout.close()
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def check_plan(plan, config, size):
    require(plan.get("event") == "plan" and plan.get("persistent") is False
            and plan.get("cdrom") is False and plan.get("bytes") == size
            and plan.get("media") in ("raw", "qcow2", "iso")
            and ("media" not in config or plan["media"] == config["media"]),
            "Fission did not confirm the requested disposable media")
    for field, key, known in (("accel", "accelerator", ("kvm", "tcg")),
                              ("firmware", "firmware", ("bios", "uefi"))):
        require(plan.get(key) in known and config[field] in (plan[key], "auto"),
                f"Fission returned unexpected {key}")
    require(plan.get("cpus") == config["cpus"] and plan.get("memory_mib") == config["memoryMiB"],
            "Fission returned different resources")


def same_plan(event, plan, window):
    # Only the window reports its additional default-off device switches.
    actual = event.copy()
    if window:
        for switch in ("clipboard", "gpu", "relative"):
            if actual.pop(switch, False) is not False:
                return False
    return actual == plan


def session(args, config, work, image, fission):
    options = [image, "--memory", str(config["memoryMiB"]), "--cpus", str(config["cpus"]),
               "--accel", config["accel"], "--firmware", config["firmware"]]
    before = digest(image)
    if "image" in config:
        require(before == config["image"], "staged input changed before inspection")
    plans = list(observations([fission, "--json", "inspect", *options], work, 60))
    require(len(plans) == 1, "expected a single Fission plan")
    check_plan(plans[0], config, image.stat().st_size)
    if args.action == "inspect":
        emit(plans[0])
        return
    expected = config.get("readyEvent")
    active = args.action == "run"
    if expected:
        options += ["--expect-event", expected, "--timeout", str(config["timeout"])]
    window = active and args.window
    if window:
        options.append("--window")
    limit = args.minutes * 60 if active else config["timeout"] + 60
    command = [fission, "--json", args.action, *options]
    try:
        with closing(observations(command, work, limit, active)) as events:
            monitor(events, plans[0], window, active, expected)
    finally:
        require(digest(image) == before, "Fission media changed during the session")


def monitor(events, plan, window, active, expected):
    started = ready = stopped = planned = False
    for event in events:
        kind = event["event"]
        if not planned:
            require(same_plan(event, plan, window), "launch plan differs from inspection")
            planned = True
        elif kind == "start":
            require(not started and event.get("state") == "running", "invalid guest start")
            started = True
        elif kind == "serial":
            require(expected and started and not ready and not stopped
                    and event.get("observed") == expected,
                    "unexpected guest readiness event")
            ready = True
        elif kind == "shutdown" or (active and kind == "exit"):
            require(started and not stopped and event.get("state") == "stopped",
                    "invalid guest shutdown")
            stopped = True
        else:
            require(started and not stopped and kind in ("status", "pause", "resume", "refused"),
                    "unexpected Fission event")
        emit(event)
    require(stopped, "Fission did not confirm guest shutdown")
    require(not expected or ready, "Fission did not observe guest readiness")


def arguments():
    parser = argparse.ArgumentParser(prog="djinn vm", description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status", help="check the local Fission host without booting")
    add = commands.add_parser("import", help="cache one trusted local input and print its SHA-256")
    add.add_argument("file", type=Path)
    for action, help_text in (
            ("list", "list project profiles without opening images or invoking Fission"),
            ("inspect", "assemble and inspect private media without starting a machine"),
            ("verify", "boot, check readiness if declared, then shut down and discard"),
            ("run", "hold a disposable guest until shutdown or end of input")):
        cmd = commands.add_parser(action, help=help_text, allow_abbrev=False)
        if action != "list":
            cmd.add_argument("profile")
        cmd.add_argument("--project", type=Path, default=Path.cwd(), metavar="DIR")
        if action == "run":
            cmd.add_argument("--window", action="store_true", help="open the local guest window")
            cmd.add_argument("--minutes", type=int, default=240, help="session limit (1 to 1440)")
    return parser.parse_args()


def main(bundle):
    args = arguments()
    if args.action not in ("status", "import"):
        doc, recipes = project_profiles(bundle, args.project.resolve(strict=True))
        if args.action == "list":
            emit({"profiles": {name: {k: v for k, v in profile.items() if k != "check"}
                               for name, profile in recipes.items()}})
            return
        require(args.profile in recipes, "unknown VM profile. Use djinn vm list")
        if args.action == "run":
            require(1 <= args.minutes <= 1440, "choose a session limit of 1 to 1440 minutes")
    require(sys.platform == "linux" and platform.machine() == "x86_64",
            "Fission requires a Linux x86-64 host")
    os.umask(0o077)
    if args.action == "import":
        emit(import_file(args.file))
        return
    fission = provider()
    with tempfile.TemporaryDirectory(prefix="djinn-vm-") as directory:
        work = Path(directory).resolve()
        if args.action == "status":
            with closing(observations([fission, "--json", "status"], work, 60)) as reports:
                report = next(reports, {})
                require(report.get("event") == "host", "expected a Fission host report")
                emit(report)
                require(next(reports, None) is None, "unexpected Fission host response")
            return
        require(outside_checkout(work), "choose a temporary directory outside Git")
        config = recipes[args.profile]
        image = prepare(config, doc, work)
        session(args, config, work, image, fission)


def interrupt(signum, frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    if sys.platform == "linux":
        signal.signal(signal.SIGTERM, interrupt)
        signal.signal(signal.SIGHUP, interrupt)
    try:
        main(DJINN.resolve(strict=True))
    except KeyboardInterrupt:
        raise SystemExit(130)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(f"djinn vm: {error}", file=sys.stderr)
        raise SystemExit(1)
