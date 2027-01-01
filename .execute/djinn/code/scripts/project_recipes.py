# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Explicit build/test argv for a reviewed local project. Validation never runs tools."""

import os
from pathlib import Path
import re
import stat
import subprocess

from cmake_audit import audit_arguments


_FIELDS = {"build": "command", "test": "test"}
_SHELLS = {
    "sh", "bash", "dash", "ash", "ksh", "mksh", "zsh", "fish", "csh", "tcsh",
    "cmd", "powershell", "pwsh", "busybox", "env", "exec", "command", "xargs",
    "sudo", "su", "doas", "nohup", "timeout", "nice", "eval", "ksh93", "yash",
}
_INTERPRETER = re.compile(r"(?:python|pypy|perl|ruby|php|node|nodejs|lua|deno|bun)[0-9.]*")


def _validate_command(argv):
    if (not isinstance(argv, list) or not argv or
            any(not isinstance(arg, str) or "\0" in arg for arg in argv) or
            not argv[0].strip() or argv[0].startswith("-")):
        raise ValueError("recipe must be a nonempty array of literal command arguments")
    audit_arguments(argv)
    if any(arg.lower().split("=", 1)[0] in ("--token", "--secret") for arg in argv[1:]):
        raise ValueError("recipe credentials must stay out of command arguments")
    if os.name == "nt" and Path(argv[0]).suffix.lower() in (".bat", ".cmd"):
        raise ValueError("Windows recipes must use direct executables")
    program = Path(argv[0]).name.lower().removesuffix(".exe")
    if (not program or program in _SHELLS or any(ch in argv[0] for ch in "$\r\n`;&|<>")
            or ("/" not in argv[0] and any(ch.isspace() for ch in argv[0]))):
        raise ValueError("use a direct recipe executable instead of a shell or wrapper")
    if program in ("cargo", "rustup"):
        raise ValueError("use build.cargoWorkspace for locked offline Cargo builds")
    if _INTERPRETER.fullmatch(program):
        # Scripts and modules are explicit project code. Do not accept an inline
        # program. Once a script is selected, its own options are ordinary data.
        options = iter(argv[1:])
        for arg in options:
            if arg == "--":
                break
            if arg in ("-X", "-W", "--check-hash-based-pycs") and program.startswith(("python", "pypy")):
                next(options, None)
                continue
            if (arg.split("=", 1)[0] in ("--eval", "--command", "--print", "--execute")
                    or re.match(r"^-[^-]*[cep]", arg)
                    or (program.startswith("perl") and arg.startswith("-E"))
                    or (program.startswith("php") and arg.startswith("-r"))
                    or (program.startswith(("bun", "deno")) and arg == "eval")):
                raise ValueError("use a recipe script instead of inline interpreter code")
            if not arg.startswith("-"):
                break
    # Ordinary arguments are never expanded, parsed as a shell, or formatted.
    if any("$(" in arg or "`" in arg or "${" in arg for arg in argv[1:]):
        raise ValueError("recipe arguments cannot contain command substitution or interpolation")


def _cargo_target(root, *, create=False):
    target = root
    for part in (".execute", "djinn-void", "cargo-target"):
        target /= part
        if create:
            target.mkdir(mode=0o700, exist_ok=True)
        try:
            info = target.lstat()
        except FileNotFoundError:
            if create:
                raise
            continue
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("Cargo output must use real managed directories")
    return target


def validate_recipes(project):
    """Check all declarations, including the action not currently selected."""
    build = project.build
    workspace = build.get("cargoWorkspace", False)
    if not isinstance(workspace, bool):
        raise ValueError("build.cargoWorkspace must be a boolean")
    for field in _FIELDS.values():
        if field in build:
            if workspace:
                raise ValueError("cargoWorkspace cannot be combined with explicit recipes")
            _validate_command(build[field])
    root = project.root
    try:
        if not root.is_absolute() or root.resolve(strict=True) != root or not root.is_dir():
            raise ValueError("expected a regular local project directory")
        if workspace:
            for name in ("Cargo.toml", "Cargo.lock"):
                if not stat.S_ISREG((root / name).lstat().st_mode):
                    raise ValueError("cargoWorkspace requires regular local Cargo.toml and Cargo.lock")
            _cargo_target(root)
    except (OSError, RuntimeError):
        raise ValueError("cannot validate project directory or local Cargo.toml and Cargo.lock") from None


def run_recipe(project, action):
    """Run exactly one declared action and preserve the tool's exit status."""
    if not isinstance(action, str) or action not in _FIELDS:
        raise ValueError("expected an explicit build or test recipe action")
    validate_recipes(project)
    root = project.root
    try:
        env = None
        if project.build.get("cargoWorkspace"):
            target = str(_cargo_target(root, create=True))
            env = dict(os.environ, CARGO_TARGET_DIR=target, CARGO_BUILD_BUILD_DIR=target,
                       CARGO_NET_OFFLINE="true")
            argv = ["cargo", action, "--workspace", "--locked", "--offline"]
        else:
            field = _FIELDS[action]
            if field not in project.build:
                raise ValueError(f"no build.{field} recipe declared")
            argv = project.build[field]
        if os.name == "nt":
            from windows import executable
            argv = [executable(argv[0], root), *argv[1:]]
        subprocess.run(argv, cwd=root, env=env, stdin=subprocess.DEVNULL, check=True)
    except OSError:
        raise ValueError("cannot start recipe, check the executable and managed directories") from None
