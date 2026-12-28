# C

This draft uses modified K&R for C source files (`.c`) and C headers
(`.h`). The first example is Vesper Radeon’s C11 host adapter.

## Layout and names

Use four spaces per level and no tabs. Put the opening brace on the same
line as the function signature or control statement. Align continuation
arguments under the first argument so a wrapped call reads as one unit.

Use `snake_case` for project identifiers. Name exported functions from
broad to specific, as in `exec_anomalous_vesper_radeon_draw`. Keep helpers
local with `static` when callers outside the file do not need them.

## Host interfaces

Use fixed-width integers for fields shared across a binary boundary and
`size_t` for native buffer lengths. Document whether a count measures
bytes, words or records so callers can check the extent before a transfer.
Keep the [Execute copyright](../profiles/copyright.nildata) at the top
of each source file and header.
