# ADR 0002: Goblin keeps Canticle's surface, and Canticle is renamed to Goblin

- Status: Accepted
- Date: 2026-12-24
- Supersedes the naming half of `exec-anomalous` ADR 0010 (Proposed)

## Context

`seed.md` records Goblin as official from 2026-12-23 — the Anomalous shell, our
PowerShell slot, extension `.goblin` — and names two things that were left open:

1. Roughly thirty files across `exec-anomalous` still say **Canticle**, the
   generated name from its ADR 0010, for *the same language slot*.
2. Open question 1: **does Goblin keep Canticle's surface?** ADR 0010 specifies
   ASCII `snake_case`, explicit call arguments, `|>` for pure transformations
   and K&R braces. "Matrix-inspired" suggests a prose surface instead. The seed
   states the problem exactly: *these are different languages wearing one name.*

Nothing downstream can start until (2) is answered, because the answer is the
lexer. The owner directed Goblin be built before the Djinn dashboard, which
makes this the first thing to settle.

## Decision

**Goblin is Canticle, renamed.** The surface specified in `exec-anomalous`
ADR 0010 and `specs/languages/canticle.md` is adopted unchanged in substance:
ASCII `snake_case` identifiers matching `[a-z_][a-z0-9_]*`, qualified names
joined with `.`, explicit named call arguments, `|>` for structured pure
transformations, K&R braces, `//` line comments, and double-quoted strings with
no interpolation of any kind.

Three things change, and all three are surface spelling rather than semantics:

- the language is **Goblin**;
- scripts are `.goblin`, not `.cant`;
- the version declaration is `goblin 0.1`, not `canticle 0.1`.

The type vocabulary, the effect classes, `invoke` / `preview` / `commit`, the
`with [...]` authority clause, the `requires` block, `?` propagation and the
canonical machine form are carried over as specified. `specs/languages/canticle.md`
remains the detailed architecture; `goblin/` carries the grammar and the
Goblin-named spec, and the Canticle document is retained rather than deleted,
per the standing rule that nothing is fully retired.

## Why not the prose surface

Matrix's prose surface is genuinely better for its own job and would be wrong
for this one, for a reason that has nothing to do with taste:

**Goblin is typed at a prompt.** Matrix is designed for programs that are
*read* — `receives x as number returns number begin paragraph` is excellent in a
file somebody maintains and unusable as a command line. The PowerShell slot is
interactive first; a surface whose shortest useful command is a sentence is a
surface nobody reaches for, and the fallback when a shell is too verbose is the
POSIX shell we are trying to replace.

Three supporting reasons, in order of weight:

1. **The design already exists and is specific.** ADR 0010 plus a 711-line
   architecture spec cover the type model, effect rules, threat boundaries and
   machine form. Choosing a prose surface discards a considered design and
   replaces it with one that has had none of that scrutiny.
2. **`|>` is load-bearing.** A shell's defining operation is composing a
   pipeline. Matrix has no pipeline operator and adding a prose spelling of one
   would be a worse `|>`.
3. **It makes the rename cheap.** Keeping the surface turns thirty-odd files of
   Canticle references into a mechanical rename. Changing the surface turns them
   into a rewrite, and the rename was the reason this ADR number was claimed.

## What "Matrix-inspired" keeps

The phrase is honoured where it costs no keystrokes, and these are the parts of
Matrix that were worth borrowing anyway:

- **Named arguments are mandatory**, which is already ADR 0010's rule and is the
  thing that most makes Canticle read like Matrix: `fs.list(at: ..., include_hidden: false)`
  is a sentence with brackets.
- **No implicit anything** — no word splitting, no globbing, no interpolation, no
  truthiness, no coercion. Matrix's explicitness is the shared principle, and it
  survives the change of spelling intact.
- **Diagnostics are prose**, in Matrix's register rather than a C compiler's.

What is deliberately *not* borrowed is the block vocabulary: no `begin paragraph`,
no `book`, no word operators in place of symbols.

## Consequences

- Goblin's frontend can be written now, because its token set is decided.
- `exec-anomalous` carries ~30 stale Canticle references. They are a mechanical
  rename, tracked in `docs/roadmap.md`, and are **not** done by this record.
- `exec-anomalous` ADR 0010 stays Proposed and keeps its own status. This record
  does not ratify Canticle's semantics for Anomalous; it adopts its surface for
  Goblin. If ADR 0010 changes its type or effect model, Goblin follows it or
  forks with a new ADR saying so.
- Reversible while Goblin is pre-1.0. The surface is a lexer and a parser, not a
  corpus — there is almost no Goblin source in existence to migrate, which is
  precisely why the decision is cheap to take now and expensive to defer.

## Alternatives considered

**A prose surface in Matrix's style.** Rejected above: it fails the interactive
test, discards a specified design, and has no pipeline operator.

**Two surfaces over one AST**, prose for files and terse for the prompt. This is
seductive and was rejected on the same grounds the seed names — two languages
wearing one name. It doubles the frontend, doubles the diagnostics, and makes
every piece of documentation ask which spelling it is written in. A formatter
that renders one tree two ways can be added later if the need is ever real; that
is a strictly smaller commitment than two parsers.

**Defer until Anomalous ratifies ADR 0010.** Rejected because it blocks Goblin
behind another project's proposed record indefinitely, and because the surface
is the cheapest part of the design to revisit.
