# Version control with Djinn

Git carries the project and its native Forge history. Use Git for ordinary
development, branches, reviews and transport. Use an explicit Forge snapshot
when a staged tree is ready to record in both systems. The starter begins on
an unborn Forge `main` with only `.exec/refs/HEAD`.

## Start here

Run from the project root with a trusted starter. See [bootstrap](bootstrap.md)
for installation from a local mirror, offline builds and Git-only setup.

```sh
./setup.sh --install-hook
.execute/djinn.an vcs identify
.execute/djinn.an vcs status
.execute/djinn.an vcs --backend forge identify
.execute/djinn.an vcs --help
```

Setup installs Forge in `.execute/djinn-runtime/bin/`. A cold install needs Git,
Cargo, a Rust toolchain and access to the pinned source and dependencies. The
Linux bundle uses procfs and Python 3.9+ in isolated mode. Native object reads
also need PyYAML available to `python3 -I` and `libzstd.so.1`. Use a trusted
PATH, Git configuration, credential helper and repository. Git hooks and Git
filters can run locally. Keep the providers beside the reviewed Djinn bundle.

## Hand off each completed unit

Commit each tested unit, push the working branch and open a pull request
against the intended integration branch. Update the existing PR for follow-up
commits on the same unit. Share the link and tell the reviewer how to test it.
The [agent rules](agents.md) cover the handoff and merge authority.

## Record a change

```sh
.execute/djinn.an vcs stage -- docs/vcs.md
.execute/djinn.an vcs diff --staged
.execute/djinn.an vcs --backend forge status
.execute/djinn.an vcs snapshot -m "Document the VCS commands"
.execute/djinn.an vcs commit -m "Carry the documentation and Forge snapshot"
.execute/djinn.an vcs --backend forge history --limit 3
```

The snapshot reads the **whole Git index**. It excludes `.exec/` to avoid
recursion. Unstaged edits stay out. Forge runs in a private temporary tree
using the configured Git author. Djinn checks names, bytes, executable modes
and the parent revision, audits the proposed index, then stages the native
objects and refs. Inspect the staged diff before the separate Git commit. A Git commit alone creates
no Forge revision. Neither operation pushes. To record only Git, omit the
snapshot. After cloning, the Forge history is already in the checkout.

`vcs --backend forge commit -m MESSAGE` and `vcs snapshot -m MESSAGE` are
equivalent. `vcs --backend forge init [DIR]` seeds a missing repository and
refuses existing storage. Forge `identify` and first-parent `history [PATH]`
can read a standalone copy of `.exec`. Forge `status` compares the previous
snapshot with **staged bytes**, while Git `status` also reports unstaged files.
Git and Forge share a root for comparison and snapshots.

## Verify and recover a snapshot

```sh
.execute/djinn.an vcs --backend forge verify
.execute/djinn.an vcs --backend forge export ../recovered
# Use an earlier full revision from history if needed.
.execute/djinn.an vcs --backend forge export ../previous --revision "$revision"
```

`verify` runs native `fsck` and returns counts of reachable, unreachable and
removed objects. It never prunes. A native store can contain unused objects,
but Git's staged gate refuses to carry them. Verification checks integrity.
Run `audit --staged` separately to scan the index for secrets and to check
the portable history.

`export` restores regular files and their executable flags. Use a new path
with an existing, unlinked parent outside `.git`, `.exec` and `.execute`.
Djinn verifies the selected tree in a temporary directory, then publishes
it without overwriting an existing path. This requires Linux `renameat2`.
Both commands work on a standalone copy of the portable `.exec` store. Use
`vcs --project DIR --backend forge` to select that copy from a trusted kit.
Compare the export against the corresponding Git index before migration.

## Git operations for agents

Use `vcs --project DIR <verb>` to select a checkout. Git is the default.
File operands are literal paths relative to the repository root. Use `--`
before paths starting with a dash. Clone paths are relative to the selected
directory. Prefer credential-free HTTPS or SSH URLs or a local mirror.

| After `djinn vcs` | Effect |
| --- | --- |
| `init [DIR]`, `clone URL DIR` | Create a Git repository on main or clone into a new path. |
| `identify`, `status` | Return root, branch and revision, plus staged and unstaged path records for status. |
| `history [PATH] [--limit N]`, `diff [--staged] [PATH ...]` | Read commit summaries or changed paths. The default limit is 30 and the maximum is 1,000. |
| `stage PATH ...`, `unstage PATH ...` | Audit a proposed index before accepting it, or unstage specified paths and keep working files. |
| `move FROM TO`, `remove [--cached] PATH ...` | Move tracked content or remove it. Use `--cached` to retain working files. |
| `commit -m MESSAGE` | Check the message and complete index and run Git commit with hooks enabled. |
| `branch list`, `branch create NAME`, `branch switch NAME` | List, create or switch local branches. Creation leaves the current branch selected. |
| `branch rename OLD NEW`, `branch delete NAME` | Rename or delete a local branch using Git's merged-branch check. |
| `fetch [REMOTE]`, `sync [REMOTE]` | Fetch refs, or fetch and fast-forward the same branch in a clean checkout. Divergence stops sync. |
| `publish [REMOTE]` | Check outgoing commits and push the audited revision to the same branch without forcing. The default remote is origin. |
| `review open --base BRANCH --title TITLE --body BODY` | Ask the authenticated GitHub CLI to create a PR for an already published branch. |
| `unit add NAME URL`, `unit list` | Clone a dependency under ignored `.execute/djinn-void/units/` or list the local clones. |

Commands emit a JSON object with `backend` and `action`. Path changes include
`path`, `state`, `staged` and, on a rename, `from`. A path can appear twice.
Use the exit status to decide whether a command succeeded. A sensitive or
unscannable response returns `result: "withheld"` with the operation's actual
exit status. Check state before retrying any write. See
[secret scanning](secrets.md) for what the checks cover.

## Check for merge conflicts

```sh
.execute/djinn.an vcs conflicts
.execute/djinn.an vcs conflicts /work/first /work/second
.execute/djinn.an vcs conflicts --children --notify /work
```

Each invocation checks local indexes once. `--children` selects immediate
child checkouts, including linked worktrees. An agent can read
`repositories[].conflicts[]` for the path, Git status code and index stages.
A pending merge or rebase with no unresolved paths is marked `pending`.
The command neither fetches nor predicts future conflicts.

| Exit | Meaning |
| --- | --- |
| 0 | All requested scans completed and no paths remain unresolved. |
| 2 | At least one unresolved path. |
| 1 | Incomplete scan or error. Inspect the results even when other repos have conflicts. |

`--notify` sends a single local desktop alert through `notify-send` when
conflicts exist. The alert contains counts only. JSON reports whether delivery
was sent, unavailable, failed or unnecessary. The exit code describes the scan.
No background monitor or scheduled task is installed.

## Limits during migration

Only native `main` snapshots travel today. A snapshot records public file
contents, paths, identity, time and message. Compression provides no secrecy.
The private notebook rules still apply. Keep production IP out. The Git index
gate requires resolved regular files and rejects links and submodules. Forge
0.2.0 records Git modes 100644 and 100755, including mode-only changes.
`executableModesNotPreserved` stays zero for new snapshots. Old 0.1.0 trees
cannot supply missing mode information. Verify the Git index first, then
create a new snapshot to record corrected modes. Existing objects keep their
original encoded bytes. Names Forge cannot round-trip and unchanged snapshots
are refused. Native branching, merging and maintenance belong in separate
standalone repositories. Let Djinn manage the Git-carried store.

Native Forge accepts raw files up to 128 MiB. Djinn requires both a staged
file and its compressed object to be smaller than 16 MiB. Git command output
also has a limit. Large or incompressible inputs can therefore fail the gate
even when standalone Forge can store them. See [the scanner limits](secrets.md).

All Djinn commands use the VCS providers for version control. New commands
must keep Git transport there. Full migration still needs history mapping,
branch mapping and recovery checks on a representative migration corpus.
Keep Git available until those checks pass. See
[ADR 0008](adr/0008-forge-local-release.md).

## Verification record

These checks use disposable Git repositories, generated content and the
installed Djinn and Forge binaries. The PR client and desktop notifier have
local stand-ins. No hosted review or desktop session is needed.

| Failure checked | Expected result verified by the tests |
| --- | --- |
| A rapid edit has the same length and timestamp as the previous file | Preserving index timestamps on both copies keeps Git's content check active. The staged bytes match the edit. |
| A staged executable flag differs from the working file | Native history and export follow the Git index in both directions. |
| An export destination already exists | The command refuses to replace it. |
| A new encoder produces a different frame for the same old object | The verified existing object is retained byte for byte. |
| An unsafe stage includes other valid changes | The original index stays byte-for-byte intact and the lock is released. |
| A clean file masks a credential already staged | Commit refuses the staged blob and leaves the branch unchanged. |
| A prior commit contains a credential in a deleted file or a message | Publication identifies the revision, withholds the value and leaves the local mirror empty. |
| A credential is inside a compressed native blob | The gate decodes the payload and reports the category without the value. |
| An ancestor's blob is missing from the index but still present locally | Verification refuses the incomplete native history and preserves the previous tip. |
| The main pointer is rolled back while newer objects remain staged | The gate rejects the unreferenced objects. |
| Unstaged edits differ from the recorded contents | A fresh clone and a standalone copy of the native store both retain the staged versions. |

After setup, run these checks from the starter root.

```sh
for suite in .execute/djinn/code/scripts/test_vcs_*.py \
             .execute/djinn/code/scripts/test_install_forge.py \
             .execute/djinn/code/scripts/test_setup.py \
             .execute/djinn/code/scripts/test_audit_gate.py
do
    python3 -I -B "$suite" || exit 1
done
```
