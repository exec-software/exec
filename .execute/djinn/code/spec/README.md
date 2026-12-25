# spec/ — the Ny and Matrix language specifications

Two files, one per language, each a complete survey of that language's features
written as a single program:

- `language-spec.ny` — every Ny feature: modules, annotations, constants and
  type aliases, scalar and compound types, operators, control flow (if/while/
  for/loop/match/switch), enums, structs, traits, classes with inheritance and
  virtual dispatch, generics, function-as-value, faults, properties, Result and
  Option, casting, visibility.
- `language-spec.matrix` — every Matrix feature: books and reading, the
  declaration shape, types (tier one and the `override` machine types),
  bindings, records and choices, control flow (when/repeat/consider/switch),
  value-position branches, classes/contracts/implementations/extensions, faults,
  tuples, queries, annotations and tests, markup.

## What these are for

They are the fixture the language tooling is built and tested against:

- **Default language profiles** — the profiles for each language are defined
  from what these files exercise.
- **CI: run, auto-format, refactor, clean, enforce code standards** — the
  formatter, the refactoring tools, the standards checks and the CI run all use
  these as their subject, so a feature is only "supported" once the spec covers
  it and the tooling handles it.

## They do not have to compile

The files are meant to be **read, modified and extended** — a living reference,
not a build target.  Some constructs illustrate features that need a runtime or
a context these files do not provide, and a few syntax details are deliberately
left for refinement alongside the language.  Treat them as the authoritative
checklist of "what the language can do" that the profiles and the CI tooling
conform to.

## Jetbrains command-line-tools parity

The next step after these is feature parity with the JetBrains command-line
tools (run, format, refactor, clean, enforce standards) for the NIL languages —
the same capabilities, expressed for Ny and Matrix.  These specs define the
surface that parity has to cover.
