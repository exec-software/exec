# ADR 0017 — Djinn Home on Lambda and NIL Display

Proposed 2026-12-28.

## Context

The owner needs a local view across independent checkouts. The web
dashboard needs a server and login. Its overview cannot check in a file
or update a project. The existing Git provider already owns those actions
and the audit gates. The desktop libraries have separate distribution terms.

## Decision

Deprecate the web dashboard and retain its explicit build and launch paths.
Add `djinn home`, a Ny application built by Djinn with the Lambda scene
module and NIL Display. Keep its inputs and executable in local generated
storage. A separate manifest isolates them from ordinary starter builds.

Run reports and VCS work in the trusted kit's provider. Keep the display
loop responsive while an action runs. A private per-run directory carries
the current page and one request at a time. The UI selects rows. The
controller resolves original paths from the audited snapshot and rechecks
state, including staged file identities, before requesting a write.

Keep reports available without the desktop. Show local comparisons with
origin and distinguish missing data from a clean scan. Require confirmation
for a staged-only Git commit or a same-branch fast-forward. Leave publication
and Forge snapshots as explicit VCS operations.

## Consequences

The starter can ship reports without redistributing optional private code.
The desktop requires a separate local build and a compatible Linux display
provider. An operator must refresh stale remote information explicitly.
A report is a snapshot and cannot prevent another process changing a
checkout. The underlying Git and Djinn checks still apply at execution.

## Verification

Follow [the Home guide](../home.md). Run the Python scripts matching
`.execute/djinn/code/scripts/test_home*.py` using `python3 -I -B`.
Compare a mixed workspace with the JSON report. Test a partial commit,
a refused stale selection and a canceled update using temporary repositories.
With the local display installed, run `./djinn build --home`, then
`SDL_VIDEODRIVER=dummy ./djinn home --once`. Confirm the CLI builds with
`./djinn ci` without the optional desktop inputs. Verify the deprecated web
target still builds when NIL Web is installed.
