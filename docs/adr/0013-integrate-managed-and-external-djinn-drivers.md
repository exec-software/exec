# ADR 0013: Keep managed and external builds behind one Djinn entry point

- Status: Proposed
- Date: 2026-12-27

## Context

The starter ships a runnable Djinn bundle. Managed NIL and Rust applications
and existing repositories using an external kit must be able to use the same
bundle. A caller may also need to pass a project flag to the application.

## Decision

Resolve the project once and dispatch according to its manifest. Keep the
CMake and standalone providers beside the invoking bundle. Managed builds
retain the native CI checks described in [ADR 0009](0009-djinn-ci.md).
Keep SDK, tool and application versions independent. Stage and validate
runtime updates before replacing a managed installation, and retain its
previous SDK, web files and receipt under the ignored Djinn work directory.

The bundled VM consumes the first `--`. For the ambiguous leading
`run --project` case, read a bounded prefix of the original Linux argument
list and return only the flag's role. This keeps `run -- --project DIR`
intact even if DIR also happens to contain a valid project.

## Consequences

One checked-in executable can serve both workflows. Refreshing a runtime
requires extra disk space. The argument check depends on readable Linux
procfs until the VM preserves the separator. If the role is unknown, fail
the invocation instead of silently choosing a different project.

## Verification

Run `test_nil_dispatch.py`, `test_install_runtime.py`, `test_ci.py`,
`test_rust.py`, `test_cmake.py` and `test_projects.py` with Python 3
from `.execute/djinn/code/scripts/`. The dispatch tests exercise both
meanings of the flag. The installation tests cover rollback and preservation
of an existing runtime. Run `.execute/djinn.an audit --staged` from the
repository root before publishing the rebuilt bundle.
