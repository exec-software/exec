# ADR 0019 — Share one workspace scan across Djinn Home views

Proposed 2026-12-28.

## Context

Home will cover more Djinn operations. Each new view could add work to
startup or repeat the entire workspace scan. In a 24-project fixture,
launching the NILData parser separately for each manifest accounted for
2.78 seconds of a 3.28-second Checks scan. Even a project selection had
to wait for two polling loops and an intermediate frame.

## Decision

Keep one audited Git snapshot per refresh. Derive Checks on first use
from copies of the project rows. Keep the selection, search and timestamp
when switching views. Future views can load their own details on demand.
Explicit refresh and the end of an action replace the snapshot. Preserve
the fresh single-project checks before Git operations and recipe execution.

Read independent project details with at most four workers and preserve
the original order through the audit gate. Ask the bundled NILData parser
to read up to 32 named manifests per batch with at most 1 MiB of source
selected by Home. Send absolute paths on a private pipe. A malformed
document occupies its own slot. Use the single-file parser for unusual
paths and incomplete batches. Key cached identity fields by the parser
and file metadata. Recheck version files and Git tags on refresh.

Use display protocol v3. The window publishes each request atomically,
then flushes a fixed notification on its pipe. The controller blocks
between requests. Only one request can be outstanding. For a quick reply
the window redraws once. After 80 ms it displays progress and checks for
completion less often.

## Consequences

Tab changes no longer discover external edits. The header shows the
snapshot time and R takes a new one. Only the selected project's current
state can authorize an action. The caches live inside the reporting
process. A changed file can invalidate a whole batch. Single-project
requests avoid the worker pool. Existing windows need a local rebuild
with `./djinn build --home`.

## Verification

Run `./djinn ci`, `./djinn build --home` and the Home Python suites.
Compare `home --json` with and without `--checks` against the previous
build on identical temporary Git repositories. Include invalid manifests,
multiline paths and edits made after selection. Verify that repeated Tab
presses cause no extra scans and that a stale selection cannot stage a file.

For the native comparison use 24 local Git projects with version files,
six changed worktrees, three staged edits, eight tags and local tracking
refs. In each of three fresh Linux display sessions, time twelve Down
presses to a changed project title, the first Tab to Checks and six more
Tab presses to the active tab change. Check the selected row after each
move. The following medians describe the test machine and workload.

| Interaction | Previous | New |
| --- | ---: | ---: |
| Select next project | 70 ms | 25 ms |
| First switch to Checks | 3,539 ms | 201 ms |
| Subsequent tab switch | 439 ms | 25 ms |
