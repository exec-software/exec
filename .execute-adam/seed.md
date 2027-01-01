# Seed — Djinn (2026-12-23)

Start with these documents.

1. `docs/charter.md` — what Djinn is and what it refuses to be.
2. `docs/agents.md` — **the rules you are bound by.** Not optional.
3. `docs/roadmap.md` — what is done, what is next, what is deferred.
4. `.execute/djinn-hoard/standards/readme.md` — language and formatting standards.
5. `docs/layout.md` — where everything goes, and the one rule per area.
6. `docs/bootstrap.md` — setup and continuous integration.

The working prompt is `.execute/djinn-runtime/prompts/agent.md`.

## Why this repository exists

Djinn gives maintainers and agents a common way to select projects, check
versions, run builds and tests, and protect the Git index. A project can
start from the kit or use a trusted kit from a separate checkout.

## Windows development

Follow `docs/windows.md` for native PowerShell use or a Linux cross-build.
The Windows executable is generated locally. Keep the Linux CLI intact.
Treat native Git as read-only and use a separate Linux checkout for WSL.

## Disposable development VMs

Read `docs/vm.md`. Keep named VM profiles in the existing project manifest.
Import only trusted local media and tools by digest. Keep host paths and
private material out of the project. Use `djinn vm inspect` before a boot
and `djinn vm verify` for a disposable check. Require a guest event for
readiness. Only the user can authorize other environments or deployments.

## Layout and drivers

The starter ships the command at `.execute/djinn.an` with adjacent providers
in `.execute/djinn/code/scripts/`. Setup checks the existing structure.
The hoard holds the shared documents and standards, the runtime holds local
support tools, and `.execute/djinn-void/` holds generated output. See
`docs/layout.md` for the full layout and tracking rules.

Read the selected `djinn.<name>.nildata` before choosing commands. Follow
`docs/bootstrap.md` for managed NIL and Rust, `docs/cmake.md` for CMake and
its source units, or `docs/projects.md` for an existing project's recipes
and source packages.

## Naming — the cascading scheme

```
exec-<project>[-<area>[-<subsystem>]]
```

NIL Framework uses `exec-nilf` for the root and names such as
`exec-nilf-runtime-freestanding` for units. See `docs/naming.md` for the
full grammar, the registered projects and areas, and how the check runs.

Some existing projects use a closed category list for the area component.
Reconciliation with the general naming scheme remains open.

## The language family

| Name | What it is | Extension |
| --- | --- | --- |
| **Ny** | the core language, C-like surface | `.ny` |
| **Matrix** | the prose language, book/paragraph/sentence | `.matrix` |
| **Goblin** | the Anomalous shell — our PowerShell slot | `.goblin` |

Goblin is the current name for the shell. Earlier design documents may use
`Canticle`, `Matrix CLI` or `Morpheus`. See `docs/adr/0002-goblin-keeps-canticles-surface.md`
for the naming decision and `docs/roadmap.md` for remaining work.

## Formats — not negotiable

| Use | Format | Why |
| --- | --- | --- |
| configuration and settings | **nildata** | NIL-0017: loading a document never evaluates, imports or interpolates anything |
| documentation source | **nilmarkup** | NIL-0037; rendering never executes |
| documentation output | **nilhtml** | the existing page pipeline |
| data storage | **Enigma** | `enigma.records.v1` |

A `.json`, `.yaml`, `.toml` or `.ini` file in a managed project is a finding,
not a style preference. The exceptions are files a foreign tool owns and reads
itself — `Cargo.toml`, `package.json` — which are declared in canon.

**nilmarkup has no parser yet.** The design is merged to `master` in
`exec-nil-framework` as NIL-0037, status Proposed. A merged design record is
not a shipped feature. Until a parser exists, documents are Markdown and the
gate is open; `docs/roadmap.md` tracks the parser as the thing that closes it.
Writing them as Markdown now and converting later is deliberate — the
alternative is no documentation at all, which is the state we are leaving.

## The copyright

The source header uses the founding year and the current end year in Roman
numerals. Follow `.execute/djinn-hoard/standards/profiles/copyright.nildata`.

## Working agreements

After each completed unit of work, commit it, push its working branch and
open a pull request. Update the existing PR for follow-up work on that unit.
Share the link and testing instructions. Follow `docs/agents.md` for checks,
scope and review. Document shared tooling changes in the support project
and its consumer.

Every build gets the next whole number, starting at `v1`. Use `v2` for the
second build, even if the first never shipped. Record test and release
status separately. All Execute applications roll releases through the
managed build server.
Follow `docs/versioning.md` and the application's release plan. Local checks,
packaging and source review do not authorize a deployment.

## Version control with Djinn

Use `djinn vcs` for Git operations and conflict checks. Keep transport inside
the VCS providers. Forge now runs alongside Git. Setup builds the pinned
native tool and verifies the starter's `.exec/refs/HEAD`. A Forge snapshot
reads the audited Git index and stages its native objects for a separate
Git commit. Keep Git for transport and branching. Forge 0.2.0 preserves the
staged executable bit. Verify history and export to a new directory for
recovery checks. Never snapshot the working directory
directly or treat compressed objects as private. See `docs/vcs.md`.

## What is done

Beyond the scaffold: **ADR 0002 is decided and the Goblin front end is built
and passing** — lexer, parser, tagged AST and canonical rendering, in
`exec-nilf/goblin`, 86 checks, verified by running the tool on real
files rather than by reading it. There is no evaluator, so nothing executes
yet. Djinn Home runs independently of Goblin. Use `./djinn home --report`
or `--json` for the local report. Add `--checks` for local run summaries,
versions and tags, or `--packages` for expected local source archives and
CMake install directories. Presence cannot verify the producing revision.
Home reports never qualify releases. Run an action only
on one explicit, trusted project. Only the optional window requires Lambda
and NIL Display. Keep private SDK inputs and the Home build local.
See `docs/home.md` for preparation and controls.

See `docs/roadmap.md` for the honest state of every piece, and never record a
stage as done in this file without having run the artifact — see the standing
rule in `docs/agents.md` about "supported in code" not being "present in the
running system".

## Hard-won facts that shape the design

Inherited from the canon template's seed, each verified there by building and
running rather than by reading. They are reproduced because they *decide
architecture*, and an agent that rediscovers them wastes a day:

- **A natively built NIL tool cannot create or enumerate a directory.** The
  `dir.*` intrinsic family has no native lowering. It *does* work in a VM
  bundle. So anything that walks a tree ships as a VM bundle, anything else
  ships native, and `setup.sh` makes directories in shell.
- **Current NIL supports bounded subprocesses.** Djinn drives nilbuild and
  reads Git blobs through `nil.std.system.process`. Each captured stream is
  capped at 16 MiB. Treat reaching the cap as an incomplete audit.
- **Test the named reference, including all bytes.** Three historical Ny
  tests used inputs different from their RFC labels. Run both VM routes with
  the framework's `crypto_vectors_contract.py --also-bundle`. See the
  [verification record](../docs/security-review-2026-12-25.md). Use
  `notes verify` for count-only authentication, and refresh a Git hook from
  a reviewed bundle after upgrading.
- **The working tree can hide a staged secret.** Check actual Git blobs with
  `audit --staged`. A failed integrity check must never update its baseline.
- **Keep private records outside projects.** Read `docs/vault.md`. Agents
  may list offered actions and request a single approved use. Never ask the
  user to paste values into chat. Credentials, PII, IP and backups stay
  outside Git, project recipes and disposable guests. The operator keeps the
  unlock key separate. See `docs/secrets.md` for legacy notebook recovery.
- **Matrix identifiers fold case, `-` and `_` together.** `ENIGMA_LOG` and
  `enigma-log` are one name and collide.
- **Matrix text has no escape sequences at all.** No `\n`, no `\"`. Use the
  predefined values `newline`, `quote`, `tab` with `plus`.
- **`write_error` emits no trailing newline, and `say` is buffered while it is
  not.** Flush before writing an error or the error prints first.
- **`file.exists` answers false for a directory.**
- **A book named `main` collides with a paragraph named `main`.** Record types
  declared in it resolve to `main::main::main::<type>` and their fields become
  unreachable: "Type ... has no member". Name the book for its path --
  `goblin.main`, as nilweb uses `nilweb.main`.
- **`at` is a reserved word** -- it is the array-index operator (`items at 3`).
  So is `value`. A keyword never contains a separator, so hyphenating escapes
  it, but a parameter named `at` simply cannot be written.
- **Matrix has no `otherwise` operator for a `Result`.** Unwrap with
  `consider outcome / when Result.Ok holding x / when Result.Error holding why`.
- **Division is `over` and modulo is `remainder`**, not `divided by`/`modulo`.
  `shifted right by` and `bitwise and` exist and are clearer for byte work.
- **`write_error` takes `s`, not `message`.**
- **A nildata member name may not contain a hyphen.** It must be an ASCII
  identifier or quoted text, which is the opposite way round from Matrix, where
  hyphens are ordinary in names and fold with underscores. `djinn.execute.nildata`
  shipped with `in-source-debug` and **did not parse at all**; it is
  `inSourceDebug` now, and camelCase is what every other nildata in the estate
  already uses (`includePaths`, `connectionLimit`, `templateRoot`).
  `nil.std.nildata::loads` is how to check one, and a canon file nothing ever
  loaded is a canon file nobody validated.

## Recorded decisions and open work

- [ADR 0002](../docs/adr/0002-goblin-keeps-canticles-surface.md) retains the
  shell's interactive syntax. The remaining rename is on the roadmap.
- The scope of the area vocabulary is still open.
- [ADR 0005](../docs/adr/0005-the-warehouse-root-key-lives-in-the-vault.md)
  covers warehouse key custody. [ADR 0006](../docs/adr/0006-private-notebook-objects.md)
  defines the separate local private key for IP notebooks.
