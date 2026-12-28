# ADR 0015: Build the starter and its dashboard through Djinn

- Status: Accepted
- Date: 2026-12-28

## Context

The starter distributed Djinn but still instructed contributors to invoke
the compiler through a shell script. The dashboard script extracted paths
from a text description and split them on whitespace. An application with
no NIL manifest could end up compiling the copy of Djinn shipped with it.
NIL's own launcher now publishes its active SDK under generated storage.

## Decision

Add a root launcher that forwards the caller's arguments and working
directory to the shipped bundle. Use `./djinn ci` for the CLI and
`./djinn build --dashboard` for the optional dashboard. Keep entry points
and include directories in the NIL manifests. Both use edition 2026 and
the NIL driver's bundled VM output. The dashboard uses the selected SDK
and the installed NIL Web sources. Its compatibility installer delegates
checks and compilation to Djinn.

Reserve the bundled manifest for the Execute starter across all native
commands. A named application supplies its own manifest. Bootstrap reports
a missing executable before changing project identity.

Prefer the NIL launcher's active `.execute/djinn-void/sdk` when discovering
a sibling framework. Retain the version-matched flat package and earlier
checkout layouts. A runtime refresh preserves the previous installation.
The installer accepts an active generation link only inside the adjacent
SDK store and never selects an inactive launcher generation.

## Consequences

Ordinary builds leave tracked executables untouched. Installing a new
bundle is a separate, reviewable change that can affect the local integrity
baseline. Keep the compiler bootstrap for recovery when the shipped CLI
cannot run. The dashboard requires a separate NIL Web installation.

## Verification

From a clean checkout, follow the [bootstrap guide](../bootstrap.md#build-the-starter-tools).
Run `./djinn ci`, then `./djinn build --dashboard` with NIL Web installed.
Check the executables in `.execute/djinn/code/build/`. Run the
`test_nil_dispatch.py`, `test_ci.py`, `test_setup.py` and
`test_install_runtime.py` suites with isolated Python 3. Include a checkout
whose path contains spaces and confirm an empty application cannot invoke
the embedded tool as its own project.
