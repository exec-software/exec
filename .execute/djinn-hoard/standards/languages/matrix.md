# Matrix — the standard

> We own this language, so the standard is ours to set.  It is written from the
> annotated exhaustive source files in `analysis/` per `standards/readme.md`;
> until that annotation lands this records the decisions made while building the
> language and the spec fixture (`spec/language-spec.matrix`), and says so.

Matrix is the prose surface of the NIL Framework: declarations read as sentences,
`begin paragraph ... end paragraph` blocks, and a type checker shared with Ny.
Its formatting is **blocky by design** — the code is meant to look like a
typeset block, and columns align.

## 1. Wrapping and column alignment

Keep complete statements on one line through column 100. Run
`djinn format <file.matrix>` to apply the project's
[Matrix profile](../profiles/matrix.nildata). The `wrapColumn` setting
controls the threshold.

**Record initializers.** When a constructor runs long, break after `with`.
Give each field its own row, with commas between rows. Line up the field
names on the left and put `being` one space beyond the longest name.
The continuation adds four spaces to the existing statement indentation.

```matrix
    variable result as vault-entry-record is build vault-entry-record with
        name            being (parts at 0),
        digest          being (parts at 1),
        wrapped-key     being (parts at 2),
        nonce           being (parts at 3),
        ciphertext-path being (parts at 4)
```

**Return expressions.** In a long `give` chain, align the operands under
the first one. Line up the outer `plus` operators at the ends of the rows.
Keep quoted separators and parenthesized expressions together. The output
of this example is still one line.

```matrix
    give (entry.name plus "|")        plus
         (entry.digest plus "|")      plus
         (entry.wrapped-key plus "|") plus
         (entry.nonce plus "|")       plus
         entry.ciphertext-path
```

The profile enables these rules with `wrapRecordInitializers` and
`wrapGivePlus`. Use `recordContinuationSpaces` to set the extra indentation
from 1 to 16 spaces. Djinn leaves existing multiline expressions, inline
comments and ambiguous nested calls alone. A single long value may exceed
the wrap column.

**Declarations and blocks.** Align wrapped parameters under the first
parameter after `receives`. Align record fields, choice variants and
consecutive similar statements so each column reads down the page.
Use two spaces per block level and no tabs. Align `!!!` comments with
the code they describe.

## 2. Names: context in the name

The house difference, same as every language: **context goes in the name**, the
way it goes in our directories — `project-system-area-section`.

- Books carry the estate context: `nil.std.core`, `djinn.vault`, `spec.language`.
- A paragraph that serves one unit is qualified by that unit when the bare name
  would be ambiguous: `find-project-root`, `entry-digest`.
- Hyphens join the words of one name.

## 3. Visibility

`public` exports; no modifier is private to the book.  There is no third
visibility.

## 4. Errors

`attempt` / `caught` / `recover` / `raise` for the exceptional, with a fault
record named for the failure (`read-fault`), not the operation.

## 5. Copyright

Every source file carries the Execute copyright header with the `(C)` mark, per
`profiles/copyright.nildata`:

```matrix
!!! Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
```

While copyright enforcement is on, a file missing the mark — or carrying the
older mark-less form — is a build failure.

## 6. The spec fixture

`spec/language-spec.matrix` in a managed project is the Matrix feature checklist:
what the formatter, the analyzer and the standards enforcement must handle.  A
feature is supported only once the spec covers it and the tooling does.
