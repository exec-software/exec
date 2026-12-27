# ADR 0008 — Pin Forge 0.2.0 for local history and recovery

This updates the build and executable mode decisions in
[ADR 0007](0007-forge-history-in-git.md). The main-only Git transport remains
in effect. The candidate is qualified locally on Linux x86-64.

## Source and installation

The reviewed source tree for Forge 0.2.0 was published
on 2026-12-26. Use [commit `e324b1e6a2fae54d6a4953f2b6038aa5a73f2f38`](https://github.com/exec-software/exec-forge/commit/e324b1e6a2fae54d6a4953f2b6038aa5a73f2f38).
Its expected Git tree is `ae67d1332559a84f86379359dea40ae53e84762e`.

The installer verifies the exact commit and tree, copies the manifest,
lockfile and Rust source from Git blobs, checks both Cargo file digests and
builds with `--locked`. Offline mirrors require the public commit. Later
runs compare the recorded source metadata and local executable digest.
Trust the starter and local toolchain before running setup. These digests
alone cannot authenticate a modified installer.

Forge's own starter builds directly from its local, audited source tree.
It uses a separate provenance record so bootstrapping never clones itself.

## Recovery and rollout

The staged Git index supplies bytes and regular-file modes. Snapshot creation
rechecks the native tree and parent, preserves existing object encodings and
audits the proposed index before publication to the local Git index.
The old format remains readable. For a repository upgraded from 0.1.0,
check script modes in Git and create a new snapshot where they differ.
The new snapshot cannot repair missing information in previous revisions.

Use [the VCS procedure](../vcs.md) to verify and export to a new directory.
Keep standalone native branches, tags, transient state and garbage collection
out of Git-carried stores. Keep production IP out. Rollout to other platforms,
network transport, arbitrary Git history conversion and replacement of Git
require separate qualification.

## Qualification evidence

The local Linux x86-64 run used stable Rust 1.95.0, disposable repositories,
the starter source and generated files. No production notes were involved.

| Check | Observed result |
| --- | --- |
| Release provenance | An anonymous clone reproduced all 86 files of the audited root. The installer built the pinned public release with the local Cargo cache and verified offline reuse. |
| Native tests | All 46 passed, including the 100 MiB binary round trip. A separate 10,000-file test exported every path and byte. The static archive was extracted, checked and run. |
| Djinn tests | All 76 installer, setup, Git, conflict, Forge, object reader and audit gate tests passed. The worktree secret scan and starter inspection passed. |
| Starter recovery | Two successive snapshots went through Git commits with the reviewed hook, separate local clones and exports using only the cloned `.exec` directory. All 144 files matched Git in each export. The executable count changed from 11 to 10 as expected. |
| Preservation | The second store verified 192 reachable objects and zero unreachable objects. All 183 prior objects were unchanged. Exporting the earlier revision still reproduced every file and mode. |
| Upgrade | A real 0.1.0 binary wrote a synthetic two-file history. A mode-only snapshot restored the flag from Git and preserved the four original objects and the earlier revision. |
| Object validation | Djinn now refuses mismatched blob types, reserved names, duplicate parents, invalid identity fields, empty messages and invalid dates before a portable object can be accepted. |

The full starter test used a temporary Git hook. Existing developer checkouts
keep their own hook configuration. Rerun `./setup.sh --install-hook` in a
trusted checkout to install or refresh the reviewed hook. The native workflow
also runs in GitHub Actions. GitHub secret scanning and push protection
are enabled on the public project.

## Public release audit, 2026-12-26

- A fresh anonymous GitHub clone of the public release reproduced all
  86 reviewed files and the audited Git tree.
- Djinn checked the full index, worktree and synthetic detector cases.
  Gitleaks 8.30.1 found no credentials in the candidate, root commit,
  compiled bundle strings or anonymous clone. The staged gate also refused
  force-added notebook paths. Local runtime logs and keys were excluded.
- The public [GitHub Actions run](https://github.com/exec-software/exec-forge/actions/runs/51901029238)
  passed the starter tests, locked release tests and static build.
- The starter, the local Forge self-build and the anonymous checkout produced
  byte-identical installed executables on this host. The starter's separate
  nine installer tests cover mismatched releases, rollback, altered metadata
  and damaged binaries.
- GitHub reports secret scanning and push protection enabled with zero
  alerts at the time of review. Its optional non-provider pattern setting
  remained disabled. Local checks cover additional password and token
  formats. Pattern scans cannot prove the absence of all sensitive content.
