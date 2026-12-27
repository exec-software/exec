# ADR 0009 — One CI command for managed projects

This decision covers managed NIL and Rust projects. For the CMake workflow
see [CMake projects](../cmake.md). Generic [existing projects](../projects.md)
run explicitly declared actions separately.

Developers and automated runners use the same entry point.

```sh
.execute/djinn.an ci
```

A trusted copy can also target a different managed checkout with
`ci --project DIR`. Djinn owns project selection, credential scanning, Git
index checks, inspection, version validation and failure reporting. Each
language toolchain owns its compiler, test discovery and package resolution.
A project cannot use audit preferences or extra CI flags to skip these gates.

## Selection and scope

Each managed NIL or Rust checkout has one named `djinn.project.v1` manifest and a root `version`.
Rust projects opt in with the `rust` tag. They must provide a root Cargo
package. All workspace members participate even if Cargo lists only a subset
as default members. CI rejects an enclosing workspace and a virtual workspace
without a root package.

NIL applications provide a native manifest in the root, `.execute/code/` or
`code/`, in that search order. Only the `execute` starter itself may use the
embedded Djinn source as its CI target. The SDK, tool and application have
separate version numbers. Follow the [version rules](../versioning.md).

The checkout can contain several languages. A mixed Hivemind application
can call a Ny module that imports Matrix. The project still has one NIL
entry point. Cross-repository dependency ordering and multiple independent
build roots within one checkout require further work.

## Reproducible inputs

Use the native lock format. NIL resolves dependencies even when checking or
testing, so every CI stage passes `--locked` to a package-aware `nilbuild`.
Rust checks the resolved package at the selected manifest path. Locked Cargo
commands cover analysis, tests and the build. Source formatting is check-only.
Credential scanning includes the working tree and, where present, the complete
selected Git index. A standalone commit hook continues to honor Git's own
temporary index. Existing integrity baselines need separate human review to
accept drift. A new baseline in a fresh checkout only describes that checkout.

## Rollout

[Bootstrap](../bootstrap.md) describes prerequisites. Before retiring a
project's previous build, compare its supported configurations, dependencies,
test selection and installed artifacts on each target platform. Keep release
qualification separate from everyday CI. Forge's ignored large-file test,
static Linux packaging and benchmark still belong to its release procedure.
Publication, tags and version bumps remain explicit decisions.
