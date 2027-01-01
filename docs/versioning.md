# One number per build

Every build advances the project's version by one. Start at `v1` and
keep counting.

| Build | First | Second | Third | Fourth | Fifth | Sixth |
| --- | --- | --- | --- | --- | --- | --- |
| Version | `v1` | `v2` | `v3` | `v4` | `v5` | `v6` |

Use a lowercase `v` followed by a positive whole number, with no leading
zeros, dots or suffixes. The sequence continues through `v9`, `v10`,
`v11` and beyond. The same rule applies to a small fix and a major change.

A build keeps its number even if it fails a check or never ships. If
`v5` fails, the next build is `v6`. Record the outcome separately.
Promoting an existing artifact keeps its number because no new build ran.

Each independently built unit has its own sequence. When a project builds
with a new unit pin, advance the project's number too. Check the dependency
pin against the unit's own declaration and exact source revision.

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

## Keeping declarations in sync

Use the same number in the project manifest, version file, build record
and artifact name. For example, the sixth build of `sample-app` declares
`version is "v6"` in `djinn.sample-app.nildata`, stores `v6` on one line
in `version`, and produces `sample-app-v6.tar.gz` when packaged as source.

Managed NIL projects use the lowercase `version` file. [CMake](cmake.md)
uses exactly one of `version` and `VERSION`. An [existing project](projects.md)
can specify a file with `build.versionFile`. Keep dependency and toolchain
versions in their own metadata. Drivers with native package constraints,
including Cargo, still check their required package metadata.

Djinn checks the current declarations. It does not allocate build numbers,
create tags or promote artifacts. Use
`./djinn home --workspace /work --checks --report` to compare declarations
and see which local version tags point to HEAD. `djinn version` reports
the installed tool's version.

When tagging a build, use its exact rolling number and source commit.
Keep published tags fixed. A later build gets the next number.
