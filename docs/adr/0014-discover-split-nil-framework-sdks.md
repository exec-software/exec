# ADR 0014: Find the SDK from a split NIL Framework checkout

- Status: Proposed
- Date: 2026-12-28

## Context

The NIL Framework root is now `exec-nilf`. It pins independently versioned
components at their existing source paths. The web library is a separate
`exec-nilf-web` checkout. Djinn knew only the earlier directory names and
could miss an SDK produced by its own CMake package command. The current
compiler also rejects unqualified calls when two imported modules export
the same function name.

## Decision

Keep explicit SDK and web selections authoritative. Prefer the installed
project runtime for ordinary builds. Discover the new sibling names before
the old ones. Read the framework's numeric `VERSION` to select its flat
package and keep the existing source and installed SDK layouts available.
Check the tools and library together. Use the standard library's qualified
file size and directory predicates wherever imported names collide.

The project that owns the submodule pins is responsible for fetching them.
Use a complete SDK for live development and runtime installation. Building
the Djinn bundle itself can use a CMake compiler and sibling interpreter
with the matching source library passed explicitly. The locked-package
suite checks the artifact reported by the selected driver. It runs the
current bundled program and still accepts older loose NIL modules.

## Consequences

Existing local clones can retain their paths. Cached packages for other
versions cannot silently become the current SDK. A package name identifies
a version, not the exact source commit, so rebuild after changing component
pins and set `NIL_SDK` explicitly when selecting a particular build.

## Verification

Follow the [checkout guide](../bootstrap.md#nil-framework-checkouts).
Compare the mounted revisions with the parent gitlinks and `nilf.units.json`.
Run the dispatch, runtime, package lock and live suites from the starter.

```sh
for suite in nil_dispatch install_runtime ci_packages live; do
    python3 -I -B ".execute/djinn/code/scripts/test_$suite.py" || exit 1
done
```

Use a flat SDK containing the Hivemind archive for the last two suites.
Confirm they run without skips. Check that an invalid explicit selection
fails and that the earlier directory names still work in isolation.
