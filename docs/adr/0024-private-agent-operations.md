# ADR 0024 — Approve private operations outside the project

Proposed 2027-01-01.

## Context

An agent may need a credential, private identifier or internal document
to finish a task. Putting its value in a checkout, prompt, log, VM or
command environment can expose it later. Antimatter's desktop Vault
approvals belong to its window and conversation. They do not authorize
an independent Djinn process. The legacy project vault also stores a
cleartext index.

## Decision

Keep the existing readers intact. Dispatch `djinn vault agent` before
project discovery, with no project log. Use an external, operator-selected
backup folder and a separate passphrase-wrapped random key. Reuse the
notes provider's scrypt and authenticated key wrapping. Encrypt the entire
bounded catalogue with ChaCha20-Poly1305, including tags and record lengths.
Bind the header and wrapped key to each write. Lock the directory across
atomic replacement. Refuse reinitialization, linked files, unsafe modes
and Git, Forge or Djinn project locations.

A local operator offers one fixed action for one project on a Linux
abstract Unix socket. The client learns only the action name. Require
same-user peers, a live requester, a short deadline and a fresh human
approval. The operator selects a record after seeing the request and
the executable digest. Recheck the chosen executable and launch its
sealed snapshot with an anonymous input pipe. Only completion status
returns. No project file selects programs or supplies approval.

## Tradeoffs

A dedicated native consumer requires review and installation. The
operating system, kit, operator terminal and consumer remain trusted.
This is a local approval workflow. It provides no isolation from an
unrestricted process with the operator's privileges. Filesystem backups
can reveal sizes and time and can restore older valid states. The small
catalogue is authenticated in memory for every operation. No live records
are migrated, and backup scheduling remains an operator responsibility.

## Verification

Follow the [operator guide](../vault.md) in disposable directories. Run
the vault storage, consumer and agent tests, the audit gate and project
source checks. Cover backup restoration with the matching separate key,
rotation, denial, expiry, project selection, consumer replacement and
suppressed output. Stage a renamed synthetic file header, replace the
working copy with clean content and require the full index gate to fail.
Retest the original notes and legacy vault commands independently.
