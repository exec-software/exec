# Roadmap

What is done, what is next, what is deferred. **Kept current as work happens,
not at the end**, per `docs/agents.md` rule 6. Nothing is recorded as done here
without the artifact having been run — rule 1.

Last updated 2026-12-24.

## Done

| Thing | Evidence |
| --- | --- |
| The scaffold: canon, docs, hoard, the `djinn-*` areas | `setup.sh` verifies and reports |
| `djinn.an` builds and dispatches `paths`, `inspect`, `version` | built and run |
| ADR 0002 — Goblin keeps Canticle's surface | `docs/adr/0002-goblin-keeps-canticles-surface.md` |
| **Goblin front end** — lexer, parser, tagged AST, canonical rendering | `exec-nil-framework/goblin`, 86 checks pass, tool runs on real files |
| The dashboard's shared password, generated and sealed | `exec-corp-vault/documents/`, verifier reproduced by Matrix |
| Goblin's standard and profile | `standards/languages/goblin.md`, `profiles/goblin.nildata`, both parse |
| **Fixed: the project canon did not parse** | `in-source-debug` -> `inSourceDebug`; `nil.std.nildata::loads` now accepts it |

### Goblin, in detail

Built in `exec-nil-framework/goblin/`, in Matrix, per ADR 0010's own
instruction that the shell's parser lives outside the privileged core.

- **Lexer** — tokens, escapes, `\u{...}` with surrogate and range refusal,
  `b"..."` byte strings, `snake_case` enforcement, CRLF normalisation,
  comments. Unprintable bytes are *described* in diagnostics, never echoed, so
  a bidirectional override cannot reorder an error message.
- **Parser** — the minimum slice: `let`, `requires`, calls, pipelines, lists,
  records, `invoke`, `preview`, `commit`, `?`, the mandatory `with [...]`
  clause, and pipeline continuation across line breaks.
- **AST** — a flat arena with integer edges, because a Matrix record cannot
  hold a field of its own type. This is also the shape ADR 0010's canonical
  machine form wants.
- **Verified** by running it: `goblin check samples/01-read-only.goblin`
  parses the architecture spec's own example program, 34 nodes, exit 0; a
  faulty program reports `file:line:column: complaint` and exits 2.

## Next

1. **Name resolution** for Goblin — distinguishing a field projection from a
   qualified function or rite name. ADR 0010 requires ambiguity to be a
   compile-time error, never a runtime search.
2. **Type checker**, then the **effect checker** and rite schemas. The
   authority forms are parsed but nothing yet checks that a presented binding
   was declared in `requires`.
3. **Evaluator** — immutable `let`, pure calls, pipelines, `?` propagation.
   Nothing executes today.
4. **The Djinn dashboard**, which the owner put behind Goblin. Groundwork
   verified but not built: see below.

## Owed to other projects

Per the standing cross-repo fix authority (`docs/agents.md` rule 2), these are
fixes to make in the support repo and document, not to work around here.

- **`exec-anomalous` ADR 0010 contradicts itself on arguments.** Its EBNF is
  `argument = identifier, ":", expression` with no positional form; its own
  prose writes `path("./src")`, `duration("250ms")`, `byte_size("8 MiB")`.
  Goblin resolved it with a stated rule — *a call may take one positional
  argument, and only when it is the only argument* — recorded in
  `goblin/docs/grammar.ebnf`. **The correction is owed back to ADR 0010.**
- **~30 files in `exec-anomalous` still say Canticle** for the Goblin slot.
  ADR 0002 decides the rename; performing it is outstanding and mechanical.
- **A nildata validation gate.** `djinn.execute.nildata` shipped unparseable
  and nothing noticed, because nothing ever loaded it. `djinn inspect` should
  run `nil.std.nildata::loads` over every `.nildata` in a managed project and
  fail on one that does not parse. A canon file nobody validates is not canon.

## Deferred, with the reason

- **`nilmarkup` as documentation source.** NIL-0037 is merged as Proposed and
  **has no parser**. Documents stay Markdown and the gate stays open. This is
  recorded in `seed.md` and is not a choice being re-made here.
- **The native webview window for the dashboard.** `nil-webview`'s provider
  needs GTK4 and WebKitGTK 6.0 development packages, and **neither is
  installed on this machine** — `pkg-config` reports both missing, and
  `build/native/` does not exist. Installing them needs root:
  `sudo apt install libgtk-4-dev libwebkitgtk-6.0-dev`. Until then the
  dashboard's surface is an ordinary browser against the local server.
- **Vault encryption at rest.** Blocked on **ADR 0005 — where the vault's root
  key lives.** `enigma.records` stores bodies *plaintext* by its own README, so
  Enigma is not itself the answer. Until 0005 closes, secrets live in
  `exec-corp-vault` at mode 600 and the repository holds only non-reversible
  verifiers.

## Dashboard groundwork, verified

Measured on this machine so the next session does not re-derive it:

- **`nil-web` works.** 1,128 checks pass, and the demonstration server answered
  a real request on `127.0.0.1:8099`. It needs an SDK with
  `read_rooted_snapshot` and `from_bytes`.
- **The published SDK at `exec-nil-framework/sdk` (1.0.0) is too old** — it has
  neither. The SDK that works is
  `.sdk.store/versions/5931094a...` (2026-11-21), which also carries the
  `webview.v1` intrinsics. Point `NIL_SDK` at it.
- **Pure-Matrix SHA-256 costs ~1.5 ms a round** under the interpreter
  (1000 rounds = 1.50 s). A 150-round salted verifier is 0.26 s, which is what
  a sign-in can afford.
- **Sharded Enigma storage, 10 MB a shard**, is the owner's requirement for
  GitHub. Not yet built.
