# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Djinn Home. Keep project identity, local reports and VCS work off the display loop."""

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from home_projects import attention, diverged, perform, report
from home_setup import prepare


def printable(value):
    return "".join(char if char.isprintable() else " " for char in str(value))


def line(*fields):
    return "\t".join(printable(value) for value in fields)


def public_data(snapshot):
    # The comparison of index identities belongs to the controller alone.
    return {"schema": "djinn.home.v1", "summary": snapshot["summary"],
            "projects": [{k: v for k, v in row.items() if k != "index"}
                         for row in snapshot["projects"]]}


def tracking(row):
    if row["state"] == "unavailable":
        return "Scan incomplete"
    if not row["origin"]:
        return "No origin configured"
    if row["ahead"] is None:
        return "No local comparison with origin"
    return f'Last known origin    {row["ahead"]} ahead    {row["behind"]} behind'


def describe(snapshot):
    tally = snapshot["summary"]
    print("Djinn Home     Local workspace report")
    print("Projects       {total} total    {clean} clean    {changed} changed    "
          "{attention} needing attention".format(**tally))
    print("State          {conflict} conflicted    {pending} pending    {detached} detached    "
          "{unavailable} unavailable".format(**tally))
    print("Changes        {staged} staged    {unstaged} unstaged    {conflicts} unresolved".format(**tally))
    print("Known origin   {ahead} ahead    {behind} behind    (local refs)".format(**tally))
    print()
    print("STATE        STAGED  UNSTAGED  CONFLICTS  AHEAD  BEHIND  BRANCH / REVISION    PROJECT")
    for row in snapshot["projects"]:
        # Unknown tracking counts stay distinct from verified zeroes.
        ahead = "—" if row["ahead"] is None else str(row["ahead"])
        behind = "—" if row["behind"] is None else str(row["behind"])
        branch = printable(row["branch"]) or "—"
        revision = row["revision"][:10] or "—"
        print(f'{row["state"]:<12} {row["staged"]:>6}  {row["unstaged"]:>8}  {row["conflicts"]:>9}  '
              f'{ahead:>5}  {behind:>6}  {branch} / {revision}    {printable(row["root"] or row["name"])}')


class Workspace:
    """Only row indices cross back from the window. Paths stay in the audited snapshot."""

    def __init__(self, tool, workspaces, projects):
        self.tool = tool
        self.workspaces = workspaces
        self.projects = projects
        self.filter = "all"
        self.query = ""
        self.notice = ""
        self.refresh()

    def refresh(self, root=None):
        self.snapshot = report(self.tool, self.workspaces, self.projects)
        self.updated = datetime.now().strftime("%H:%M:%S")
        self.select(root)

    def select(self, root=None):
        self.matches = [p for p in self.snapshot["projects"]
                        if (self.filter == "all" or p["state"] == self.filter or
                            (self.filter == "attention" and attention(p)))
                        and self.query.casefold() in p["root"].casefold()]
        self.index = next((i for i, p in enumerate(self.matches) if p["root"] == root), 0)
        self.file = 0

    @property
    def current(self):
        return self.matches[self.index] if self.matches else None

    def command(self, verb, value=""):
        row = self.current
        root = row["root"] if row else None
        self.notice = ""
        if verb == "refresh":
            self.refresh(root)
        elif verb == "filter" and value in ("all", "changed", "attention"):
            self.filter = value
            self.select(root)
        elif verb == "search":
            self.query = value.strip()
            self.select(root)
        elif row and verb in ("project", "file"):
            project = verb == "project"
            size, old, count = ((8, self.index, len(self.matches)) if project else
                                (5, self.file, len(row["changes"])))
            if not count:
                return
            if value in ("+", "-"):
                index = (old + (1 if value == "+" else -1)) % count
            elif value.isdigit() and 0 <= int(value) < size:
                index = old // size * size + int(value)
                if index >= count:
                    return
            else:
                return
            if project:
                self.index, self.file = index, 0
            else:
                self.file = index
        elif row and verb in ("stage", "unstage", "commit", "sync"):
            path = row["changes"][self.file]["path"] if row["changes"] else ""
            ok, self.notice = perform(self.tool, row, verb, message=value, path=path)
            self.refresh(root)
            if ok and self.current and self.current["root"] == root:
                self.file = next((i for i, change in enumerate(self.current["changes"])
                                  if change["path"] == path), 0)

    def view(self):
        # Fixed, bounded pages. Sanitizing fields before framing keeps control
        # characters in a filename from shifting a row or selecting another path.
        tally = self.snapshot["summary"]
        header = line(self.updated, self.filter, self.query or "Find project",
                      self.index + 1 if self.matches else 0, len(self.matches), self.notice or " ")
        totals = line(tally["total"], tally["clean"], tally["changed"], tally["attention"],
                      tally["staged"], tally["unstaged"], tally["conflicts"], tally["behind"])
        row = self.current
        files = row["changes"] if row else []
        stage = "-"
        if files and row["state"] == "changed":
            stage = "unstage" if files[self.file]["staged"] else "stage"
        commit = bool(row and row["state"] == "changed" and row["staged"] and row["index"])
        update = bool(row and row["state"] == "clean" and row["revision"]
                      and row["origin"] and not diverged(row))
        detail = line(row["name"] if row else "No matching projects",
                      (row["root"] or "Details withheld") if row else "Change the filter or clear your search.",
                      row["branch"] or "—" if row else "—",
                      row["revision"][:10] or "unborn" if row else "—",
                      row["state"] if row else "empty", stage, int(commit), int(update),
                      self.file + 1 if files else 0, len(files),
                      "Git + Forge" if row and row["forge"] else "Git",
                      (row["operation"] or "—") if row else "—",
                      tracking(row) if row else "—", row["staged"] if row else 0,
                      int(bool(row and diverged(row))))
        lines = [header, totals, detail]
        start = self.index // 8 * 8
        for i in range(start, start + 8):
            if i < len(self.matches):
                p = self.matches[i]
                state = p["state"]
                if state == "clean" and p["behind"]:
                    state = "diverged" if diverged(p) else "behind"
                lines.append(line(int(i == self.index), p["name"], p["branch"] or "—", state))
            else:
                lines.append("-")
        start = self.file // 5 * 5
        for i in range(start, start + 5):
            if i < len(files):
                item = files[i]
                name = item["path"]
                if "from" in item:
                    name = item["from"] + " → " + name
                lines.append(line(int(i == self.file), "staged" if item["staged"] else item["state"], name))
            else:
                lines.append("-")
        return "\n".join(lines)


def send_view(folder, workspace):
    pending = folder / "next"
    pending.write_text(workspace.view(), encoding="utf-8")
    pending.replace(folder / "view")


def desktop(kit, args, tool):
    binary = kit / ".execute/djinn/code/build/djinn-home"
    provider = kit / ".execute/djinn-void/home-sdk/linux-nested.so"
    if not all(path.is_file() and path.resolve() == path for path in (binary, provider)):
        raise ValueError("Run djinn home --setup --lambda DIR --display DIR and djinn build --home. "
                         "Use djinn home --report for a local report without a window.")
    # A fresh private directory is the entire channel. The UI issues at most
    # one request before consuming the next view. No socket or long-lived log.
    with tempfile.TemporaryDirectory(prefix="djinn-home-", dir="/tmp") as scratch:
        folder = Path(scratch)
        workspace = Workspace(tool, args.workspace, args.project)
        send_view(folder, workspace)
        argv = [binary, "--memory-mode=safe", "--", provider, folder]
        if args.once:
            argv.append("--once")
        env = dict(os.environ, SDL_APP_NAME="Djinn Home")
        with subprocess.Popen(argv, env=env) as window:
            try:
                request = folder / "request"
                while window.poll() is None:
                    if not request.exists():
                        time.sleep(.03)
                        continue
                    verb, _, value = request.read_text(encoding="utf-8").partition("\t")
                    request.unlink()
                    workspace.command(verb, value)
                    send_view(folder, workspace)
                return window.returncode
            finally:
                if window.poll() is None:
                    window.terminate()


def main(tool):
    parser = argparse.ArgumentParser(prog="djinn home", allow_abbrev=False,
                                     description="Open Djinn Home. Defaults to DJINN_HOME_WORKSPACE or the current checkout.")
    parser.add_argument("--workspace", metavar="DIR", action="append", default=[], type=Path,
                        help="include immediate Git children, repeatable")
    parser.add_argument("--project", metavar="DIR", action="append", default=[], type=Path,
                        help="include a single checkout, repeatable")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--report", action="store_true", help="print the workspace report")
    mode.add_argument("--json", action="store_true", help="print the machine-readable report")
    mode.add_argument("--once", action="store_true", help="present one Lambda frame and close")
    mode.add_argument("--setup", action="store_true", help="prepare trusted local display inputs")
    parser.add_argument("--lambda", dest="surface", type=Path, metavar="DIR")
    parser.add_argument("--display", type=Path, metavar="DIR")
    args = parser.parse_args()
    kit = tool.parents[1]
    if args.setup:
        if args.project or args.workspace or not (args.surface and args.display):
            parser.error("setup requires --lambda DIR --display DIR and no projects")
        prepare(kit, args.surface.absolute(), args.display.absolute())
        print("Local inputs ready. Run ./djinn build --home in the starter.")
        return 0
    if args.surface or args.display:
        parser.error("--lambda and --display are setup options")
    if not args.project and not args.workspace:
        default = os.environ.get("DJINN_HOME_WORKSPACE")
        if default:
            args.workspace.append(Path(default))
        else:
            args.project.append(Path.cwd())
    if args.report or args.json:
        snapshot = report(tool, args.workspace, args.project)
        if args.json:
            print(json.dumps(public_data(snapshot), ensure_ascii=True))
        else:
            describe(snapshot)
        tally = snapshot["summary"]
        return 1 if tally["unavailable"] else 2 if tally["conflicts"] else 0
    return desktop(kit, args, tool)


if __name__ == "__main__":
    try:
        raise SystemExit(main(DJINN.resolve(strict=True)))
    except (OSError, ValueError) as error:
        print(f"djinn home: {error}", file=sys.stderr)
        raise SystemExit(1)
