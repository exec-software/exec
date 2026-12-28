# ADR 0018 — Local execution and release reports in Djinn Home

Proposed 2026-12-28.

## Context

A clean checkout tells the owner little about the last build or index
scan. Managed CI receipts omit the commit, other drivers produce different
outputs, and displaying raw logs could expose private material. A workspace
refresh must remain useful offline without starting project workloads.

## Decision

Add a Checks view to the Lambda application and a separate
`djinn.home.checks.v1` report. Preserve the existing project report.
Use the shipped NILData parser and Git provider to compare declarations
and the exact version tag locally. Recheck the selected checkout and
manifest before dispatching one confirmed action through Djinn. Keep
shared CMake builds at the parent and leave qualification to the driver.

Record up to 20 summaries per checkout outside Git in private local state.
The root launcher observes ordinary check, build and CI invocations.
Home can also request a full index scan. Store counts and status without
tool output or argument lists. Mark failures to read index content as
incomplete. A prior scan never authorizes a commit.

Track clean results against the same Git revision before and after the run.
Keep working, old and unverified outcomes visible but separate from current
totals. Match existing managed CI receipts by time interval and exit code
to avoid displaying a launcher run twice. Keep unmatched receipts unverified.

## Consequences

The window and command line work without a reporting server or hosted
credentials. Recording adds local Git probes. History follows a checkout
path and can be absent after a move, clock change or storage failure.
Snapshots cannot attest to toolchain state or all concurrent edits.
The window waits for the selected action. Use the regular CLI for live
output. Existing desktop users need to rebuild for the new display protocol.

## Verification

Run the Home suites and the commands in [the guide](../home.md) against
disposable Git projects. Compare the text, JSON and Lambda views. Confirm
that cancel runs nothing and confirmation invokes a recipe exactly once.
Change a recipe before confirmation, move HEAD, edit a version and compare
lightweight and annotated tags. Verify that incomplete scans and generated
test findings remain distinct and no raw output enters history.
Run `./djinn ci` and `./djinn build --home` with the local display inputs.
Use the CLI report in a fresh checkout without the optional SDK.
