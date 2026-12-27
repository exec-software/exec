# ADR 0007 — Carry native Forge history in Git

Decision for the starter, 2026-12-25.

[ADR 0008](0008-forge-local-release.md) updates the build pin, native
executable flag support and recovery procedure for Forge 0.2.0.

## Context

Teams need Git tooling during the transition to Forge. Forge 0.1.0 can
write native commits, trees and blobs. Its staging area, local configuration
and untracked files do not belong in a public checkout. Its compressed blobs
require explicit inspection by the secret scanner.

## Decision

Ship the symbolic main HEAD in `.exec/refs/HEAD`. Allow the main tip and
content-addressed objects in Git. Keep Forge configuration, its index, the
executable and its installation record local. Reserve the top-level `.exec`
for native history and `.execute` for the starter. Preserve native bytes using
Git attributes. Use one Djinn frontend with Git as the default provider.

The original 0.1.0 installer needed a temporary manifest adjustment for
a dependency absent from the lockfile. [ADR 0008](0008-forge-local-release.md)
supersedes this procedure. The current installer builds the verified public
sources with the checked-in manifest and lockfile.

Snapshots are explicit. Feed the audited Git index to the installed Forge
binary in isolation. Verify the parent and every path and byte before
including the reachable objects in the proposed Git index. Verify native
object framing, size, SHA-256 address and schema, then scan decompressed
metadata and decoded file bytes. Keep Git publication separate.

## Consequences

A fresh Git clone carries Forge history and a working tree with Git's file
modes. The 0.1.0 format lost executable bits. Version 0.2.0 preserves them.
Paths must be representable in UTF-8. Git and Forge commit IDs, times and ancestry can differ. The snapshot
protocol does not import old Git history or promise atomicity across process
crashes. Inspect both views after an interruption. Keep Git authoritative for
branches, mode changes, transport and recovery until full migration qualifies.
[Commands and limits](../vcs.md) include the agent and notification contracts.
