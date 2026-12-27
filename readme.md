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

Use Git and a POSIX shell. The bundled Djinn executable targets x86-64 Linux.
For a project named `atlas`, run the following from the directory that will
hold the new checkout.

```sh
git clone https://github.com/exec-software/exec.git exec-atlas
cd exec-atlas
git remote rename origin starter
sh setup.sh --name atlas
.execute/djinn.an inspect
```

Renaming the remote keeps the starter kit available for updates and leaves
`origin` free for your project's repository. Setup runs locally. It checks
the runtime directories, synchronizes shared documents from
`.execute/djinn-hoard/` and records the bootstrap in the audit log.

The first named run creates `djinn.atlas.nildata`. Subsequent runs keep that
file. Review its language tags and project areas, then add your source under
`code/`. The kit's own [manifest](djinn.execute.nildata) also contains the
audit settings. Keep it in place while using the bundled audit tools.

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

Use `.execute/djinn.an check`, `build` and `test` with a NIL application or a
[CMake project](docs/cmake.md). The CMake driver also supports `ci` and
`package`. A source unit can carry its own version, share its parent's build
and ship a standalone archive. The guide includes root and unit manifests
and the paths to each output.

## Build Djinn from source

Djinn is written in Matrix. To rebuild it, use a
[NIL Framework](https://github.com/exec-software/exec-nilf)
SDK with the file, text, process and markup functions checked by the
[build script](.execute/djinn/code/scripts/build.sh). Set `NIL_SDK` to the
SDK root or a built framework source tree.

```sh
export NIL_SDK=/path/to/exec-nil-framework/sdk
sh .execute/djinn/code/scripts/build.sh
.execute/djinn.an version
.execute/djinn.an inspect
```

The script replaces `.execute/djinn.an` with the new bundle. The
[project charter](docs/charter.md) and [roadmap](docs/roadmap.md) describe
the wider build, test and release workflow and its implementation status.

## Contributors and license

Execute Software distributes the starter kit under the [MIT License](license).

[Contributors](contributors.md) · [Project notice](notice.md)
