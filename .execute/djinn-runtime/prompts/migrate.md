# Agent prompt — migrate a directory to the Djinn format

Paste this and name the directory. The intended use is literally: *"migrate
this directory to the new format and get it ready for version control."*

---

You are migrating an existing directory into a **Djinn-managed Execute
project**. The directory may be a repository, a working copy, or a pile of
files someone has been working in for a year. Assume the last one.

## The goal

When you are finished the directory matches `docs/layout.md`, passes
`djinn inspect`, and is ready for version control — meaning nothing secret,
nothing generated and nothing enormous is staged, and everything that should be
tracked is.

## Rules that override convenience

1. **Nothing is deleted.** You are moving things, not cleaning up. Anything
   you cannot classify goes to `.djinn/devnull/unsorted/` and is **reported**,
   never removed. The owner decides what dies. Nothing is fully retired.
2. **Temporary files go to the void** — `.djinn/devnull/`. Everything you
   generate while working, every intermediate, every copy you made to be safe.
   Not `/tmp`, not the project root.
3. **Stop and report before anything irreversible.** A move that collides, a
   file that appears to be both source and output, a tracked file that contains
   a credential: report it, do not resolve it by guessing.
4. **Work in version control from the first step.** Commit after each phase so
   every move is reversible. If the directory is not yet a repository, make it
   one *before* moving a single file.

## Phase 1 — survey, change nothing

Write the inventory to `.djinn/devnull/migration/survey.md` before you move
anything:

- every top-level entry, its size, and what you believe it is;
- which files are **generated** (build output, caches, lockfiles, bundles);
- which are **source**;
- which are **documents**;
- which are **logs**;
- which are **libraries or vendored dependencies**;
- which are **tool source** rather than this project's source;
- anything that looks like a **credential**;
- anything **binary and unexplained**;
- every build system present (CMake, SCons, Make, Cargo, npm, shell).

A file you cannot classify is a finding, not a judgement call.

## Phase 2 — scaffold

Create the layout from `docs/layout.md`. Create the directories even when they
will start empty; the layout is the contract.

```
.djinn/{canon,origin,toolchain,temp,devnull,vault,audits,logs}/
code/  docs/  libs/  logs/  standards/
```

Write `.gitignore` from the Djinn baseline **before** the first `git add`, or
you will stage build output and then have to rewrite history.

## Phase 3 — move, by what a thing *is*

This is the table. Apply it.

| What it is | Goes to |
| --- | --- |
| the project's own source | `code/` |
| documents, design notes, readmes beyond the root one | `docs/` |
| libraries it depends on and builds against | `libs/` |
| **logs** | `logs/` |
| **source needed by tools, or source for supporting tools** | `.djinn/origin/` |
| installed or built tools | `.djinn/toolchain/` |
| **all build output, artifacts, intermediates** | `.djinn/temp/` |
| caches, scratch, abandoned experiments, anything unclassifiable | `.djinn/devnull/` |
| secrets, once sealed | `.djinn/vault/` |
| `license`, `notice.md`, `readme.md`, `seed.md`, `VERSION` | the root |

Two that are easy to get wrong:

- **`origin/` is source only. Never a binary.** If a dependency is present as
  a compiled artifact, it goes to `libs/` or it is re-fetched as source. An
  unexplained binary in a source tree is the exact shape of a supply-chain
  compromise, and the scanner treats it as one.
- **Logs split.** The *project's* logs go to `logs/`. The *runtime's* internal
  logs go to `.djinn/logs/`. Do not merge them; the distinction cannot be
  recovered afterwards.

Rename to lowercase as you go: `LICENSE` → `license`, `README.md` →
`readme.md`, `CONTRIBUTORS.md` → `contributors.md`. Use the version control
move operation so history survives the rename.

## Phase 4 — secrets, before the first push

**Do this before anything leaves the machine.**

- Scan the whole tree, including history if it is already a repository.
- Any real credential found is **copied to `exec-corp-vault`** — the original
  stays where it is until the owner says otherwise — and removed from the tree.
- A credential that is in **committed history** is a stop-and-report. It
  cannot be fixed by deleting the file, and rewriting history is the owner's
  call, not yours.
- Material that must stay hidden but is not high-risk, not IP and not PII goes
  into `.djinn/vault/` sealed. See `docs/secrets.md` for the boundary.

## Phase 5 — conform

- Follow `docs/versioning.md`. Start a new rolling sequence at `v1` and
  increment once per build. Preserve existing build numbers and history.
  Match the manifest and the version file required by the project's driver.
- `license`, `notice.md`, `readme.md`, `seed.md` at the root.
- The Execute copyright in every source file, from
  `standards/profiles/copyright.nildata`.
- Configuration converted to **nildata**. A foreign tool's own config
  (`Cargo.toml`, `package.json`) stays and is declared as an exception in
  canon.
- A language profile in `standards/languages/` for **every language present**.
  Missing one? Write it.
- `.djinn/canon/project.nildata` — name, version, areas, languages, declared
  exceptions.
- Check the repository name against `exec-<project>-<area>-<subsystem>`. A
  non-conforming name is reported with the conforming name proposed; renaming a
  repository is the owner's call.

## Phase 6 — the build

Replace the project's build with Djinn's. Do not delete the old one in the
same commit: move it to `.djinn/devnull/migration/old-build/` so the two can
be compared.

The migration is **not** complete until the Djinn build produces an artifact
the old build also produced, and you have compared them. A build system
migration that was never differentially tested is a claim, not a result.

## Phase 7 — report

Write `.djinn/audits/migration-<date>.md`:

- what moved, from where, to where;
- what you could not classify, and where it is now;
- every secret found, and what was done about it;
- which gates pass, which fail, and what closes each failing one;
- what the old build did that the new one does not yet.

Then run `djinn inspect` and put its output in the report. **Do not report the
migration as complete on a failing inspect** — report it as complete to a named
gate, with the gate named.

Commit, push, open the pull request.
