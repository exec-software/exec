# The workflow — from clone to managed project

## Choose how to use the kit

For a new managed project, follow the clone and setup steps below.
An existing checkout can use an external kit without copying the starter.
See [existing projects](projects.md) for explicit recipes and indexed source
packages or [CMake projects](cmake.md) for builds, CTest and source units.
A CMake source unit can be packaged independently even when its parent
provides the build graph.

## Set up a managed starter

### 1. Clone the starter

```sh
git clone https://github.com/exec-software/exec.git exec-example
cd exec-example
```

The clone **becomes** the project. It already carries the license, the
notices, the corp documentation, the prompts and the baseline ignore rules, so
it is a conforming Execute repository before a line is written.

### 2. Verify the kit and name the project

Use a trusted Linux checkout with Git, GNU coreutils, Python 3.9 or later,
PyYAML available to `python3 -I`, and `libzstd.so.1` for Forge objects.
The first Forge build also needs stable Rust 1.89 or later, Cargo, a C
toolchain and access to the Cargo dependencies. The default build clones
`exec-software/exec-forge` from GitHub using noninteractive Git access.
Run these commands from the project root.

```sh
./setup.sh --name example --install-hook
.execute/djinn.an inspect
.execute/djinn.an audit
```

The kit ships with the managed directories and tool. Setup verifies the layout,
reconciles existing copies of the hoard documents, and records the bootstrap.
It replaces an unchanged starter manifest with the named project manifest.
It preserves a customized manifest and refuses ambiguous projects. Omit
`--name` to keep the current name.

By default, `./setup.sh` builds the pinned Forge release in
`.execute/djinn-void/`, checks its version and a fresh repository, and
installs it under `.execute/djinn-runtime/bin/`. Later runs reuse it
after checking the release metadata and binary digest. The installer requires
the exact public 0.2.0 commit, its complete Git tree and both pinned Cargo
file digests. See [the release pin](adr/0008-forge-local-release.md).
Setup initializes
`.exec/` only when absent. It preserves existing history and stops if the
Forge HEAD is missing, linked or points anywhere other than `heads/main`.

- `./setup.sh --offline` reuses a verified local installation.
- `./setup.sh --offline --forge-source /path/to/exec-forge.git` can build
  from a local Git mirror containing the exact public release commit. Cargo needs a
  populated local cache. Without `--offline`, it can download dependencies.
- `./setup.sh --without-forge` skips the Forge install and initialization.
  You can still add `--install-hook` to protect Git commits.

The optional `--install-hook` copies the reviewed Djinn scanner and its Forge
object reader into `.git/hooks/`. Before each commit the hook checks both
SHA-256 digests and runs `audit --staged` on the full Git index. Setup refuses
custom hooks and configured `core.hooksPath`. After reviewing an update, rerun
`./setup.sh --install-hook` to refresh the copies. See
[private notes and scanning](secrets.md).

### 3. Run managed NIL or Rust CI

These steps apply to managed NIL and Rust checkouts. CMake uses its own
`ci` workflow, and generic projects run their declared actions separately.
Use a reviewed Djinn bundle with the matching providers.

```sh
.execute/djinn.an ci
```

To use a separate trusted copy of the starter, run its
`.execute/djinn.an ci --project DIR` with the project's root directory.
Agents, developers and CI runners can use the same command and exit status.
When reviewing external contributions, run in an isolated environment without
secrets or write access to the repository host. Compilers and tests run
project code.

1. Djinn scans the working tree for credentials, checks configured integrity
   and scans the complete Git index when the root is a Git checkout. A clean
   working copy cannot mask a staged secret. CI always gates on credentials.
2. It runs `inspect` on the selected project, then verifies that a single
   `djinn.<name>.nildata` uses schema `djinn.project.v1` and agrees with the
   root [version](versioning.md).
3. It runs the language checks, tests and build below. A failing stage stops
   the run and returns its exit code. CI never accepts integrity drift,
   formats source, commits, tags or publishes a release.

| Project | What to provide | What CI runs |
| --- | --- | --- |
| NIL | A current `NIL_SDK` with `nilbuild --locked`, compiler, interpreter, niltest and nilstd. Put `nil.project.nildata` in the root, `.execute/code/` or `code/`. | `check`, `test` and `build`, each with `--locked`. Include native tests in the entry source. |
| Rust | A `rust` tag, root Cargo package with `Cargo.toml` and `Cargo.lock`, stable Rust, rustfmt, Clippy and Python 3 on Linux. | Verify the root package version, check formatting, deny Clippy warnings, check all targets, run ordinary tests and build across all workspace members. |

Commit the NIL dependency lock next to the manifest when using packages.
Resolve intentional dependency changes with a local `check` and review the
lock diff before CI. Use a managed output directory such as
`.execute/djinn-void/build` relative to a root NIL manifest so repeated runs
do not treat build output as source. Rust output goes under
`.execute/djinn-void/cargo-target/`. Locked builds can still download pinned
packages if the cache is cold.

Individual `check`, `test`, `build` and `run` commands remain available for
development. For example, `.execute/djinn.an run -- first-argument` forwards
the argument to the program. An initial clean scan may create a local
integrity baseline. If a later scan flags intentional changes, review them
before using `.execute/djinn.an audit --accept-integrity`.

[Forge](https://github.com/exec-software/exec-forge) is a Rust example. Use
the current starter's `ci --project DIR` with its checkout. Forge 0.2.0's
bundled CLI predates this command. Its release qualification remains separate.
To build Djinn itself, run `./djinn ci` in the Execute starter with a current SDK.

## NIL Framework checkouts

The public [NIL Framework](https://github.com/exec-software/exec-nilf)
pins its components as Git submodules. Keep each mount at the commit
recorded by the root. For example, the compiler lives at `nilcompiler`
and the standard library at `nilstd`. A fresh clone needs the submodules
before Djinn can inspect or build the root. From a sibling starter checkout
with the [CMake prerequisites](cmake.md), run the following.

```sh
git clone --recurse-submodules https://github.com/exec-software/exec-nilf.git ../exec-nilf
./djinn package --project ../exec-nilf
./djinn ci
```

For an existing clean clone, use `git -C ../exec-nilf submodule update --init --recursive`
to populate the pinned mounts. The package command builds and stages the SDK.
Run `ci` separately for the framework tests. A clean source scan is required
before either command can configure CMake.

For a reproducible selection, set `NIL_SDK` to a specific flat SDK directory.
An explicit selection never falls back to an unrelated checkout. With no
override, Djinn checks the project runtime, then sibling `exec-nilf` and
`exec-nil-framework` directories. Within a checkout it first checks the active
SDK under `.execute/djinn-void/sdk` produced by the framework launcher’s
`./djinn sdk` command when available. It then checks the package matching `VERSION` under `.execute/djinn-void/packages/`, then a
source build under `build/bin` or an installed `sdk/`. The SDK package name
comes from the framework's own metadata. The bundle build also accepts the uninstalled
compiler in `.execute/djinn-void/cmake/bin` or `build/cmake/bin`.

To install the optional support runtime, put
[NIL Web](https://github.com/exec-software/exec-nilf-web) beside the
framework and run `sh .execute/djinn/code/scripts/install-runtime.sh`.
It copies a packaged SDK and the web sources. It also accepts the earlier
`exec-nil-framework-web` directory name. Set `NILWEB` to choose another
source checkout and `NIL_SDK` to choose another flat package. Keep runtime
files and backups local.

## Build the starter tools

Run `./djinn ci` for the CLI. To build [Djinn Home](home.md), prepare local
Lambda and NIL Display inputs and run `./djinn build --home`. The Home
executable stays in ignored storage on this machine. Keep those inputs
and that executable out of Git and source packages.

The deprecated web dashboard still builds with `./djinn build --dashboard`
and the NIL Web sources installed above. All three targets use the 2026
edition. The CLI and legacy web outputs are `.execute/djinn/code/build/djinn`
and `.execute/djinn/code/build/djinn-dash`.
After reviewing the outputs, install only the bundles you intend to update.
For example, from the starter root, install a tested CLI with the following.

```sh
install -m 755 .execute/djinn/code/build/djinn .execute/djinn.an
./djinn version
```

If the shipped CLI is missing, restore it from Git. The standalone compiler
bootstrap `sh .execute/djinn/code/scripts/build.sh` can recover the CLI when
a working bundle is unavailable. The compatibility installer
`sh .execute/djinn/code/scripts/build-dashboard.sh` delegates its build to
Djinn and installs the result. Changes to a tracked bundle or the local
runtime receipt can trigger the integrity check. Review the changes before
accepting an updated baseline.

## Proposed managed project wizard

The wizard is a design goal. The current bootstrap does not create remotes.
The planned workflow follows.

1. **Collects what it needs** — product, area, subsystem, licensing, public or
   private, which languages, which areas the project actually wants. Not every
   project needs every area; every project gets the corp standard.
2. **Validates the name** against `exec-<project>-<area>-<subsystem>` before
   anything is created, because a repository is renamed at a cost and a
   directory is not.
3. **Installs the hoard** — standards, templates, canon schemas, baseline
   ignores — from `.execute/djinn-hoard/` into the project.
4. **Runs the graphs.** Builds the project graph, and generates the code graphs
   with **SpannerCG**.
5. **Writes `djinn.<name>.nildata`** with the project identity and build
   settings.
6. **Creates the repository.** **Private by default.** Public is a choice made
   explicitly, never a default and never a fallback.

The default matters: a repository that is public by accident cannot be made
private again in any meaningful sense. Private-by-default costs one flag;
the other way costs a disclosure.

## SpannerCG — the code graph

The graph is not ours to invent. Antimatter's code graph already writes
`enigma.records.v1` under scope `antimatter.codegraph.v1`, and SpannerCG writes
**that** format or it becomes a second source of truth.

What that buys, and why it is worth the constraint: the store is **shared**.
Antimatter's own scanner writes TypeScript records into the same store. So a
walk that never visits a `.ts` file must not treat those records as orphans —
deleting on absence alone would wipe another writer's records on the first sync
of a shared store. A record is removed only when it says it came from this
extractor. **Absence is not evidence; a language we extract is.**

Because anything that walks a tree needs `dir.*`, and `dir.*` has no native
lowering, **SpannerCG ships as a VM bundle.** A natively built graph tool could
not census anything. That is measured, not preferred.

## Project management

Djinn is the workhorse from that point on — the one place a project is built,
checked, scanned, documented and released, across every managed project in the
estate.

**Two surfaces over one core:**

| Who | Surface | Why |
| --- | --- | --- |
| **Agents** | the CLI | CI has no other option, and a surface that cannot be scripted cannot be audited |
| **The owner** | the GUI | [Djinn Home](home.md) across local projects, using Lambda and NIL Display |

They are faces of the same core. A capability that exists in only one of them
is a defect, not a roadmap item — the GUI must never become the only way to do
something, or CI cannot do it, and the CLI must never be the only way, or the
estate cannot be seen at a glance.
