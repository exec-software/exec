# The versioning scheme

Written down once, so it stops being explained. Inherited from the canon
template, where it was settled as the Execute rolling scheme.

## One whole number per unit

```
v1          a qualified release
v1-rc.1     a release candidate
v2          the next qualified release
```

The rolling scheme has no minor or patch number. A unit is at `v1`, then at
`v2`. The number advances **per qualified release** — per release that met its
gates — and for no other reason.

## Why rolling releases use whole numbers

Semver encodes a compatibility promise in the number. Across a rolling
release where every unit is built together and tested against every other, that
promise is made by the build, not by a human choosing between `1.4.2` and
`1.5.0`. The minor and patch fields were, in practice, noise: they recorded how
a change *felt* to whoever bumped them.

One number also makes the estate legible. "Antimatter is at v66" is a fact.
"Antimatter is at 12.4.1-rc.3+build.77" is an archaeology project.

## `-rc.N` is a claim about gates

`v1` is a claim that an artifact is **qualified**. If the gates are not met,
the unit is at `v1-rc.N` and the open gates are listed in its roadmap, by name,
with what closes each one.

A release candidate that has been a candidate for a long time is not a
problem — it is an honest report. A `v1` whose gates were never met is a lie
the next agent will believe.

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

For a rolling unit, cut the tag `v1` once its qualification gates close. A
candidate can be tagged `v1-rc.1` and superseded. Preserve the previous
candidate. CI does not create tags.
