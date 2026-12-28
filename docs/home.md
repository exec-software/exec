# Djinn Home

Use one trusted starter checkout to follow several local Git projects.
A project can keep its own layout and build tools. It needs no copy of Djinn.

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
It downloads nothing. Rebuild after refreshing the inputs. Keep the
generated `.execute/djinn/code/build/djinn-home` and the SDK local.
The CLI and reports work without either. The window starts no HTTP service.

| Action | Keys | Effect |
| --- | --- | --- |
| Select project or file | Up / Down, Left / Right | Move across pages. Click a row to select it. |
| Filter or search | 1 / 2 / 3, slash | Show all, changed or attention projects. Search paths with Enter. Escape outside a prompt clears the search. |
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
