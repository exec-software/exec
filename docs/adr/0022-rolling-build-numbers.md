# ADR 0022 — Use one number per build

Decided 2027-01-01.

## Context

The starter previously used version suffixes to indicate qualification.
That left a build's identity dependent on its release status. Execute
applications use a rolling build sequence through the managed build server.

## Decision

Start each new sequence at `v1` and increment the whole number by one for
each build. A failed build consumes its number. A promotion or rollback
that reuses an existing artifact retains that artifact's number. Record
test results, qualification and rollout separately.

Apply this policy to the hoard, its copies in `docs/`, the bootstrap
template and the starter project. Keep the published histories and
package metadata of existing consumers intact.

## Tradeoffs

A version alone conveys no release status. Check the build record before
promoting a package. The release workflow owns numbering. Running a
local check or reading a project in Home does not edit its files.
The current drivers continue to read existing package formats.

## Verification

Run the setup suite, then bootstrap a disposable copy with
`sh setup.sh --offline --without-forge --name sample-app`. Verify that its
manifest and version file both say `v1`. Set both to `v6` and repeat setup
with the same name. The existing files must stay unchanged. Compare the
published versioning guide with the hoard after regenerating it.
