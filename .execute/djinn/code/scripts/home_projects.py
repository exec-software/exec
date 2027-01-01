# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Local project snapshots and explicit actions for Djinn's Lambda dashboard."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess

from home_release import declared_vms
from vcs_conflicts import scan
from vcs_git import Git, Refused, audited_text


_STATES = ("clean", "changed", "conflict", "pending", "unavailable", "detached")
_COUNTS = ("staged", "unstaged", "conflicts")
_ERRORS = (OSError, ValueError, KeyError, StopIteration, RuntimeError, subprocess.SubprocessError, Refused)
_OFFLINE = dict(GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="")


def _unavailable(root):
    return dict(root=root, name=(Path(root).name or root) if root else "Withheld",
                branch="", revision="", operation="", forge=False, state="unavailable",
                origin=False, ahead=None, behind=None, changes=[], staged=0, unstaged=0, conflicts=0, index="")


def _read(tool, record):
    root = record["root"]
    row = _unavailable(root)
    if record["state"] == "incomplete":
        return row

    # The conflict provider has already checked this exact worktree, including
    # linked worktree metadata. Do not rediscover a parent if it disappears.
    git = Git(Path(root), tool, discover=False)
    if str(git.root) != root:
        return row
    git.env.update(_OFFLINE, GIT_OPTIONAL_LOCKS="0", GIT_CONFIG_COUNT="1",
                   GIT_CONFIG_KEY_0="core.fsmonitor", GIT_CONFIG_VALUE_0="false")
    status = git.status()
    row.update(git.origin_status(status["branch"], status["revision"]))
    changes = status["changes"]
    staged = sum(item["staged"] for item in changes)
    conflicts = status["conflictCount"]
    if conflicts != len(record["conflicts"]):
        return row  # Index changed during the two reads. Do not offer actions.
    if conflicts:
        state = "conflict"
    elif record["operation"]:
        state = "pending"
    elif not status["branch"]:
        state = "detached"
    else:
        state = "changed" if changes else "clean"

    if staged and state == "changed":
        # A second 'add' of the same path has identical porcelain status.
        # Compare modes and blob IDs as well, without reading any file data.
        try:
            indexed = git.staged_files()
            row["index"] = hashlib.sha256(json.dumps(indexed, sort_keys=True).encode()).hexdigest()
        except Refused:
            # Gitlinks and links cannot be checked in with Djinn's index gate.
            # Still allow inspection and unstaging to correct the index.
            pass
    row.update(branch=status["branch"] or "", revision=status["revision"] or "",
               operation=record["operation"] or "", forge=status["forge"], state=state,
               changes=changes, staged=staged, unstaged=len(changes) - staged - conflicts,
               conflicts=conflicts)
    return row


def _checked(tool, rows):
    # One CLI scan for a normal refresh. Bisect a refused batch to withhold
    # only the affected projects, even when the combined output is too large.
    if not rows:
        return []
    try:
        audited_text(tool, b"\n".join(json.dumps(row, separators=(",", ":")).encode("ascii")
                                      for row in rows))
        return rows
    except Refused:
        mid = len(rows) // 2
        if mid:
            return _checked(tool, rows[:mid]) + _checked(tool, rows[mid:])
    except _ERRORS:
        pass
    return [_unavailable("") for _ in rows]


def diverged(row):
    return bool(row["ahead"] and row["behind"])


def attention(row):
    return (row["state"] not in ("clean", "changed") or diverged(row) or
            bool(row["staged"] and not row["index"]))


def map_projects(fn, rows):
    """Read independent checkouts in input order, with at most four active probes."""
    if len(rows) < 2:
        return [fn(row) for row in rows]
    with ThreadPoolExecutor(max_workers=min(4, len(rows))) as pool:
        return list(pool.map(fn, rows))


def vm_label(row):
    names = row["vmProfiles"]
    return f"Declared VM profiles ({len(names)})    " + ", ".join(names)


def report(tool, workspaces, projects):
    """Scan immediate workspace children and explicit local checkouts, once each."""
    records = {}
    for entries, children in ((workspaces, True), (projects, False)):
        roots = [Path(path).absolute() for path in entries]
        if roots:
            result, _ = scan(roots, children=children)
            for record in result["repositories"]:
                records[record["root"]] = record

    def read(root):
        try:
            return _read(tool, records[root])
        except _ERRORS:
            return _unavailable(root)

    rows = _checked(tool, map_projects(read, sorted(records, key=os.fsencode)))
    summary = dict.fromkeys((*_STATES, *_COUNTS), 0)
    summary["total"] = len(rows)
    summary["attention"] = sum(map(attention, rows))
    summary["behind"] = sum(bool(row["behind"]) for row in rows)
    summary["ahead"] = sum(bool(row["ahead"]) for row in rows)
    profiles = declared_vms(tool, rows)
    if profiles:
        summary["vmProfiles"] = sum(map(len, profiles.values()))
    for row in rows:
        if row["root"] in profiles:
            row["vmProfiles"] = profiles[row["root"]]
        summary[row["state"]] += 1
        for count in _COUNTS:
            summary[count] += row[count]
    return dict(projects=rows, summary=summary)


_DONE = {"stage": "Staged the selected change.", "unstage": "Unstaged the selected change.",
         "commit": "Checked in the staged changes locally.", "sync": "Updated from origin."}
_FAILED = {"stage": "Stage refused. Check the file and Djinn audit.",
           "unstage": "Unstage refused. Check the index and refresh.",
           "commit": "Check-in refused. Check the staged audit, Git identity and hooks.",
           "sync": "Update refused. Check origin, branch access and divergence."}


def perform(tool, project, action, message="", path=""):
    """Act on a previously displayed row. The caller refreshes after each attempt."""
    if action not in _DONE or project["state"] not in ("clean", "changed"):
        return False, "Action unavailable for this project."
    root = project["root"]
    if report(tool, [], [root])["projects"] != [project]:
        return False, "Project changed. Refresh and review it again."

    if action == "sync":
        if project["state"] != "clean" or not project["revision"]:
            return False, "Update needs a clean checkout on an existing branch."
        if not project["origin"]:
            return False, "Set an origin remote before updating."
        args = ["origin"]
    elif action == "commit":
        if not project["staged"] or not project["index"]:
            return False, "Check-in needs a readable, staged set of regular files."
        if not message.strip() or "\0" in message or len(message) > 4096:
            return False, "Enter a check-in message of up to 4096 characters."
        args = ["--message=" + message]
    else:
        item = next((change for change in project["changes"]
                     if change["path"] == path and change["staged"] == (action == "unstage")), None)
        if not item or (action == "stage" and (Path(root) / path).is_dir()):
            return False, "Select one changed file for this action."
        args = ["--", path]
        if item["state"] == "renamed":
            args.append(item["from"])
        if any(other["path"].startswith(name + "/")
               for name in args[1:] for other in project["changes"]):
            return False, "This change also affects a directory. Review it with Djinn VCS."

    # Use only the operator's trusted kit and its existing audit and VCS gates.
    # A timeout or withheld response must never trigger a second write.
    try:
        env = os.environ.copy()
        if action != "sync":
            env.update(_OFFLINE)
        result = subprocess.run([tool, "vcs", "--project", root, action, *args], cwd=root, env=env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=2100)
        payload = json.loads(result.stdout)
        if not isinstance(payload, dict) or payload.get("action") != action:
            raise ValueError
        if payload.get("result") == "withheld":
            return result.returncode == 0, "Details withheld. Refresh before taking another action."
        if result.returncode:
            return False, _FAILED[action]
        return True, _DONE[action]
    except _ERRORS:
        return False, "Outcome unknown. Check the project before trying again."
