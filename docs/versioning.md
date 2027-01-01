# The versioning scheme

Written down once, so it stops being explained. Inherited from the canon
template, where it was settled as the Execute rolling scheme.

## Rolling application releases

Every Execute application uses the managed build server for rolling releases.
This includes Beholdd, Anomalous and Antimatter. The delivery workflow applies
across languages and package version formats.

1. Identify the reviewed source commit, declared versions and exact dependency
   pins. Check the declarations against the pinned source. A tag alone cannot
   establish which dependency the build used.
2. Follow the application's build server workflow. Run its Djinn checks
   and required target builds, tests and packaging steps. Record the source
   commit, target, toolchain, dependency locks, check results and artifact
   hashes in the release manifest. Verify any artifacts supplied by other
   builders against the same inputs.
3. Verify the expected files, digests and any required signatures before
   promotion. For a `buildd` feed, dry-run the handoff to private incoming
   storage. Verify the manifest and checksums independently on the server
   before import. Only the importer writes the managed feed.
4. Follow the application's rollout and recovery plan. A single-machine
   canary is optional. Record what was promoted and keep the previous
   qualified artifacts available for rollback.

A local package, a green CI run or a Home report alone cannot qualify a
release. If a required check fails, stop promotion and record the open
check. Keep server addresses, paths, credentials and signing material in
private configuration. Djinn does not deploy applications automatically.

## Rolling numbers and package versions

The public rolling number increases from `v1` to `v2` and so on. A package
manager may also require a compatibility version such as `0.2.0`.
Record both when they differ. Keep each package declaration consistent
with the checks its Djinn driver performs.

Use the project's rules for rolling its units. Anomalous uses increasing
`vN` numbers only and rolls the parent when a unit changes. Update the
unit declaration, manifest and parent pin together. A pin identifies
source even before that source is qualified for release.

Projects using the starter's candidate scheme can declare `v1-rc.1` while
gates remain open. List those gates and what closes them in the roadmap.
Advance to `v1` when the release qualifies. Preserve existing version files
and tags when adopting the delivery workflow. Coordinate any numbering
migration separately with consumers.

## What Djinn checks today

Each project declares a version in `djinn.<name>.nildata`. The driver
determines which other declarations must agree. Managed NIL and Rust CI
require a matching lowercase `version` file with an optional final newline.

| Project | Root file and Djinn canon | Native package metadata |
| --- | --- | --- |
| Rolling NIL project | `v1` or `v1-rc.1` | `nil.project.v1` has no version field. Keep SDK and dependency versions separate. |
| Rust root package | `v0.2.0` for Forge | Cargo resolves `0.2.0` from the root manifest. Djinn checks equality after adding the leading `v`. |
| [CMake project or unit](cmake.md) | Manifest plus exactly one `version` or `VERSION` | An uppercase `VERSION` may omit the leading `v` for a semantic version. |
| [Existing project or unit](projects.md) | Manifest alone, or a matching `build.versionFile` | A declared file may omit the leading `v`. |

Rolling release and candidate numbers are positive integers. Each Rust
workspace member can carry its own package version. This first check requires
a root package and covers the whole workspace, including members omitted
from Cargo's default selection.

Managed NIL and Rust CI record the checked name, version and exit code in the
local runtime audit directory. A failure before validation records an
unverified project and omits the version. `djinn version` prints the tool
version. Use `./djinn home --workspace /work --checks --report` to
compare local declarations and see which exact version tags point at HEAD.
[Home](home.md) leaves Cargo metadata checks to CI. Automatic artifact
stamping and comparisons with earlier releases remain future work.

## Relationship to Git

Tag the exact qualified commit with its declared release label. If the
project uses candidate tags, keep them when the release advances.
Supersede a published tag by issuing a new one. CI does not create tags.
