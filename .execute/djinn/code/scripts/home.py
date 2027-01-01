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
from home_packages import packages, selected_package
from home_projects import attention, diverged, perform, report, vm_label
from home_setup import prepare


PANELS = ("projects", "checks", "packages")
FILTERS = {"projects": "changed", "checks": "failed", "packages": "missing"}


def printable(value):
    return "".join(char if char.isprintable() else " " for char in str(value))


def line(*fields):
    return "\t".join(printable(value) for value in fields)


def public_data(snapshot):
    # The comparison of index identities belongs to the controller alone.
    schema = "djinn.home.v1"
    for key in ("checks", "packages"):
        if key in snapshot["summary"]:
            schema = f"djinn.home.{key}.v1"
    return {"schema": schema, "summary": snapshot["summary"],
            "projects": [{k: v for k, v in row.items() if k != "index" and not k.startswith("_")}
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
        if row.get("vmProfiles"):
            print("  " + vm_label(row))


def package_size(value):
    if value is None:
        return "—"
    if value < 1024:
        return f"{value} B"
    for unit in ("KiB", "MiB", "GiB", "TiB"):
        value /= 1024
        if value < 1024 or unit == "TiB":
            return f"{value:.1f} {unit}"


def describe_packages(snapshot):
    totals = snapshot["summary"]["packages"]
    print("Djinn Home     Local packages")
    print("Projects       {total} total    {source} source    {install} install    "
          "{unsupported} unsupported".format(**totals))
    print("Outputs        {present} present    {missing} missing    {partial} partial    "
          "{unsafe} unsafe    {unavailable} unavailable".format(**totals))
    print("Actions        {canPackage} enabled    {blocked} blocked    {attention} need attention".format(**totals))
    print("Local presence does not establish which revision produced an output.\n")
    print("PACKAGE                         KIND       OUTPUT       ARCHIVE      ACTION     CHECKOUT")
    for row in snapshot["projects"]:
        item = row["package"]
        label = f'{item["name"]}-{item["version"]}' if item["name"] else "—"
        action = "package" if item["canPackage"] else "—"
        print(f'{label:<31} {item["kind"]:<10} {item["state"]:<12} {package_size(item["bytes"]):<12} '
              f'{action:<10} {printable(row["root"] or row["name"])}')
        if row.get("vmProfiles"):
            print("  " + vm_label(row))
        if item["reason"]:
            print("  " + item["reason"])
        if len(snapshot["projects"]) == 1:
            print(f'  Driver    {item["driver"] or "—"}    Version    {item["declaration"]}    '
                  f'Tag    {tag_label(item)}')
            for key in ("stage", "archive"):
                if item[key]:
                    state = "found" if item[key + "Exists"] else "expected"
                    print(f'  {key.capitalize():<9} {state:<9} {printable(item[key])}')


class Workspace:
    """Only row indices cross back from the window. Paths stay in the audited snapshot."""

    def __init__(self, tool, workspaces, projects, panel="projects"):
        self.tool = tool
        self.workspaces = workspaces
        self.projects = projects
        self.panel = panel
        self.filter = "all"
        self.query = ""
        self.notice = ""
        self.refresh()

    def refresh(self, root=None):
        self.views = {"projects": report(self.tool, self.workspaces, self.projects)}
        self.updated = datetime.now().strftime("%H:%M:%S")
        self.show(root)

    def show(self, root):
        # Keep derived fields out of the VCS comparison rows. Each panel is
        # populated on first use, then retained until the next full refresh.
        if self.panel not in self.views:
            base = self.views["projects"]
            snapshot = dict(summary=base["summary"].copy(), projects=[r.copy() for r in base["projects"]])
            load = {"checks": checks, "packages": packages}[self.panel]
            self.views[self.panel] = load(self.tool, snapshot)
        self.snapshot = self.views[self.panel]
        self.select(root)

    def select(self, root=None):
        def matches(row):
            if self.query.casefold() not in row["root"].casefold():
                return False
            if self.filter == "all":
                return True
            if self.panel == "packages":
                item = row["package"]
                return item["attention"] if self.filter == "attention" else item["state"] == self.filter
            if self.panel == "checks":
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
            if value in ("", "-"):
                offset = -1 if value == "-" else 1
                value = PANELS[(PANELS.index(self.panel) + offset) % len(PANELS)]
            if value not in PANELS or value == self.panel:
                return
            self.panel = value
            self.filter = "all"
            self.show(root)
        elif verb == "filter" and value in ("all", FILTERS[self.panel], "attention"):
            self.filter = value
            self.select(root)
        elif verb == "search":
            self.query = value.strip()
            self.select(root)
        elif self.panel == "packages" and row and verb == "package" and not value:
            code, self.notice = selected_package(self.tool, row)
            if not code:
                # Keep the completed project visible after it leaves Missing or Attention.
                self.filter = "all"
            self.refresh(root)
        elif self.panel == "checks" and row and verb in ACTIONS:
            _, self.notice = selected_run(self.tool, row, verb)
            self.refresh(root)
        elif self.panel == "checks" and row and verb == "history" and value in ("+", "-"):
            pages = (len(row["checks"]["history"]) + 4) // 5
            if pages:
                self.file = ((self.file // 5 + (1 if value == "+" else -1)) % pages) * 5
        elif row and (verb == "project" or (verb == "file" and self.panel == "projects")):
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
        elif self.panel == "projects" and row and verb in ("stage", "unstage", "commit", "sync"):
            path = row["changes"][self.file]["path"] if row["changes"] else ""
            ok, self.notice = perform(self.tool, row, verb, message=value, path=path)
            self.refresh(root)
            if ok and self.current and self.current["root"] == root:
                self.file = next((i for i, change in enumerate(self.current["changes"])
                                  if change["path"] == path), 0)

    def checks_view(self, header, totals):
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

    def packages_view(self, header, totals):
        top = line(*(totals[k] for k in ("total", "source", "install", "present",
                                         "missing", "partial", "attention", "canPackage")))
        row = self.current
        if row:
            item = row["package"]
            detail = line(row["name"], row["root"] or "Details withheld", row["branch"] or "—",
                          row["revision"][:10] or "—", row["state"], item["name"] or "—",
                          item["version"] or "—", item["driver"] or "—", item["declaration"],
                          item["kind"], item["state"], int(item["canPackage"]), item["inputs"],
                          tag_label(item), item["reason"] or " ",
                          int(item["stageExists"] or item["archiveExists"]))
            outputs = [line(item["stage"] or "—", int(item["stageExists"])),
                       line(item["archive"] or "—", int(item["archiveExists"]), package_size(item["bytes"]))]
        else:
            detail = line("No matching projects", "Change the filter or clear your search.", "—", "—", "empty")
            outputs = ["-", "-"]
        lines = [header, top, detail]
        start = self.index // 8 * 8
        for i in range(start, start + 8):
            if i >= len(self.matches):
                lines.append("-")
                continue
            project = self.matches[i]
            item = project["package"]
            status = item["declaration"] if item["declaration"] in ("invalid", "mismatch") else item["state"]
            lines.append(line(int(i == self.index), project["name"], item["version"] or "—",
                              item["kind"], status, int(item["attention"])))
        return "\n".join(lines + outputs + ["-"] * 3)

    def view(self):
        # Fixed, bounded pages. Sanitizing fields before framing keeps control
        # characters in a filename from shifting a row or selecting another path.
        tally = self.snapshot["summary"]
        header = line(self.updated, self.filter, self.query or "Find project",
                      self.index + 1 if self.matches else 0, len(self.matches), self.notice or " ",
                      self.panel)
        if self.panel == "packages":
            return self.packages_view(header, tally["packages"])
        if self.panel == "checks":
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
        if row and row.get("vmProfiles"):
            label = vm_label(row)
            detail += "\t" + (label if len(label) <= 54 else label[:53] + "…")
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
        if probe.returncode or probe.stdout.strip() != b"djinn.home.display.v4":
            raise ValueError("Rebuild this version of the window with djinn build --home.")
    except subprocess.TimeoutExpired as error:
        raise ValueError("The Djinn Home window did not respond to the version check.") from error
    # The child flushes a fixed wake-up line after publishing one request.
    # Command data stays in the private folder. No idle filesystem polling.
    with tempfile.TemporaryDirectory(prefix="djinn-home-", dir="/tmp") as scratch:
        folder = Path(scratch)
        workspace = Workspace(tool, args.workspace, args.project, args.panel)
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
    panel = parser.add_mutually_exclusive_group()
    parser.set_defaults(panel="projects")
    panel.add_argument("--checks", dest="panel", action="store_const", const="checks",
                       help="show local run history, index scan and release status")
    panel.add_argument("--packages", dest="panel", action="store_const", const="packages",
                       help="show local source archives and CMake install stages")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", choices=(*ACTIONS, "package"),
                      help="run one action on one explicit --project (audit scans the index)")
    mode.add_argument("--report", action="store_true", help="print the workspace report")
    mode.add_argument("--json", action="store_true", help="print the machine-readable report")
    mode.add_argument("--once", action="store_true", help="present one Lambda frame and close")
    mode.add_argument("--setup", action="store_true", help="prepare trusted local display inputs")
    parser.add_argument("--lambda", dest="surface", type=Path, metavar="DIR")
    parser.add_argument("--display", type=Path, metavar="DIR")
    args = parser.parse_args()
    if os.name == "nt":
        if not (args.report or args.json or args.run == "package"):
            parser.error("use --report, --json or --run package on Windows. The window requires Linux or WSLg.")
    kit = tool.parents[1]
    if args.setup:
        if args.panel != "projects" or args.project or args.workspace or not (args.surface and args.display):
            parser.error("setup requires --lambda DIR --display DIR and no projects")
        prepare(kit, args.surface.absolute(), args.display.absolute())
        print("Local inputs ready. Run ./djinn build --home in the starter.")
        return 0
    if args.surface or args.display:
        parser.error("--lambda and --display are setup options")
    if args.run:
        if args.panel != "projects" or args.workspace or len(args.project) != 1:
            parser.error("--run requires exactly one --project DIR")
        load = packages if args.run == "package" else checks
        snapshot = load(tool, report(tool, [], args.project))
        rows = snapshot["projects"]
        if len(rows) != 1 or Path(os.path.abspath(args.project[0])) != Path(rows[0]["root"]):
            parser.error("--run requires a Git checkout root")
        if args.run == "package":
            code, message = selected_package(tool, rows[0])
        else:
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
        if args.panel == "packages":
            snapshot = packages(tool, snapshot)
        elif args.panel == "checks":
            checks(tool, snapshot)
        if args.json:
            print(json.dumps(public_data(snapshot), ensure_ascii=True))
        elif args.panel == "packages":
            describe_packages(snapshot)
        elif args.panel == "checks":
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
