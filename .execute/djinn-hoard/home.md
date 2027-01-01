# Djinn Home

Use one trusted starter checkout to follow several local Git projects.
A project can keep its own layout and build tools. It needs no copy of Djinn.

Home shows the names of [declared VM profiles](vm.md) in project details
and reports. JSON includes an optional `vmProfiles` array on the project and
the total number in the summary. Listing does not boot machines or validate
local image availability. Use `./djinn vm inspect NAME --project DIR` to
check the profile and local media. Rebuild an older desktop with
`./djinn build --home` to display the new detail.

## Read a report

```sh
./djinn home --workspace /work --report
./djinn home --workspace /work --project /other/checkout --json
```

Repeat either directory flag. A workspace includes immediate Git children
and linked worktrees. A project selects one checkout. Duplicate roots appear
once. With no flags, Home uses `DJINN_HOME_WORKSPACE` if set, then falls back
to the current checkout. Set that variable in your local shell profile to
reuse one directory.

Reports use the shipped Linux CLI, Git and Python 3.9 or later. Run them
only on trusted checkouts. Git configuration, filters and hooks can execute
local programs. Home uses the VCS provider next to the running CLI.

The report reads local state. **Refresh does not fetch.** Ahead and behind
compare the current branch with the last known same-name branch at origin.
A missing comparison is unknown. To refresh remote refs explicitly, use
`./djinn vcs --project /work/atlas fetch origin` and refresh Home.

The JSON schema is `djinn.home.v1`. The `projects` array includes root,
branch, revision, local state, operation, Forge presence, path records,
and per-project counts. Ahead and behind are commit counts or null.
The summary counts projects in each local state, projects ahead and behind,
and staged, unstaged and conflicted path records. A partially staged file
appears twice. A clean checkout can still be behind or diverged.
**Attention** includes conflicts, pending operations, detached heads,
incomplete scans, divergence and unsupported staged indexes. The report
exits 1 on incomplete results, 2 on unresolved paths and 0 otherwise.
An incomplete scan takes precedence. Review paths before sharing reports.

## Review checks and releases

Press **Tab** or **Shift+Tab** to move between Projects, Checks and Packages.
Home keeps your search and selected project when possible. The tabs share
the local Git snapshot taken at the time shown in the header. Home loads
each tab's additional data on first use.

**Press R after changes outside Home.** Switching tabs reuses the snapshot.
Refresh and completed actions replace it. Home still checks the selected
project again before acting. Each CLI report starts a fresh scan.

To start in Checks, add `--checks` to the window or either report command.

```sh
./djinn home --workspace /work --checks
./djinn home --workspace /work --checks --report
./djinn home --project /work/atlas --checks --json
```

The Checks view reads local results, version declarations and local Git
tags. Opening it does not start a recipe or contact a hosted CI service.
Use **2** to see projects with a current failure or incomplete run.
**3** includes those, problems with declarations or checkout state, and
working copies with unsuccessful runs (marked **!**). Left and Right
page through five results at a time. Times in the history are UTC.

**Only clean runs at the current commit count toward run totals.**
Home compares the Git revision and change list before and after a run,
then compares those observations with the latest refresh. For each
action, the latest result takes precedence. A dash means no history.
`stale` refers to another commit, `edits` to a working copy and `prior`
to a run whose revision or build context cannot be verified. A failed
run does not turn into a pass when you edit the project. The history
still shows the original outcome. These observations cannot verify
ignored files, external inputs or changes made and reversed during a run.

The `djinn.home.checks.v1` JSON report adds `summary.checks` and one
`checks` object per project with release identity, available actions,
latest states, attention flags and history. The summary distinguishes
current findings from `workingFindings`. The report exit code still
describes checkout coverage and conflicts. For an action's exit code,
run it directly.

A matched version agrees with the declarations required by the project's
[version scheme](versioning.md). A tag at HEAD means the exact local
version tag resolves to the displayed commit. Missing, mismatched and
unknown declarations are distinct. This view does not resolve Cargo
metadata, qualify releases, bump a version, fetch or create tags.

## Review local packages

Open **Packages** or add `--packages` to the window or a report command.

```sh
./djinn home --workspace /work --packages
./djinn home --workspace /work --packages --report
./djinn home --project /work/atlas --packages --json
```

Home looks for the declared name and version under the checkout's
`.execute/djinn-void/packages/` directory. For `project`, `project-unit`
and `cmake-unit`, a source package requires `build.packageFiles`. A
complete pair consists of a stage directory and a nonempty `.tar.gz`
archive. A `cmake` root produces an install directory. Other drivers
and projects without a source selection show as unsupported.

**Present describes local files only.** The report reads directory and
archive metadata. It cannot verify contents, identify the build revision
or qualify a release. An empty archive or one missing member of a pair
is partial. Use **2** for missing outputs and **3** for issues such as
partial outputs, invalid declarations and blocked actions.

Select one trusted, clean checkout on a committed branch and press **P**.
Review the checkout and destination. **Enter** runs Djinn once and can
replace the existing outputs for this version. **Escape** cancels.
Home rechecks the checkout, manifest and destinations before dispatch.
Success returns to All with the same project selected. CMake packaging
executes project build and install rules. Home has no publish step.

This explicit command runs immediately, without a prompt.

```sh
./djinn home --project /work/atlas --run package
```

The `djinn.home.packages.v1` JSON report adds `summary.packages` and a
`package` object per checkout. It includes the driver, declaration status,
expected relative paths, presence flags, archive size in bytes, action
availability and any reason for refusal. The driver validates actual inputs
when packaging. Run `./djinn package --project /work/atlas` directly if
you need full driver output. The report exit code still describes Git
coverage and conflicts. A missing package is a normal inventory result.

## Run one check

Select a project and choose **Check (K)**, **Build (B)**, **CI (I)** or
**Scan index (A)**. Read the checkout path and confirm with Enter, or
cancel with Escape. The first three may run project code and write files.
Only use trusted checkouts. The equivalent explicit CLI actions take one
Git root and run immediately.

```sh
./djinn home --project /work/atlas --run check
./djinn home --project /work/atlas --run build
./djinn home --project /work/atlas --run ci
./djinn home --project /work/atlas --run audit
```

Home uses the selected project's Djinn driver. Standalone projects need
an explicit build recipe or Cargo workspace to enable Build. They use
individual commands in place of CI. Run shared CMake checks from the
parent project. A child commit alone cannot identify the parent build.
Resolve conflicts, pending operations or a detached HEAD before running
actions here. A changed selection can require a refresh.

Scan index calls `djinn audit --staged` on the entire Git index, including
unchanged tracked files. Unstaged text and untracked files are outside
that scan. A read error makes the scan incomplete even with zero
credential findings. Review diagnostics with `djinn audit --staged` from
the checkout. A previous result never bypasses the check-in gate.

### Local history

The starter's `./djinn` launcher also records ordinary `check`, `build` and
`ci` commands for identifiable Git projects, with no options or with
`--project DIR`. Other forms, including `build --home`, bypass recording.
Direct bundle invocations can still produce older managed CI receipts.
Home displays those as unverified when no matching launcher record exists.

Home retains up to 20 summaries per checkout under
`$XDG_STATE_HOME/djinn/home` or `~/.local/state/djinn/home`. The directory
and files are owner-only. The filename derives from the checkout path.
Each summary contains the action, outcome, Git revision, clean flag,
completion time, duration, exit code and optional finding count. It omits
paths, command arguments, matching text and output. If storage is
unavailable the action still runs once. Use the regular Djinn commands
to see live diagnostics. Other tools can write their own build logs.

## Open the Lambda window

The optional Linux desktop requires access to Lambda and NIL Display.
Use trusted local checkouts, the built nested provider for Wayland or X11,
and an [installed NIL SDK](bootstrap.md#nil-framework-checkouts) supporting
`display.v1`. From the Execute starter, supply both paths explicitly.

```sh
./djinn home --setup --lambda /src/lambda --display /src/nil-display
./djinn build --home
./djinn home --workspace /work
```

Setup copies Lambda's scene module, the two NIL Display interface files and
`build/linux-nested.so` into ignored `.execute/djinn-void/home-sdk/`.
It downloads nothing. Rebuild after updating Home or refreshing the inputs. Keep the
generated `.execute/djinn/code/build/djinn-home` and the SDK local.
The CLI and reports work without either. The window starts no HTTP service.

| Action | Keys | Effect |
| --- | --- | --- |
| Switch views | Tab, Shift+Tab | Cycle through Projects, Checks and Packages in either direction. |
| Select project or file | Up / Down, Left / Right | Move across pages. Click a row to select it. |
| Filter or search | 1 / 2 / 3, slash | Show all, the current tab's filter (changed, failed or missing), or attention projects. Search paths with Enter. Escape outside a prompt clears the search. |
| Package | P | In Packages, confirm one local source package or CMake install. |
| Refresh or switch theme | R, T | Reread local status or toggle the Lambda palette. |
| Stage or unstage | S | Act on the selected change only. Staging audits the proposed index. |
| Check in | C | Enter a subject and confirm a local Git commit of the entire staged index. |
| Update | U | Confirm a fetch and fast-forward from the same branch on origin. |
| Cancel or close | Escape, Q | Cancel a prompt or quit the window. |

Review the selected root, branch and staged files before confirming. The
first window supports single-line ASCII input up to 120 characters. Use
[Djinn VCS](vcs.md) for longer messages, full paths, branch management,
Forge snapshots, publishing and reviews. A check-in never pushes.

Home rechecks project state before acting. Conflicts and operations in
progress require separate resolution. The staged gate requires an index of
regular files, so links and submodules can prevent check-in. No action
retries automatically. If an outcome is unclear, refresh before proceeding.

## Previous web interface

The web dashboard is deprecated. Existing installations can still use
`./djinn build --dashboard` with NIL Web. Its configuration and login remain
separate. Home does not migrate browser accounts or start the legacy server.
