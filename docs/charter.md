# Charter — what Djinn is

Djinn supplies a common command for Execute projects. A starter checkout
ships the tools under `.execute/`. An existing project can use a trusted
external kit and keep its own source layout.

## What it owns

| Concern | What Djinn does |
| --- | --- |
| **Fission** | run disposable offline development machines from [project VM profiles](vm.md) |
| **Build** | select the declared driver and run its compiler, test runner or recipe |
| **Naming** | enforces `exec-<project>-<area>-<subsystem>` |
| **Version** | every unit carries an Execute version number, and Djinn refuses a build without one |
| **Documentation** | generates it, and fails the gate when it has rotted |
| **Secrets** | private IP notebooks and credential scans for builds and Git |
| **Scanning** | check recognizable credentials in source inputs and staged Git content |
| **The void** | `.execute/djinn-void/` for temporary clones, build output and scratch files |
| **Audit** | every gate, scan and decision is logged, testable and replayable |

## Project units

A unit has its own manifest and version. Some units are independent Git
repositories. Others share a parent checkout. A CMake source unit can be
inspected and packaged on its own while using its parent's build graph for
compilation and tests. See [CMake](cmake.md) and [existing projects](projects.md).

## Rolling release

All Execute applications use the managed build server for
[rolling releases](versioning.md#rolling-application-releases).
Every build advances the whole number by one, starting at `v1`.
Record qualification and deployment separately. See [versioning](versioning.md).

## What it refuses to be

- **Not a replacement for the compilers.** `nilbuild` builds NIL. Djinn
  orchestrates; it does not compile.
- **Not a package manager.** The void clones; Enigma stores; neither resolves
  a dependency graph for a foreign ecosystem.
- **Private notebooks have a narrow scope.** Proprietary notes may travel as
  authenticated ciphertext through `djinn notes`. Keep credentials, keys and
  personal data out of Git. See [the security workflow](secrets.md).
- **Not Unreal Build Tool, and not a JetBrains project.** Those are the
  comparison for *what a managed project feels like*, in theory and concept.
  We are not reproducing their design.
- **Not a policy engine.** It reports and it refuses. It does not adjudicate.

## Surfaces

Maintainers and automation use the CLI. [Djinn Home](home.md) brings
the same project report and selected VCS actions to a local Lambda window.
The web dashboard is deprecated. Hosted reporting remains out of scope.
