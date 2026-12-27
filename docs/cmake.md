# Build a CMake project with Djinn

Use a reviewed checkout on x86-64 Linux with Python 3.9 or later, Git, a C++
compiler, CMake and CTest. The tests here used CMake 3.28. Keep the bundle
`.execute/djinn.an` and its sibling `djinn/code/scripts/` directory together.
Djinn reads NILData itself so the SDK can build its first compiler on the host.

## Describe the parent

For a root `CMakeLists.txt` and a unit mounted at `framework/calc`, save
this as `djinn.sample-suite.nildata`.

```text
nildata 1
object
  schema is "djinn.project.v1"
  name is "sample-suite"
  version is "v1.0.0"
  build is an object
    driver is "cmake"
    units is an array
      item is "framework/calc"
    end array
  end object
end object
```

Store `1.0.0` in **one** root file named `VERSION`. This keeps CMake's
version reader working on case-insensitive filesystems. If the starter
already has a lowercase `version`, rename it through a temporary name and
update the contents. Use one `LICENSE` or `license` naming Execute Software.
Keep the starter policy in `djinn.execute.nildata` if present. Use one
application manifest per directory. Omit `units` for a single project.

## Describe a source unit

Save this as `framework/calc/djinn.sample-calc.nildata`. Put `v1-rc.1` in
`framework/calc/version` and include the unit's own license. Names use
lowercase letters, digits and separating hyphens. The child version advances
independently. A unit needs neither a copy of Djinn nor its own CMake project.

```text
nildata 1
object
  schema is "djinn.project.v1"
  name is "sample-calc"
  version is "v1-rc.1"
  build is an object
    driver is "cmake-unit"
    target is "answer"
    testRegex is "^calc[.]"
    packageFiles is an array
      item is "src"
      item is "readme.md"
    end array
  end object
end object
```

Use the parent project's actual target and CTest names. Omit `target` to build
the default targets and `testRegex` to run all tests. Paths in `packageFiles`
are regular files or directories relative to this unit. Declare every source
or document the consumer needs. Djinn includes the manifest, version and
license automatically.

## Run the commands

Run these from the parent checkout. A separate kit can use an absolute
`--project DIR`. With no selector Djinn looks for the nearest managed project
at or above the working directory.

```sh
djinn="$PWD/.execute/djinn.an"
"$djinn" inspect
"$djinn" check
"$djinn" build --project framework/calc
"$djinn" test --project framework/calc
"$djinn" ci
"$djinn" package --project framework/calc
"$djinn" package
```

| Command | Work performed |
| --- | --- |
| `inspect` | Check identity and version, then scan source inputs for credentials. At the root, resolve declared units and check the embedded kit layout when present. |
| `check` | Inspect and configure Release with testing enabled under the parent's `.execute/djinn-void/cmake/`. |
| `build` | Configure and build the selected target or the default build. |
| `test` | Configure, build the parent including test helpers and run CTest. An empty selection fails. |
| `ci` | Check submodule revisions and run the test workflow. |
| `package` | Stage the root install or create a source archive for one unit. This command does not run tests or publish anything. |

Initialize submodules before running the commands. For `ci` and `package`,
a mounted Git submodule's HEAD must match its gitlink in the parent's index.
This checks the revision only. Use a clean checkout for release builds.

A detached unit supports `inspect` and `package`. Building and testing require
an enclosing parent that lists the mount. In a unit with its own Git metadata,
explicit inputs and identity files must be tracked. Selecting a directory
includes its tracked files using current working contents. In an exported
tree all selected files are eligible. Review that tree first. Source packages
reject links, hidden files and common private or generated files. Ignore
`/.execute/djinn-void/` in each standalone repository.

## Find the results

The parent uses `cmake --install` under
`.execute/djinn-void/packages/sample-suite-v1.0.0/`. The default
`CMAKE_INSTALL_BINDIR` is `.` so SDK tools can stay flat. The project's own
install rules control the final layout. Use relative install destinations.

The unit writes a staged directory and `sample-calc-v1-rc.1.tar.gz` under
`framework/calc/.execute/djinn-void/packages/`. Each archive member starts
with `sample-calc-v1-rc.1/`. Entries are sorted and use normalized timestamps,
owners and file modes. Executable files keep their execute permission.

## Scope of the preflight

Run builds only from trusted sources. CMake code, tests and install rules
execute on the host. Djinn checks recognizable credential patterns in text,
including hidden files and mounted sources. It reports the type and location
without printing the matching line. It skips Git metadata, managed output
and runtime caches, a configured top-level `build/` and recognized binary
formats. Text inputs over 64 MiB fail the check. It does not examine history
or unpack binary assets. Review the files and installed output before release.
