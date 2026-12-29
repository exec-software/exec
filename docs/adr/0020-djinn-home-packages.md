# ADR 0020 — Inspect and build local packages in Djinn Home

Proposed 2026-12-28.

## Context

Projects can produce a directory, an archive or both. A passing check or
a tag at HEAD tells the operator little about which outputs exist. Reading
all archives during a workspace scan would slow down navigation and load
project contents into a view that only needs metadata.

## Decision

Add a Packages tab and a separate `djinn.home.packages.v1` report. Reuse
the audited Git snapshot and batched manifest reader. Compute package
details on first use and discard them on refresh. Keep Projects and Checks
reports independent. Require display protocol v4 so older windows cannot
interpret a package row as a Git action.

Use the canonical project name and version to inspect exactly the managed
destinations. Read metadata without following links, descending into a
stage or opening an archive. Treat unexpected file types and linked
archives as unsafe. Report source stages and archives separately. A
CMake root has an install stage only.

Offer a single local action on a clean, committed branch. Show the checkout
and stage before confirmation. Re-read the selected checkout, manifest
and destination metadata before invoking `djinn package --project DIR`.
Keep source selection, build rules and audits in the existing drivers.
Check the expected outputs after success and retain the completed selection.
The explicit CLI action accepts exactly one checkout and runs immediately.

## Consequences

Presence is useful for locating outputs and spotting partial packages.
It cannot establish provenance, verify contents or detect every concurrent
edit inside a directory. A driver can still reject an unavailable input.
CMake install rules can execute project code. Operators should use trusted
checkouts and expect a rebuild to replace outputs at the same version.
This action has no release or publication step.

## Verification

Run `./djinn ci`, `./djinn build --home` and the Home and driver test
scripts. Compare Projects and Checks JSON against the preceding revision
on identical disposable checkouts. Exercise source projects, both unit
drivers, a CMake install, partial output, invalid declarations, linked
destinations and changes after selection.

Open `./djinn home --workspace /work --packages` on disposable projects.
Select a missing package and cancel with Escape. Confirm that no stage
appeared. Run it again and confirm. Check the archive members, refreshed
selection and clean Git status. No other project should change.
