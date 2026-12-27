# ADR 0012: Use a standalone project manifest and explicit recipes

- Status: Proposed
- Date: 2026-12-27

## Context

Many existing repositories have no CMake project or embedded kit. A library,
a training project and a Cargo workspace may each have a different license,
layout and release process. An initial inspection must leave them intact.
It must also be possible to prepare a source package without starting
training, downloading dependencies or running an application.

## Decision

Add `project` and `project-unit` drivers beside the existing CMake drivers.
Keep one Matrix entry point, the bundled NILData parser and the external
kit's Python providers. Read the existing manifest in place. License and
version files are optional, explicitly named project inputs. Inspect and check
validate the declarations without running recipes or writing project files.

Package only selected regular files that match the Git index. Verify the
copied bytes against the indexed object IDs before archiving. Use normalized
modes and deterministic ordering. Keep the existing CMake export behavior
for projects that already rely on it.

A build or test is one explicit argument vector run in the project directory.
A Cargo workspace can opt into locked offline builds and tests. A separate
Python prepare operation requires hashed pins and creates a fresh environment.
A local wheel directory supports disconnected preparation.

## Consequences

Existing repositories can adopt the kit one manifest at a time. Contributors
must stage selected files first. A checkout with line-ending conversion or
smudge filters can differ from the indexed bytes and fail packaging. Package
submodules independently. An offline Cargo build needs a populated cache.
Python lock authors must include transitive dependencies. Programs run with
the caller's permissions, so the user must trust any recipe they invoke.

## Credential preflight

Scanning existing repositories also covers test fixtures and documentation.
The short provider prefix `sk-` can occur inside a word such as `task-bound`.
Require a non-alphanumeric boundary on its left. Preserve the prior block's
context when a streaming read splits that word.

A Rust redaction test uses the fixed display text `private-display-value` as
its first local binding. Recognize only that exact marker in that test
context and continue checking subsequent assignments. A different value,
a production binding or a second credential still fails. No path or file
type is exempted from the scan.

In JavaScript and TypeScript, identify unquoted member references in
declarations and object fields. A conditional's colon separates alternatives,
and a translated password caption is a label when a matching username label
immediately precedes it. Restrict that case to known captions. A quoted
credential value in an ordinary object still triggers the check.

The Matrix form parser example uses an encoded ampersand between two letters.
The encoded sample crosses the detector's minimum length even though the
decoded fixture has three bytes. Recognize that exact form example only in
the request construction and expected-body expression. Other encoded values,
command arguments and configuration files retain the regular checks.

## Verification

Follow the [standalone project guide](../projects.md). From a kit checkout
with Git, Python venv support, Rust, CMake and a C++ toolchain, run the
offline suites with the following commands.

```sh
set -e
for suite in .execute/djinn/code/scripts/test_*.py; do
    python3 -I -B "$suite"
done
```

The CLI fixtures check an existing private license, matching standalone and
mounted archives, an unstaged edit, a redacted credential finding, independent
commands and failure propagation. They also build and test a local Rust
workspace and install a synthetic hashed Python wheel. Check that the Rust
tests ran on a host with Cargo and rustc available.
The scanner suite covers the two reported false positives at read boundaries
and checks that nearby synthetic credentials are still detected and redacted.
It also checks translated captions, typed fields, member expressions,
conditional input labels and the encoded form fixture against literal
credentials in the same kinds of files.
