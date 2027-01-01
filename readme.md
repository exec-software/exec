# Execute Starter Kit

Start an Execute Software project with a shared repository layout, coding
standards and a local command-line tool called **Djinn**. The kit includes
Djinn's source and a Linux executable, so you can check the layout and
generate documentation before installing a compiler.

[Project layout](docs/layout.md) · [Naming](docs/naming.md) ·
[Language standards](.execute/djinn-hoard/standards/readme.md) ·
[Contributor workflow](docs/agents.md) ·
[Rolling releases](docs/versioning.md#rolling-application-releases) ·
[Support Execute Software on Ko-fi](https://ko-fi.com/execsoftware)

## Windows development

Use [the Windows guide](docs/windows.md) to build from a Windows NIL SDK
with `.\djinn.ps1 build --windows` or cross-build from Linux. Native Git
operations are read-only. The graphical Home window still requires Linux
or WSLg.

## Start a project

The bundled Djinn executable targets x86-64 Linux. For a Git-only start,
use Git, a POSIX shell and GNU coreutils. Run these commands from the
directory that will hold the new checkout.

```sh
git clone https://github.com/exec-software/exec.git exec-atlas
cd exec-atlas
git remote rename origin starter
sh setup.sh --name atlas --without-forge --install-hook
./djinn inspect
```

Renaming the remote keeps the starter kit available for updates and leaves
`origin` free for your project's repository. Setup runs locally. It checks
the runtime directories, synchronizes shared documents from
`.execute/djinn-hoard/` and records the bootstrap in the audit log.

The first named run replaces an unchanged starter manifest with
`djinn.atlas.nildata`, including its audit settings. Subsequent runs keep
your edits. Review the language tags and project areas, then add your source
under `code/`. The optional hook checks the complete Git index for credentials.

To install pinned Forge 0.2.0, omit `--without-forge`. The default setup
downloads the public Forge release and builds it locally with Cargo.
See [bootstrap](docs/bootstrap.md) for prerequisites, offline mirrors and
hook updates. [Djinn VCS](docs/vcs.md) covers staging, conflict checks and
optional Forge snapshots carried in Git.

A successful layout check prints `djinn inspect: conforming — no deviations found`.
If setup reports a missing runtime directory, restore the corresponding
tracked files and run it again. Use `sh setup.sh --debug` for more detail.

## Work with Djinn

After each completed unit of work, commit the tested change, push its
working branch and open a pull request. Share the review link and tell the
reviewer what to test. Follow the [contributor workflow](docs/agents.md)
for updates to an existing PR.

Run Djinn from the project root. Start with `./djinn help` to list
the commands available in your checkout.

| Command | What to look for |
| --- | --- |
| `./djinn paths` | The active project root, standards and runtime directories |
| `./djinn version` | The installed Djinn version |
| `./djinn inspect` | Missing files, naming violations and differences in shared documents |
| `./djinn audit --staged` | Credential and private-file checks on the Git index |
| `./djinn vcs conflicts` | Unresolved Git conflicts and operations in progress |
| `./djinn doc` | A versioned HTML site and API reference under `.execute/djinn-void/doc/` |

Edit project-specific guides in [docs](docs/). Shared files with the same
name in both locations are refreshed from the
[standards directory](.execute/djinn-hoard/) during setup. Use lowercase
names such as `readme.md` and `license` for project files.

## Build an application or SDK

For an [existing repository](docs/projects.md), point an external kit at
the project with `--project DIR`. A small manifest lets you check the
repository and package selected Git sources while keeping its layout
and license. Build and test commands, locked Cargo workspaces and Python
environment preparation are opt-in.

Use `./djinn ci` with a managed NIL application, Rust root package
or [CMake project](docs/cmake.md). Run individual stages with `check`,
`build` and `test`. A CMake unit can share the parent build and ship a
separately versioned archive. See the [Djinn guide](.execute/djinn/readme.md)
for live development and [private notes and scanning](docs/secrets.md) for
the experimental notebook workflow. Use synthetic notes during evaluation.

## Request a private operation

Use [the agent vault](docs/vault.md) to keep private records in a separate
backed-up folder. An operator approves one action at a time. Agents can list
and request offered actions without receiving the values.

## Provision a development VM

Declare [offline VM profiles](docs/vm.md) alongside the project build settings.
Use `./djinn vm list` to see them and `./djinn vm verify linux` to test a
profile named `linux`. Run `./djinn vm run linux --window` for a disposable
console. Fission manages the guest on a Linux x86-64 host.

## Manage projects with Djinn Home

Run `./djinn home --workspace /work --report` to see local changes, conflicts
and the last known state of each branch relative to origin. Use `--json` for
automation. Include individual checkouts with `--project DIR`.

[Djinn Home](docs/home.md) also has an optional Lambda window for searching
projects, staging files, checking in and updating. Press **Tab** for local
build and CI history, index scan results, versions and tags. Press **Tab**
again for source archives and CMake installs. Press **P** to review a
local package build for the selected clean checkout. For reports without
a window, add `--checks` or `--packages` to the report command above.
The previous web dashboard is deprecated.

## Build Djinn from source

In a starter checkout, use a current [NIL Framework](https://github.com/exec-software/exec-nilf)
SDK. The [bootstrap guide](docs/bootstrap.md#nil-framework-checkouts) covers
the split repositories, runtime installation and SDK discovery.

```sh
./djinn inspect
./djinn ci
.execute/djinn/code/build/djinn version
```

The root launcher forwards arguments to the shipped `.execute/djinn.an`.
`./djinn ci` scans the tree and index, checks the project, runs its native
tests and builds the CLI. Use `./djinn build` for a local build and
`./djinn build --home` for the desktop after preparing Lambda and NIL Display.
Outputs stay in `.execute/djinn/code/build/`. Review and install a tested
bundle explicitly before committing a tool update.

Once you rename the starter for a NIL application, add its own
`nil.project.nildata` at the root, in `code/` or in `.execute/code/`.
The embedded Djinn manifest is reserved for the starter.

## Contributors and license

Execute Software distributes the starter kit under the [MIT License](license).

[Contributors](contributors.md) · [Project notice](notice.md)
