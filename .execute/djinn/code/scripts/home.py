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

from home_checks import checks, describe_checks, event_fields, selected_run, tag_label
from home_runs import ACTIONS
from home_projects import attention, diverged, perform, report
from home_setup import prepare


def printable(value):
    return "".join(char if char.isprintable() else " " for char in str(value))


def line(*fields):
    return "\t".join(printable(value) for value in fields)


def public_data(snapshot):
    # The comparison of index identities belongs to the controller alone.
    schema = "djinn.home.checks.v1" if "checks" in snapshot["summary"] else "djinn.home.v1"
    return {"schema": schema, "summary": snapshot["summary"],
            "projects": [{k: v for k, v in row.items() if k not in ("index", "_manifest")}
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

    def __init__(self, tool, workspaces, projects, show_checks=False):
        self.tool = tool
        self.workspaces = workspaces
        self.projects = projects
        self.show_checks = show_checks
        self.filter = "all"
        self.query = ""
        self.notice = ""
        self.refresh()

    def refresh(self, root=None):
        self.projects_view = report(self.tool, self.workspaces, self.projects)
        self.runs_view = None
        self.updated = datetime.now().strftime("%H:%M:%S")
        self.show(root)

    def show(self, root):
        # One audited snapshot per refresh. Only Checks needs run history and
        # release metadata. Keep these fields out of the VCS comparison rows.
        if self.show_checks and self.runs_view is None:
            base = self.projects_view
            self.runs_view = checks(self.tool, dict(summary=base["summary"].copy(),
                                                    projects=[r.copy() for r in base["projects"]]))
        self.snapshot = self.runs_view if self.show_checks else self.projects_view
        self.select(root)

    def select(self, root=None):
        def matches(row):
            if self.query.casefold() not in row["root"].casefold():
                return False
            if self.filter == "all":
                return True
            if self.show_checks:
                return row["checks"][self.filter]
            return attention(row) if self.filter == "attention" else row["state"] == self.filter

        self.matches = [p for p in self.snapshot["projects"] if matches(p)]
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
        elif verb == "panel":
            self.show_checks = not self.show_checks
            self.filter = "all"
            self.show(root)
        elif verb == "filter" and value in ("all", "failed" if self.show_checks else "changed", "attention"):
            self.filter = value
            self.select(root)
        elif verb == "search":
            self.query = value.strip()
            self.select(root)
        elif self.show_checks and row and verb in ACTIONS:
            _, self.notice = selected_run(self.tool, row, verb)
            self.refresh(root)
        elif self.show_checks and row and verb == "history" and value in ("+", "-"):
            pages = (len(row["checks"]["history"]) + 4) // 5
            if pages:
                self.file = ((self.file // 5 + (1 if value == "+" else -1)) % pages) * 5
        elif row and (verb == "project" or (verb == "file" and not self.show_checks)):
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
        elif not self.show_checks and row and verb in ("stage", "unstage", "commit", "sync"):
            path = row["changes"][self.file]["path"] if row["changes"] else ""
            ok, self.notice = perform(self.tool, row, verb, message=value, path=path)
            self.refresh(root)
            if ok and self.current and self.current["root"] == root:
                self.file = next((i for i, change in enumerate(self.current["changes"])
                                  if change["path"] == path), 0)

    def checks_view(self, header, totals):
        # Both panels use eight projects and five detail rows. The panel name
        # determines the type of record, and only this panel can request runs.
        row = self.current
        projects = self.matches
        top = line(*(totals[k] for k in ("total", "build", "ci", "failed", "audit",
                                         "findings", "versionIssues", "tagged")))
        if row:
            info = row["checks"]
            identity = info["release"]
            runs = info["history"]
            detail = line(row["name"], row["root"] or "Details withheld", row["branch"] or "—",
                          row["revision"][:10] or "—", row["state"], identity["version"] or "—",
                          identity["driver"] or "—", identity["state"], tag_label(identity),
                          self.file + 1 if runs else 0, len(runs),
                          *(int(action in info["actions"]) for action in ACTIONS),
                          info["latest"]["check"], int(info["workingAlert"]))
        else:
            detail = line("No matching projects", "Change the filter or clear your search.", "—", "—", "empty")
            runs = []
        lines = [header, top, detail]
        start = self.index // 8 * 8
        for i in range(start, start + 8):
            if i >= len(projects):
                lines.append("-")
                continue
            item = projects[i]
            info = item["checks"]
            identity = info["release"]
            version = identity["version"] if identity["state"] == "matched" else identity["state"]
            lines.append(line(int(i == self.index), item["name"], version,
                              *(info["latest"][a] for a in ("build", "ci", "audit")),
                              int(info["workingAlert"])))
        for i in range(self.file, self.file + 5):
            lines.append(line(*event_fields(runs[i])) if i < len(runs) else "-")
        return "\n".join(lines)

    def view(self):
        # Fixed, bounded pages. Sanitizing fields before framing keeps control
        # characters in a filename from shifting a row or selecting another path.
        tally = self.snapshot["summary"]
        header = line(self.updated, self.filter, self.query or "Find project",
                      self.index + 1 if self.matches else 0, len(self.matches), self.notice or " ",
                      "checks" if self.show_checks else "projects")
        if self.show_checks:
            return self.checks_view(header, tally["checks"])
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
    try:
        probe = subprocess.run([binary, "--memory-mode=safe", "--", "--protocol"],
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=5)
        if probe.returncode or probe.stdout.strip() != b"djinn.home.display.v3":
            raise ValueError("Rebuild this version of the window with djinn build --home.")
    except subprocess.TimeoutExpired as error:
        raise ValueError("The Djinn Home window did not respond to the version check.") from error
    # The child flushes a fixed wake-up line after publishing one request.
    # Command data stays in the private folder. No idle filesystem polling.
    with tempfile.TemporaryDirectory(prefix="djinn-home-", dir="/tmp") as scratch:
        folder = Path(scratch)
        workspace = Workspace(tool, args.workspace, args.project, args.checks)
        send_view(folder, workspace)
        argv = [binary, "--memory-mode=safe", "--", provider, folder]
        if args.once:
            argv.append("--once")
        env = dict(os.environ, SDL_APP_NAME="Djinn Home")
        with subprocess.Popen(argv, env=env, stdout=subprocess.PIPE) as window:
            try:
                request = folder / "request"
                for signal in window.stdout:
                    if signal != b"djinn.home.request\n" or not request.exists():
                        continue
                    verb, _, value = request.read_text(encoding="utf-8").partition("\t")
                    request.unlink()
                    workspace.command(verb, value)
                    send_view(folder, workspace)
                return window.wait()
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
    parser.add_argument("--checks", action="store_true",
                        help="show local run history, index scan and release status")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", choices=ACTIONS,
                      help="run one action on one explicit --project (audit scans the index)")
    mode.add_argument("--report", action="store_true", help="print the workspace report")
    mode.add_argument("--json", action="store_true", help="print the machine-readable report")
    mode.add_argument("--once", action="store_true", help="present one Lambda frame and close")
    mode.add_argument("--setup", action="store_true", help="prepare trusted local display inputs")
    parser.add_argument("--lambda", dest="surface", type=Path, metavar="DIR")
    parser.add_argument("--display", type=Path, metavar="DIR")
    args = parser.parse_args()
    kit = tool.parents[1]
    if args.setup:
        if args.checks or args.project or args.workspace or not (args.surface and args.display):
            parser.error("setup requires --lambda DIR --display DIR and no projects")
        prepare(kit, args.surface.absolute(), args.display.absolute())
        print("Local inputs ready. Run ./djinn build --home in the starter.")
        return 0
    if args.surface or args.display:
        parser.error("--lambda and --display are setup options")
    if args.run:
        if args.checks or args.workspace or len(args.project) != 1:
            parser.error("--run requires exactly one --project DIR")
        snapshot = checks(tool, report(tool, [], args.project))
        rows = snapshot["projects"]
        if len(rows) != 1 or Path(os.path.abspath(args.project[0])) != Path(rows[0]["root"]):
            parser.error("--run requires a Git checkout root")
        code, message = selected_run(tool, rows[0], args.run)
        print(message)
        return code
    if not args.project and not args.workspace:
        default = os.environ.get("DJINN_HOME_WORKSPACE")
        if default:
            args.workspace.append(Path(default))
        else:
            args.project.append(Path.cwd())
    if args.report or args.json:
        snapshot = report(tool, args.workspace, args.project)
        if args.checks:
            checks(tool, snapshot)
        if args.json:
            print(json.dumps(public_data(snapshot), ensure_ascii=True))
        elif args.checks:
            describe_checks(snapshot)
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
