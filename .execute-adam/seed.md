# Seed — Djinn (2026-12-23)

Read this before anything else. It exists so a fresh agent can reconstruct the
whole picture after a token cutoff, and so a human can stop re-explaining the
same five things.

Then read, in order:

1. `docs/charter.md` — what Djinn is and what it refuses to be.
2. `docs/agents.md` — **the rules you are bound by.** Not optional.
3. `docs/roadmap.md` — what is done, what is next, what is deferred.
4. `standards/readme.md` — the coding standards and how they are enforced.
5. `docs/layout.md` — where everything goes, and the one rule per area.
6. `exec-anomalous-canon-template/seed.md` — the prior art this supersedes.

Two prompts exist to be pasted rather than read: `prompts/agent.md` (working in
a managed project) and `prompts/migrate.md` (converting a directory to this
format).

## Why this repository exists

Nathan's words, 2026-12-23, lightly edited:

> I'm sick of having to go explain the versioning scheme, or the new
> open-source layout, or the project repo, or our workflow with secret
> checking and using Matrix tools, etc.

That is the problem. Not "we need a build tool". Every Execute project has a
slightly different answer to the same questions, every new agent session
re-derives them, and the answers live in whichever chat happened to produce
them. **Djinn is the single managed pipeline that holds those answers and
enforces them**, in every repository, for every language, for humans and
agents alike.

The second problem is that we build with CMake here and SCons there and a
hand-rolled shell script somewhere else. One consistent build system.

## The shape

A project is a **root repo** that is cloned, after which **one script runs**
and a **`.djinn/` folder** appears. From that moment the project is *managed*:
Djinn owns its build, its documentation, its secrets, its naming, its version
number, and its audit trail. The comparison is Unreal Build Tool or a JetBrains
project — **in concept, not in practice**. We are not cloning their design.

```
exec-<project>/                  the root repo  ("A")
├── .djinn/                      the Execute runtime  — the managed pipeline
│   ├── canon/                   this project's declared form
│   ├── origin/                  SOURCE for tools / supporting tools  (never a binary)
│   ├── toolchain/               installed, versioned tool builds
│   ├── temp/                    managed temp  — ALL build output lands here
│   ├── devnull/                 the void  — temp clones, scratch, trash
│   ├── vault/                   sealed secrets  (Enigma store)
│   ├── audits/                  the audit trail  — everything we do
│   └── logs/                    internal logs  (the runtime's own)
├── code/                        the project's own source
├── docs/                        the project's documents
├── libs/                        libraries depended on and built against
├── logs/                        the project's own logs
└── standards/                   inherited, verified against upstream
```

`docs/layout.md` is the authority on this, including the one rule that governs
each area. Two are easy to get wrong and both are enforced: **`origin/` holds
source and never a binary**, and **all build output goes to `temp/`**.

`exec-djinn-map` is the **root repo that is cloned to start a project** — the
map of the estate. It is public. This repository, `exec-djinn`, is the tool.
Both may be public, as may any support tool we build off.

## Naming — the cascading scheme

```
exec-<project>-<area>-<subsystem>
```

Enforced, not suggested. `exec-nil-framework-web-runtime` is well formed.
`exec-webthing` is not. See `docs/naming.md` for the full grammar, the
registered projects and areas, and how the check runs.

Note the live tension, recorded rather than hidden: `exec-anomalous` already
uses `exec-anomalous-<category>-<name>` from its ADR 0172, where *category* is
a closed set (`vessels`, `applications`, `grimoire`, `canon`). The cascading
scheme generalises it — *area* is the same slot as *category*. Reconciling the
two is **ADR 0003**, open.

## The language family

| Name | What it is | Extension |
| --- | --- | --- |
| **Ny** | the core language, C-like surface | `.ny` |
| **Matrix** | the prose language, book/paragraph/sentence | `.matrix` |
| **Goblin** | the Anomalous shell — our PowerShell slot | `.goblin` |

**Goblin is official as of 2026-12-23** and the name is deliberate: it was the
first pseudo-language Nathan wrote in middle school. It replaces two earlier
names, and both are retired:

- **"Matrix CLI"** and **"Morpheus"** — working names used in conversation.
- **"Canticle"** — the generated name in `exec-anomalous` ADR 0010, which is
  the *same language slot*: the typed, capability-explicit command language for
  Anomalous. ADR 0010 and roughly thirty files across `exec-anomalous` still
  say Canticle. Renaming them is **ADR 0002**, and the work is tracked in
  `docs/roadmap.md`.

The old `exec-goblin` — a Rust agentic IDE workspace — is **gone**. The name is
recycled with the owner's explicit say-so. Its tree is preserved rather than
deleted, per the standing "nothing is fully retired" principle.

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

Changed 2026-12-23 to Roman numerals, by the owner:

```
Copyright MMVIII - MMXXVI Execute Software.  All rights reserved.
```

Two spaces after the period: house style. **MMVIII is 2008**, the founding
year carried forward from the existing license, and the end year is recomputed
each year. The owner's note asked for "XXIII - MXIII", which reads as shorthand
(XXIII is 23 and MXIII is 1013); the full computed form was chosen and
confirmed. Every source file carries it. `standards/profiles/copyright.nildata`
is the one place it is defined, and `djinn inspect` enforces it.

## Standing rules, written down so nobody asks again

Both granted by the owner on 2026-12-23 and both now permanent. They are
restated in full in `docs/agents.md`, which is the enforced copy.

1. **Cross-repo fix authority.** If work here exposes a gap in a support
   project — the NIL STL missing something generic, something wrong with
   Enigma, something that needs extending — **fix it. Do not ask. Document
   it.** Every Execute project plays off every other, they are developed
   together, and each is a live test of the rest. That is how we find the
   weaknesses we would never have spotted and the problems we did not know we
   had.
2. **Commit and push often; always a pull request and a code review.** If a
   merge issue turns up, handle it. **No surprises when it comes time to
   review.**

## Version control — Git now, Forge later

**Forge is the official version control of Execute and Anomalous**, and it does
not exist yet. Git is what we use today. Djinn is built so that this is a fact
about a *backend* and not a fact about the tool: every command that touches
version control goes through the VCS abstraction, and **nothing shells out to
`git` directly**. A Git→Forge migration is expected, and one shortcut at a time
is how it becomes impossible. See `docs/vcs.md`.

## What is done

Beyond the scaffold: **ADR 0002 is decided and the Goblin front end is built
and passing** — lexer, parser, tagged AST and canonical rendering, in
`exec-nil-framework/goblin`, 86 checks, verified by running the tool on real
files rather than by reading it. There is no evaluator, so nothing executes
yet. The Djinn dashboard sits behind Goblin at the owner's direction.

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
- **NIL has no subprocess intrinsic at all.** No `process.*`, `exec.*` or
  `command.*`. One NIL tool cannot invoke another. Shell scripts are the
  bridge, and a tool that names a command it cannot perform must exit 1 saying
  so rather than printing a description of work it did not do.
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

## Open questions

1. ~~**Does Goblin keep Canticle's surface?**~~ **Answered 2026-12-24 — it
   does.** `docs/adr/0002-goblin-keeps-canticles-surface.md` is Accepted:
   Goblin is Canticle renamed, keeping `snake_case`, `|>`, K&R braces and
   mandatory named arguments, because the slot is interactive-first and a
   prose surface fails at a prompt. The front end is built against that
   decision and its tests pass. What remains of ADR 0002 is the mechanical
   rename of ~30 files in `exec-anomalous`.
3. **Does the area vocabulary stay open?** See ADR 0003 above.
4. **Where does the vault's root key live?** The whole vault design depends on
   it and it cannot live in the repository. ADR 0005.
