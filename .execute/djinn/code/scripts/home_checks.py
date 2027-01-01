# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Local build, CI, index and release reports for Djinn Home."""

from datetime import datetime, timezone
from pathlib import Path
import os

from home_history import history
from home_projects import map_projects, report, vm_label
from home_release import prefetch, release
from home_runs import ACTIONS, run


def _scope(row, event, identity):
    # The child commit alone cannot attest to the shared CMake parent.
    if identity["driver"] == "cmake-unit" and event["action"] != "audit":
        return "unverified"
    if not event["revision"]:
        return "unverified"
    if event["revision"] != row["revision"]:
        return "stale"
    if not event["clean"] or row["state"] != "clean":
        return "working"
    return "current"


def _actions(row, identity):
    if os.name == "nt" or row["state"] not in ("clean", "changed"):
        return []
    available = []
    if identity["state"] == "matched" and identity["driver"] != "cmake-unit":
        available.append("check")
        if identity.get("buildable"):
            available.append("build")
        if identity["driver"] not in ("project", "project-unit"):
            available.append("ci")
    available.append("audit")
    return available


def inspect_runs(tool, row, prefetched=None):
    if row["state"] == "unavailable":
        identity = dict(state="unavailable", driver="", version="", tagged=None)
        runs = []
    else:
        root = Path(row["root"])
        identity = release(tool, root, row["revision"], capabilities=True, prefetched=prefetched)
        runs = [dict(event, scope=_scope(row, event, identity)) for event in history(root)]
    # Also catch edits to a recipe that was already dirty when the user selected it.
    row["_manifest"] = identity.pop("_manifest", None)
    latest = {}
    for event in runs:
        latest.setdefault(event["action"], event)
    states = dict.fromkeys(ACTIONS, "none")
    for action, event in latest.items():
        states[action] = event["result"] if event["scope"] == "current" else event["scope"]
    failed = any(state in ("failed", "incomplete") for state in states.values())
    working = any(e["scope"] == "working" and e["result"] != "passed" for e in latest.values())
    problems = identity["state"] in ("invalid", "mismatch", "unavailable")
    return dict(release=identity, history=runs, latest=states, actions=_actions(row, identity),
                failed=failed, workingAlert=working,
                attention=failed or working or problems or row["state"] in ("conflict", "pending", "detached"))


def checks(tool, snapshot):
    """Extend this view only. The VCS compare-and-act snapshot remains independent."""
    rows = snapshot["projects"]
    prefetched = prefetch(tool, rows)
    data = map_projects(lambda row: inspect_runs(tool, row, prefetched), rows)
    for row, info in zip(rows, data):
        row["checks"] = info
    counts = dict(total=len(rows), failed=sum(p["failed"] for p in data),
                  attention=sum(p["attention"] for p in data),
                  tagged=sum(p["release"]["tagged"] is True for p in data),
                  versionIssues=sum(p["release"]["state"] in ("invalid", "mismatch") for p in data))
    for action in ACTIONS:
        counts[action] = sum(p["latest"][action] == "passed" for p in data)
    if os.name == "nt":
        counts["historyAvailable"] = False
    counts.update(findings=0, workingFindings=0, workingAlerts=sum(p["workingAlert"] for p in data))
    for project in data:
        audit = next((e for e in project["history"] if e["action"] == "audit"), None)
        if audit and audit["scope"] in ("current", "working"):
            key = "findings" if audit["scope"] == "current" else "workingFindings"
            counts[key] += audit["findings"] or 0
    snapshot["summary"]["checks"] = counts
    return snapshot


def tag_label(identity):
    if identity["tagged"] is None:
        return "unknown"
    return "at HEAD" if identity["tagged"] else "not at HEAD"


def event_fields(event):
    when = datetime.fromtimestamp(event["stamp"] // 1000, timezone.utc).strftime("%m-%d %H:%M")
    duration = "—" if event["duration"] is None else f'{event["duration"] / 1000:.1f}s'
    if event["action"] == "audit" and event["findings"] is not None:
        detail = f'{event["findings"]} found'
    elif event["code"]:
        detail = f'exit {event["code"]}'
    else:
        detail = duration
    return (when, event["action"], event["result"], event["scope"],
            event["revision"][:8] or "—", detail)


def describe_checks(snapshot):
    if os.name == "nt":
        print("Windows: version and tag inventory only. Local run history is unavailable.")
    totals = snapshot["summary"]["checks"]
    print("Djinn Home     Checks and releases")
    print("Projects       {total} total    {failed} with failed or incomplete runs    "
          "{versionIssues} version issues    {tagged} tagged at HEAD".format(**totals))
    print("Current passes   {check} check    {build} build    {ci} CI    {audit} index scan".format(**totals))
    print("Current index findings    {findings}".format(**totals))
    print("Working copies   {workingAlerts} with a failed or incomplete run    "
          "{workingFindings} index findings".format(**totals))
    print()
    print("CHECK       BUILD       CI          INDEX       VERSION           DECLARATIONS  TAG          PROJECT")
    for row in snapshot["projects"]:
        info = row["checks"]
        identity = info["release"]
        results = "".join(f'{info["latest"][key]:<12}' for key in ACTIONS)
        root = "".join(c if c.isprintable() else " " for c in row["root"] or row["name"])
        print(f'{results}{identity["version"] or "—":<18}{identity["state"]:<14}'
              f'{tag_label(identity):<13}{root}')
        if row.get("vmProfiles"):
            print("  " + vm_label(row))
    if len(snapshot["projects"]) == 1:
        print("\nRECENT RUNS (UTC)    ACTION   RESULT       SCOPE        REVISION   DETAIL")
        for event in snapshot["projects"][0]["checks"]["history"]:
            when, action, result, scope, revision, detail = event_fields(event)
            print(f'{when:<21}{action:<9}{result:<13}{scope:<13}{revision:<11}{detail}')


def selected_run(tool, row, action):
    """Reconfirm the selected worktree and declared action at the time of execution."""
    original = {key: value for key, value in row.items() if key not in ("checks", "_manifest")}
    fresh = report(tool, [], [row["root"]])["projects"] if row["root"] else []
    if fresh != [original]:
        return 1, "Project changed. Refresh and review your selection."
    info = row["checks"]
    current = inspect_runs(tool, fresh[0])
    if row["_manifest"] != fresh[0]["_manifest"]:
        return 1, "Project manifest changed. Refresh and review your selection."
    if action not in current["actions"] or current["release"] != info["release"]:
        return 1, "Action unavailable. Check the project state, version and driver."
    event, saved = run(tool, Path(row["root"]), action)
    verb = "Index scan" if action == "audit" else action.upper()
    message = f'{verb} {event["result"]} (exit {event["code"]}).'
    if event["findings"] is not None:
        message += f' Findings in index: {event["findings"]}.'
    if not saved:
        message += " History could not be saved."
    return event["code"], message
