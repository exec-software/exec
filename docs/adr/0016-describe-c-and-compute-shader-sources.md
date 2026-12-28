# ADR 0016 — Describe C and compute shader sources

Accepted 2026-12-28.

## Context

Vesper Radeon uses C11 for its host adapter and OpenGL Shading Language
for compute. The standards index named modified K&R for C but supplied
neither file. It had no entry for GLSL.

## Decision

Keep both draft guides and their machine profiles in the
[shared standards directory](../../.execute/djinn-hoard/standards/readme.md).
Use the same indentation, brace placement and naming conventions for
both. C describes buffer lengths and field widths. GLSL describes the
matching storage layout, dispatch dimensions and output ownership.

## Consequences

Projects can review both sides of the interface against one convention.
Header files may also belong to C++ projects, so a suffix alone cannot
decide the source dialect. These drafts add no formatter or detection
logic to Djinn.

## Verification

Run `./djinn inspect` in the starter. Load both profiles with
`nil.std.nildata::loads` and check that their `document` paths resolve
under the standards directory. Confirm that the C profile covers `.c` and
`.h` and the GLSL profile covers `.comp` and `.glsl`. Check that each
guide matches its profile and marks the standard as a draft.
