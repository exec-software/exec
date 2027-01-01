# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Structured, non-interactive VCS interface for Djinn agents."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from vcs_git import Git, Refused, WINDOWS, audited_text, checked_url, require
from vcs_conflicts import scan


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused("invalid arguments, run djinn vcs --help")


def parser():
    common = Parser(add_help=False, allow_abbrev=False, argument_default=argparse.SUPPRESS)
    common.add_argument("--project", type=Path, metavar="DIR")
    common.add_argument("--backend", choices=("git", "forge"))
    common.add_argument("--json", action="store_true", help="JSON is the default")
    # Share the switches on both sides of the verb without eating file operands.
    description = ("Native Windows supports Git identify, status, history, diff, branch list and "
                   "conflicts without notifications. Use WSL for write operations." if WINDOWS else
                   "Git by default. Use --backend forge for native snapshots of the audited Git index.")
    main = Parser(prog="djinn vcs", parents=[common], allow_abbrev=False, description=description,
                  epilog="Results are JSON. conflicts exits 2 for unresolved paths, 1 for incomplete scans.")
    verbs = main.add_subparsers(dest="action", required=True, metavar="verb")

    def verb(name, description):
        return verbs.add_parser(name, help=description, parents=[common], allow_abbrev=False)

    init = verb("init", "initialize a Git or Forge repository without resetting one")
    init.add_argument("directory", type=Path, nargs="?")
    clone = verb("clone", "clone URL DIR into a new worktree")
    clone.add_argument("url")
    clone.add_argument("directory", type=Path)
    verb("identify", "show branch, revision and root")
    verb("status", "show structured changed paths")
    verb("verify", "verify native objects and report counts with --backend forge")
    export = verb("export", "restore a Forge revision into a new directory with --backend forge")
    export.add_argument("directory", type=Path, metavar="DIR")
    export.add_argument("--revision", default="HEAD", metavar="REV")
    log = verb("history", "list commits [PATH] [--limit N]")
    log.add_argument("path", nargs="?")
    log.add_argument("--limit", type=int, default=30)
    diff = verb("diff", "list changed paths [--staged] [PATH ...]")
    diff.add_argument("--staged", action="store_true")
    diff.add_argument("paths", nargs="*")
    for name, hint in [("stage", "audit and stage paths"), ("unstage", "keep working files"),
                       ("remove", "remove tracked files, --cached keeps working files")]:
        command = verb(name, hint)
        if name == "remove":
            command.add_argument("--cached", action="store_true")
        command.add_argument("paths", nargs="+")
    move = verb("move", "move a tracked file")
    move.add_argument("source")
    move.add_argument("destination")
    for name in ("commit", "snapshot"):
        command = verb(name, "record a checked change" if name == "commit" else "create a native Forge snapshot")
        command.add_argument("-m", "--message", required=True)
    branches = verb("branch", "list, create, switch, rename or delete merged branches")
    ops = branches.add_subparsers(dest="op", required=True)
    ops.add_parser("list")
    for op in ("create", "switch", "rename", "delete"):
        command = ops.add_parser(op)
        command.add_argument("name")
        if op == "rename":
            command.add_argument("new")
    for name, hint in [("publish", "push the current branch without force"),
                       ("sync", "fast-forward the current branch"), ("fetch", "fetch remote refs")]:
        verb(name, hint).add_argument("remote", nargs="?", default="origin")
    conflicts = verb("conflicts", "scan [DIR ...] [--children] [--notify]")
    conflicts.add_argument("roots", nargs="*", type=Path)
    conflicts.add_argument("--children", action="store_true")
    conflicts.add_argument("--notify", action="store_true")
    units = verb("unit", "add NAME URL or list temporary dependency checkouts")
    ops = units.add_subparsers(dest="op", required=True)
    ops.add_parser("list")
    add = ops.add_parser("add")
    add.add_argument("name")
    add.add_argument("url")
    reviews = verb("review", "open a GitHub PR for a previously published branch")
    review = reviews.add_subparsers(dest="op", required=True).add_parser("open")
    review.add_argument("--base", required=True)
    review.add_argument("--title", required=True)
    review.add_argument("--body", required=True)
    return main


def dispatch(args, tool):
    root = getattr(args, "project", Path.cwd()).absolute()
    action = args.action
    if WINDOWS:
        require(args.backend == "git", "native Windows supports only the Git backend")
        require(action in ("identify", "status", "history", "diff", "conflicts")
                or (action == "branch" and args.op == "list"),
                "native Windows Git is read-only. Use WSL for write operations")
        require(not getattr(args, "notify", False), "native Windows notifications are unavailable")
    if action == "history":
        require(1 <= args.limit <= 1000, "history limit must be from 1 to 1000")
    if args.backend == "forge":
        from vcs_forge import execute
        return execute(root, tool, args), 0
    if action == "conflicts":
        return scan([root / path for path in args.roots] or [root], args.children, args.notify)
    if action == "clone":
        destination = root / args.directory
        require(not os.path.lexists(destination), "clone destination already exists")
        audited_text(tool, os.fsencode(args.url))
        Git(root, tool, discover=False).output("clone", "--no-local", "--", checked_url(args.url, root),
                                               destination, timeout=600)
        return Git(destination, tool).identify(), 0
    if action == "init":
        destination = root / (args.directory or ".")
        require(not os.path.lexists(destination / ".git"), "Git repository already exists")
        destination.mkdir(parents=True, exist_ok=True)
        Git(destination, tool, discover=False).output("init", "--initial-branch=main", "--template=")
        return Git(destination, tool).identify(), 0
    require(action not in ("snapshot", "verify", "export"), f"{action} requires --backend forge")
    return Git(root, tool).execute(args), 0


def main(argv):
    result = {}
    try:
        args = parser().parse_args(argv or ["--help"])
        args.backend = getattr(args, "backend", "forge" if args.action == "snapshot" else "git")
        result = {"backend": args.backend, "action": args.action}
        payload, code = dispatch(args, DJINN)
        result.update(payload)
        # Never copy a credential-shaped name, commit subject or URL into an
        # agent log. A withheld response keeps the action's actual result.
        wire = json.dumps(result, ensure_ascii=True, separators=(",", ":"))
        try:
            audited_text(DJINN, wire.encode("ascii"))
        except Refused:
            wire = json.dumps({"action": args.action, "backend": args.backend,
                               "result": "withheld", "reason": "sensitive or unscannable output"})
        print(wire)
        return code
    except Refused as error:
        result["error"] = str(error)
    except subprocess.TimeoutExpired:
        result["error"] = "operation timed out, inspect status before retrying"
    except (OSError, ValueError, KeyError, StopIteration, ImportError, RuntimeError):
        result["error"] = "incomplete VCS operation, check paths, runtime and repository state"
    print(json.dumps(result, ensure_ascii=True, separators=(",", ":")))
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
