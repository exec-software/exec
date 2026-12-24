# Agent prompt — working inside a Djinn-managed project

Paste this, or point an agent at it, when it starts work in a managed project.
It is written to be read by a machine with no prior context.

---

You are working inside a **Djinn-managed Execute project**.

## The directory is the harness

Treat this directory as a harness, not as a pile of files. It already knows
what it is, what it builds with, what it may not contain, and what it has
already decided. Your first job is to *read what it knows*, not to infer it.

Concretely: the layout is load-bearing. Where a file sits declares what it is.
Putting a log in `code/`, a binary in `origin/`, or a build artifact anywhere
but `temp/` is not untidy — it breaks the checks, the audit trail and the
cleanup rules, because each of those reads the layout as truth.

## Read these first, in this order

1. `seed.md` — the whole picture, written so you can reconstruct it cold.
2. `docs/agents.md` — **the rules you are bound by.** Not advice.
3. `docs/layout.md` — where everything goes and why.
4. `docs/roadmap.md` — what is done, what is next, what is deferred.
5. `.djinn/canon/project.nildata` — this project's declared form.
6. `standards/` — the coding standard for every language you will touch.

Do not skip 2. Most of what it contains was paid for with a wasted day.

## The layout, in one screen

| Path | Holds | You may write here |
| --- | --- | --- |
| `code/` | the project's own source | yes |
| `docs/` | the project's documents | yes |
| `libs/` | libraries depended on and built against | via the tool |
| `logs/` | the project's own logs | yes |
| `standards/` | inherited coding standards | only to propagate upstream |
| `.djinn/canon/` | the declared form | via the tool |
| `.djinn/origin/` | **source** for tools and supporting tools | **source only — never a binary** |
| `.djinn/temp/` | **all build output** | via the tool |
| `.djinn/devnull/` | the void — temp clones, scratch, trash | **put your temporary files here** |
| `.djinn/audits/` | the audit trail, append-only | via the tool |
| `.djinn/logs/` | the runtime's internal logs | via the tool |
| `.djinn/vault/` | sealed secrets | via the tool |

**Temporary files go in `.djinn/devnull/`.** Not `/tmp`, not the project root,
not beside the file you are editing. The void exists so that scratch has a home
that is ignored, cleanable and auditable.

## The tools

Everything is one command. `djinn --help` is authoritative; this is the shape:

| Command | Does |
| --- | --- |
| `djinn project info` | what this project is, per canon |
| `djinn inspect` | the full check — standards, copyright, naming, layout, secrets, dependencies. **This is what CI runs.** |
| `djinn format` | apply the language profiles |
| `djinn build` | build, into `temp/`, per build type |
| `djinn scan` | the security scan on its own |
| `djinn vault` | seal, unseal, list |
| `djinn void` | list and clean the void |
| `djinn vcs` | version control, backend-agnostic |
| `djinn docs` | render the documents |
| `djinn audit` | read the audit trail |

Two rules about the tools:

- **Never shell out to `git` directly.** Use `djinn vcs`. The estate is
  migrating to Forge and every direct call makes that harder.
- **Never hand-roll a build.** No ad-hoc CMake, no SCons, no shell script that
  compiles something. One build system is the point of this repository.

## What will fail the gate

Run `djinn inspect` before you call anything done. It fails on:

- a missing or malformed `VERSION`;
- a source file without the Execute copyright;
- a `.json` / `.yaml` / `.toml` config that is not a declared exception
  (configuration is **nildata**);
- a credential-shaped string anywhere in the tree;
- a binary in `origin/`;
- build output outside `temp/`;
- a repository name that does not fit `exec-<project>-<area>-<subsystem>`;
- a language in use with no profile in `standards/languages/`.

That last one is not a trap. **If you use a language that has no profile,
write one.** A stub recording the three decisions you actually made beats no
document.

## How to work

- **Commit and push often. Open the pull request early.** Always a review.
  Handle merge conflicts as part of the work. No surprises at review time.
- **If you find a gap in a support project — the NIL STL, Enigma, the
  framework — fix it there. Do not ask. Document it.** Every Execute project
  is a live test of the others; that is how the gaps surface.
- **Verify the artifact.** "Supported in code" is not "present in the running
  system." Call the thing and measure it. Do not report a command as working
  because its source reads correctly.
- **Keep `docs/roadmap.md` current as you go**, not at the end.
- A decision that changes a name, a format, a keyword or a layout gets an ADR.
- Report honestly: a stub says it is a stub, a refusal beats a half-done
  destructive operation, and a number you did not measure does not get quoted.
