# Use Djinn from an external starter kit

An existing repository can keep its directories, language tools and license.
Use a reviewed x86-64 Linux kit with Python 3.9+ and Git. Keep the bundled
`.execute/djinn.an` and its `.execute/djinn/code/scripts/` together. No kit
copy, setup script, compiler, CMake file or new license is required in the
selected repository. For a shared CMake build, see the [CMake guide](cmake.md).

## A source-only application

Save this as `djinn.sample-app.nildata` in an existing Git checkout with a
`src` directory. For inspection alone, you can omit `packageFiles`.

```text
nildata 1
object
  schema is "djinn.project.v1"
  name is "sample-app"
  version is "v1-rc.1"
  build is an object
    driver is "project"
    packageFiles is an array
      item is "src"
    end array
  end object
end object
```

Use lowercase names with digits and separating hyphens. The filename must
match the name in the manifest. A release version can be a rolling version
like `v1-rc.1` or `v1`, or a semantic version like `v0.3.0`. One manifest can
coexist with the starter's original `djinn.execute.nildata` policy.

Run the following with an absolute kit path and the selected checkout.
Stage the manifest and any new package files in Git before packaging.

```sh
djinn="$KIT/.execute/djinn.an"
"$djinn" inspect --project "$DIR"
"$djinn" check --project "$DIR"
"$djinn" package --project "$DIR"
```

| Verb | Result for `project` and `project-unit` |
| --- | --- |
| `inspect` | Read identity, declared units and recipes. Scan the source tree for recognizable credentials. |
| `check` | Also validate declared package paths and mounted Git revisions. Works before new sources are staged. |
| `package` | Verify selected files against the Git index and stage a local, reproducible source archive. |
| `build` | Run only the declared build command or the opted-in Cargo build. |
| `test` | Run only the declared test command or the opted-in Cargo test. |
| `prepare` | Create a fresh Python environment from a pinned, hashed lock. |

`inspect` and `check` create no project files. Neither command runs application
code. `package` does not install anything, run the project, or publish output.
An undeclared action fails. Use separate explicit steps in automation.
The `project` and `project-unit` drivers have no combined `ci` action.
See [CMake](cmake.md) and [managed NIL and Rust](bootstrap.md) for their
driver-specific CI workflows.

## Keep existing metadata and independent units

The following fields are optional inside the root `build` object. Declare
only paths that exist. Files are relative to the selected project.

```text
    licenseFile is "Terms.txt"
    versionFile is "RELEASE"
    units is an array
      item is "tools/parser"
    end array
```

A declared license is included verbatim without a branding check. A declared
version file must agree with the manifest, with or without its leading `v`.
Djinn leaves undeclared metadata alone. Add any other required documents to
`packageFiles`.

At `tools/parser`, give the child its own `djinn.<name>.nildata`, version
and package list. Use `driver is "project-unit"`. Run the same commands
with `--project "$DIR/tools/parser"`. A child can also be used on its own.
The root does not trigger child builds, and a unit cannot list further units.
For mounted Git submodules, `check` and `package` require the checked-out
revision to match the parent index. Package each submodule separately.

## Select a package

Use explicit files or directories. Globs and repository-wide `.` selections
are unsupported. A directory includes only tracked files below it. The
manifest and declared license and version files are included automatically.
Each selected regular file must match its indexed bytes, including line
endings. File modes come from Git. Untracked files in selected directories
are omitted. An explicitly untracked file, unresolved merge, symlink, gitlink,
hidden path or common private, generated, model or archive file fails packaging.

The example produces a directory and `sample-app-v1-rc.1.tar.gz` under
`$DIR/.execute/djinn-void/packages/`. Both use `sample-app-v1-rc.1/` as the
top directory. A failed selection or scan leaves a previous package in place.
Ignore `/.execute/djinn-void/` in each repository. Limit the selection to
reviewed sources. Credential checks cannot identify every kind of private
data and skip known binary formats and managed outputs.

## Declare a build or test

Add either or both fields inside `build`. Each array represents one executable
and its arguments. The working directory is the selected project's root.

```text
    command is an array
      item is "python3"
      item is "tools/build.py"
      item is "two words"
    end array
    test is an array
      item is "python3"
      item is "-m"
      item is "unittest"
    end array
```

Call `"$djinn" build --project "$DIR"` or `"$djinn" test --project "$DIR"`.
Djinn passes literal arguments directly to the program and returns its exit
status. It rejects shell command strings, common shell wrappers and inline
interpreter programs. Executables and scripts are trusted code and inherit
the caller's environment. Review them before use.

## Optional locked recipes

**Rust.** Set `cargoWorkspace is true` inside `build` and supply local
`Cargo.toml` and `Cargo.lock` files. Leave out `command` and `test`.
The explicit verbs run `cargo build --workspace --locked --offline` and
`cargo test --workspace --locked --offline`. Install the toolchain and
populate the dependency cache separately. The target directory is
`.execute/djinn-void/cargo-target/`. Cargo's offline mode applies to dependency
resolution. Build scripts and tests still run as trusted code.

**Python.** Add these fields for offline preparation.

```text
    pythonRequirements is "requirements.lock"
    pythonWheels is "wheels"
```

Each dependency needs an exact `name==version` and one or more
`--hash=sha256:` entries with the actual wheel digests. Include every required
dependency explicitly. The accepted lock subset permits comments and
backslash continuations. URLs, index directives, unpinned ranges, extras and
environment markers are unsupported.

Only `"$djinn" prepare --project "$DIR"` creates the environment. It requires
Python venv support and uses pip in isolated, hash-required, wheel-only mode
with dependency resolution disabled. With `pythonWheels` it uses only the
local directory. Omitting that field allows this explicit command to use
the default package index. The example creates
`.execute/djinn-void/python/sample-app-v1-rc.1/` and refuses to overwrite
an existing environment. Use its `bin/python` explicitly to run a script.
