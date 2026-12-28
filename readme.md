# Execute Starter Kit

Start an Execute Software project with a shared repository layout, coding
standards and a local command-line tool called **Djinn**. The kit includes
Djinn's source and a Linux executable, so you can check the layout and
generate documentation before installing a compiler.

[Project layout](docs/layout.md) · [Naming](docs/naming.md) ·
[Language standards](.execute/djinn-hoard/standards/readme.md) ·
[Contributor workflow](docs/agents.md) ·
[Support Execute Software on Ko-fi](https://ko-fi.com/execsoftware)

## Start a project

The bundled Djinn executable targets x86-64 Linux. For a Git-only start,
use Git, a POSIX shell and GNU coreutils. Run these commands from the
directory that will hold the new checkout.

```sh
git clone https://github.com/exec-software/exec.git exec-atlas
cd exec-atlas
git remote rename origin starter
sh setup.sh --name atlas --without-forge --install-hook
.execute/djinn.an inspect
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

Run Djinn from the project root. Start with `.execute/djinn.an help` to list
the commands available in your checkout.

| Command | What to look for |
| --- | --- |
| `.execute/djinn.an paths` | The active project root, standards and runtime directories |
| `.execute/djinn.an version` | The installed Djinn version |
| `.execute/djinn.an inspect` | Missing files, naming violations and differences in shared documents |
| `.execute/djinn.an audit --staged` | Credential and private-file checks on the Git index |
| `.execute/djinn.an vcs conflicts` | Unresolved Git conflicts and operations in progress |
| `.execute/djinn.an doc` | A versioned HTML site and API reference under `.execute/djinn-void/doc/` |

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

Use `.execute/djinn.an ci` with a managed NIL application, Rust root package
or [CMake project](docs/cmake.md). Run individual stages with `check`,
`build` and `test`. A CMake unit can share the parent build and ship a
separately versioned archive. See the [Djinn guide](.execute/djinn/readme.md)
for live development and [private notes and scanning](docs/secrets.md) for
the experimental notebook workflow. Use synthetic notes during evaluation.

## Build Djinn from source

Djinn is written in Matrix. To rebuild it, use a
[NIL Framework](https://github.com/exec-software/exec-nilf)
SDK with the file, text, process and markup functions checked by the
[build script](.execute/djinn/code/scripts/build.sh). Set `NIL_SDK` to the
SDK root or a built framework source tree.

```sh
export NIL_SDK=/path/to/exec-nilf/sdk
sh .execute/djinn/code/scripts/build.sh
.execute/djinn.an version
.execute/djinn.an inspect
```

The script replaces `.execute/djinn.an` with the new bundle. For the split
framework, see [building the SDK from its pinned components](docs/bootstrap.md#nil-framework-checkouts).
Djinn can find a sibling `exec-nilf` checkout automatically. The
[project charter](docs/charter.md) and [roadmap](docs/roadmap.md) describe
the wider build, test and release workflow and its implementation status.

## Contributors and license

Execute Software distributes the starter kit under the [MIT License](license).

[Contributors](contributors.md) · [Project notice](notice.md)
