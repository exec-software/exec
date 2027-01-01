# Roadmap

What is done, what is next, what is deferred. **Kept current as work happens,
not at the end**, per `docs/agents.md` rule 6. Nothing is recorded as done here
without the artifact having been run — rule 1.

Last updated 2027-01-01.

## Done

| Thing | Evidence |
| --- | --- |
| [Private operations](adr/0024-private-agent-operations.md) | An operator approved one synthetic record for one dedicated program. Separate requester tests covered approval, refusal, expiry and suppressed output. Renamed private headers were blocked in Git. |
| [Disposable development VMs](adr/0023-fission-project-vms.md) | Djinn assembled a Linux guest, ran a guest-side source audit and discarded it. Fission also booted a write fixture twice, Anomalous and an Alpine ISO. Home lists declared profiles. |
| [Rolling build numbers](adr/0022-rolling-build-numbers.md) | New starter manifests begin at `v1`. Setup tests check the shared guides and their generated copies. Automatic numbering remains outside Djinn. |
| [Local packages in Home](adr/0020-djinn-home-packages.md) | Seven disposable projects exercised local package reports. In the Lambda window, cancelling left outputs absent and confirming produced a five-file source archive. Generic projects, both unit drivers and CMake installs ran through Djinn. |
| [Home navigation](adr/0019-djinn-home-performance.md) | Projects and Checks share one audited snapshot. On 24 disposable projects, median first access to Checks fell from 3.54 s to 0.20 s. Both full JSON reports matched the earlier release byte for byte. |
| [Djinn Home](home.md) | The [Lambda window](adr/0017-djinn-home.md) and CLI share project state and [local run history](adr/0018-djinn-home-checks.md). Disposable projects exercised staged check-in, fast-forward, check, build, CI, index scans, version mismatches and tag comparisons. |
| [Review each completed unit](agents.md) | The project seed, runtime prompt, VCS guide and both copies of the agent rules describe the commit, push, PR and testing handoff. |
| [Draft C and GLSL profiles](adr/0016-describe-c-and-compute-shader-sources.md) | The NIL data parser loaded both profiles. The extension lists, layout settings and guide paths matched. Formatter support remains separate. |
| Matrix formatter | The [Matrix profile](../.execute/djinn-hoard/standards/languages/matrix.md) controls record and return-expression wrapping. Ten formatter tests passed. A second pass changed zero of 26 Djinn sources in a disposable copy, and a synthetic vault entry round-tripped as one line. |
| [Shared CI command](adr/0009-djinn-ci.md) | `djinn ci` ran the starter’s native version tests and VM build, a mixed Hivemind/Ny/Matrix application and public Forge 0.2.0 offline. Forge passed 45 ordinary tests with one release-only test ignored. Disposable tests covered both lock formats, staged-only secrets, failure propagation and nondefault Cargo members. |
| Git operations and conflict alerts | [Djinn VCS](vcs.md) passed branch, staged file, review-client, local publish and fast-forward tests. A disposable merge reported unresolved paths, then a pending merge after resolution. Notification delivery used a local stand-in. |
| Public Forge repository | [Forge 0.2.0](https://github.com/exec-software/exec-forge) shipped with a Rust starter, a local build and secret scanning. An anonymous clone matched all 86 reviewed paths. The starter installs directly from the [public commit](https://github.com/exec-software/exec-forge/commit/e324b1e6a2fae54d6a4953f2b6038aa5a73f2f38). |
| Rust build support | Djinn ran locked Cargo check, test, build and run in Forge. The starter's regression suite also verified disposable crates, argument forwarding and refusal of stale lockfiles. |
| Forge snapshots carried in Git | [ADR 0008](adr/0008-forge-local-release.md) records the 0.2.0 pin. Native snapshots now preserve executable flags, including mode-only changes. Two independent 144-file restores matched Git in every byte and mode. All 183 original objects survived the second snapshot. |
| Publication checks | The pinned hook scanned decoded Forge blobs. A removed synthetic credential and an earlier commit message each blocked publication to an empty local mirror. Untracking an old blob while retaining its local copy stopped the next snapshot and preserved the prior tip. |
| Notebook and Ny verification | The [security review](security-review-2026-12-25.md) records the two providers, corrected reference cases, cross-implementation recovery, private file rules and commit checks. |
| Private IP notes in public Git | `notes init/seal/list/open` passed fresh-clone recovery, refused wrong keys and tampered objects, and kept the title, source and key out of Git. See [ADR 0006](adr/0006-private-notebook-objects.md) and [usage](secrets.md). |
| Secret scanning and Git gate | The installed CLI scanned dotfiles, hidden directories, extensionless files, stdin and staged blobs. A real disposable pre-commit hook blocked a staged secret masked by a clean worktree. Read errors, invalid detectors and repeated integrity failures remained blocking. |
| Sample NIL application | A disposable copy passed check, three embedded tests, build and run. |
| [CMake projects](cmake.md) | Djinn configures, builds, tests and stages installs. Source units can be packaged independently. |
| [Existing projects](projects.md) | External kits support inspection, indexed source packages, explicit recipes and optional locked environments. |
| The scaffold: canon, docs, hoard, the `djinn-*` areas | `setup.sh` verifies and reports |
| `djinn.an` builds and dispatches `paths`, `inspect`, `version` | built and run |
| Managed NIL commands | The bundled tool ran an embedded Hivemind test and forwarded arguments to a sample program. A changed tracked file blocked execution, and malformed binary input propagated the compiler failure. |
| Binary Hivemind source integrity | The installed Djinn passed `.execute/djinn/code/scripts/test_hivemind_audit.py`. It hashes raw bytes, detects a one-byte change and keeps the line-based scanner on text files. |
| ADR 0002 — Goblin keeps Canticle's surface | `docs/adr/0002-goblin-keeps-canticles-surface.md` |
| ADR 0005 — the warehouse root key lives in the vault, wrapped by a passphrase | `docs/adr/0005-the-warehouse-root-key-lives-in-the-vault.md`; unblocks the warehouse/seal/vault build-out |
| **Goblin front end** — lexer, parser, tagged AST, canonical rendering | `exec-nilf/goblin`, 86 checks pass, tool runs on real files |
| Goblin's standard and profile | See the [language guide](../.execute/djinn-hoard/standards/languages/goblin.md) and [profile](../.execute/djinn-hoard/standards/profiles/goblin.nildata). |
| **Fixed: the project canon did not parse** | `in-source-debug` -> `inSourceDebug`; `nil.std.nildata::loads` now accepts it |
| **`djinn doc`** — versioned documentation site and API reference | built and run: 9 doc pages, 16 modules, 147 declarations; `doc-manifest.nildata` parses; rerun digest identical |

### Goblin, in detail

The Matrix front end in the `exec-nilf-goblin` unit keeps the shell parser
outside the privileged core. The framework mounts it at `exec-nilf/goblin/`.

- **Lexer** — tokens, escapes, `\u{...}` with surrogate and range refusal,
  `b"..."` byte strings, `snake_case` enforcement, CRLF normalisation,
  comments. Unprintable bytes are *described* in diagnostics, never echoed, so
  a bidirectional override cannot reorder an error message.
- **Parser** — the minimum slice: `let`, `requires`, calls, pipelines, lists,
  records, `invoke`, `preview`, `commit`, `?`, the mandatory `with [...]`
  clause, and pipeline continuation across line breaks.
- **AST** — a flat arena with integer edges, because a Matrix record cannot
  hold a field of its own type.
- **Verified** by running it: `goblin check samples/01-read-only.goblin`
  parses the architecture spec's own example program, 34 nodes, exit 0; a
  faulty program reports `file:line:column: complaint` and exits 2.

### Documentation, in detail

Built under `.execute/djinn/code/src/djinn/doc/`, in Matrix, one self-contained
artifact (a source-line scanner, not a compiler link).

- **`djinn.doc.model`** — doc/api record shapes, project canon reader,
  `doc-manifest.nildata` writer/reader (`djinn.doc.manifest.v1`), version-directory
  enumeration, recursive source file walker.
- **`djinn.doc.markdown`** — Markdown to HTML: headings with slug anchors,
  fenced code, inline code/emphasis/links (`.md` links rewritten to `.html`),
  lists, blockquotes, pipe tables, rules, raw HTML passthrough.
- **`djinn.doc.api`** — scans `.matrix`/`.mat` and `.ny` sources for public
  declarations (functions, records, classes, choices, fields, variants, structs,
  enums, types, constants), keeping signatures verbatim and attaching
  `@doc(...)` / `note doc` text; groups declarations into modules.
- **`djinn.doc.site`** — renders a static site in the Lambda field style:
  `djinn doc [--out <dir>]` writes `<out>/assets/{lambda.css,doc.css}` and
  `<out>/<safe-version>/{index.html,<doc pages>.html,api/index.html,api/<module>.html,doc-manifest.nildata}`.
  Default output root is `.execute/djinn-void/doc`.
- **Verified by running**: `djinn.an doc` produced 9 document pages, 16 API
  module pages and 147 declarations; the manifest's `docsDigest`, `apiDigest`
  and `siteDigest` are stable across reruns; `load-versions` reads it back;
  `djinn inspect` still reports conforming. Markdown and raw HTML documents
  render today; nildata-formatted documents are not rendered yet.

## Next

1. **Name resolution** for Goblin. Distinguish a field projection from a
   qualified function or rite name. Report ambiguity at compile time.
2. **Type checker**, then the **effect checker** and rite schemas. The
   authority forms are parsed but nothing yet checks that a presented binding
   was declared in `requires`.
3. **Evaluator** — immutable `let`, pure calls, pipelines, `?` propagation.
   Nothing executes today.
4. **Djinn Home** is the entry point for the full Djinn workflow. Reuse the
   project selection and load details on demand as release, Forge
   and review tools arrive. Keep hosted CI opt-in and distinguish local
   runs from remote results. Keep notebook contents out of workspace scans.
   Shared CMake units need a parent build identity before Home can attribute
   results to them.

5. **Windows parity** follows [ADR 0021](adr/0021-djinn-windows.md).
   Finish the native Git write gates, Forge validation, owner-only run
   storage, dependency preparation and the NIL Display Windows backend.
   Verify the Windows lane before starting macOS.
6. **Development VM follow-up.** [Fission sessions](vm.md) now return
   lifecycle and readiness events. Define an explicit, bounded handoff
   for declared guest artifacts and reports. Qualify a prepared Windows
   build guest separately. Keep host accounts and credentials out of it.

## Owed to other projects

Track shared changes in the relevant support project and record the effect
on Djinn in this roadmap.

- **Forge migration.** Qualify branch, tag and history mapping. Compare
  recovery across providers and retain Git transport until those checks pass.
- **Goblin grammar.** Align the grammar and examples with the rule in
  `goblin/docs/grammar.ebnf`. A call may take a positional argument only
  when it is the sole argument. Apply the naming decision in ADR 0002
  to the remaining references to Canticle.
- **A nildata validation gate.** `djinn.execute.nildata` shipped unparseable
  and nothing noticed, because nothing ever loaded it. `djinn inspect` should
  run `nil.std.nildata::loads` over every `.nildata` in a managed project and
  fail on one that does not parse. A canon file nobody validates is not canon.

## Deferred, with the reason

- **`nilmarkup` as documentation source.** NIL-0037 is merged as Proposed and
  **has no parser**. Documents stay Markdown and the gate stays open. This is
  recorded in `.execute-adam/seed.md`.
- **Enigma storage and migration.** The IP notebook uses independent,
  content-addressed encrypted objects. The Enigma database adapter, migration
  of prior vaults, multi-recipient sharing, key rotation and rollback protection
  remain open. Get an independent review of the format and implementation
  before entrusting sensitive production material to the new notebook.
- **Build system migration.** The shared entry point covers managed NIL,
  Rust and CMake projects. Existing projects can opt into explicit recipes.
  Compare each application's dependencies, checks, build products and
  supported platforms before retiring its previous build. Cross-repository
  package ordering and release orchestration remain open.

## Deprecated web dashboard

The earlier `nil-web` demonstration served a request and passed 1,128 checks.
It remains available for compatibility. New dashboard work belongs in Djinn Home.
Use an SDK with `read_rooted_snapshot`, `from_bytes` and the `webview.v1`
intrinsics. The proposed Enigma shard size is 10 MB. The adapter is pending.
