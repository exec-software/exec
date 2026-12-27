# ADR 0011: Build CMake projects and independently versioned source units through Djinn

- Status: Proposed
- Date: 2026-12-27

## Context

The NIL SDK must be able to build its first compiler using the host C++
toolchain. Several components share that build and test suite while shipping
as independent repositories. Requiring a compiler, a full kit or a second
build graph in every repository makes bootstrap and release testing harder.
A command dispatch fallthrough could also hide a failed tool behind a later
command's exit status.

## Decision

Select `cmake` or `cmake-unit` in the project's NILData build section.
The parent lists relative mounts. Units own their name, version, optional
target and test filter, and an explicit list of source package inputs.
One version file preserves the spelling required by the existing build.
Keep the flat tool layout in the SDK and support both flat and source-tree
SDK discovery for native NIL commands.

The Matrix bundle reads NILData and runs a Python standard-library adapter
shipped beside the bundle. The adapter checks source inputs before starting
CMake and checks staged output before replacing a package. CTest must select
at least one test. CI and packaging compare submodule revisions to the
parent's index. Dispatch returns the selected command's status directly.

## Consequences

The existing CMake project keeps ownership of target dependencies, tests
and installation. Detached releases are reproducible with the same inputs
and toolchain. The Linux adapter adds Python and relies on procfs to locate
its files. Parent builds still need CMake. A scoped test can require a full
build for its helper executables. The revision check cannot certify a clean
working tree. Release jobs must start from reviewed sources.

## Verification

Follow the [CMake guide](../cmake.md). From a clean kit checkout, run the
offline tests with a local C++ compiler, CMake, CTest, Git and Python.

```sh
scripts=.execute/djinn/code/scripts
python3 -I -B "$scripts/test_cmake.py"
python3 -I -B "$scripts/test_cmake_audit.py"
python3 -I -B "$scripts/test_nil_dispatch.py"
```

Check the installed executable, compare repeated unit archives, and confirm a
missing test, mismatched gitlink or synthetic credential returns failure.
Verify that a failing NIL driver returns its original status to the caller.
