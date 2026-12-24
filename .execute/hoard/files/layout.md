# The canonical layout

Every managed project has this shape. A migration's job is to make an existing
directory match it. `djinn inspect` reports every deviation.

**All repository file names are lowercase.** `license`, not `LICENSE`.
`readme.md`, not `README.md`. Set by the owner; do not reintroduce the
uppercase spellings.

## What you clone

The root repository is **`execute`**. It is public. It carries the license,
the notices, the corp documentation and everything else a basic repo needs, so
a fresh clone is already a conforming Execute project before anything is built.

```
execute/                     ← clone this; it becomes your project
├── license                  MIT, Execute copyright
├── notice.md
├── readme.md
├── seed.md                  the reconstruct-it-cold document
├── VERSION                  one line, the Execute rolling version
├── docs/                    the corp documentation, travelling in the repo
├── prompts/                 agent prompts, to paste
├── analysis/                the language surface files
├── pipeline/                the unified CI pipeline definitions
├── code/                    ← the project's own source goes here
├── logs/                    the project's own logs
├── djinn/                   the Djinn tool
│   └── hoard/               the copies Djinn needs, packaged at build
└── setup.sh                 the one script a fresh clone runs
```

## What setup builds

`setup.sh` creates **`.execute/`** — the managed pipeline — and everything
under it. None of it is committed; all of it is reproducible.

```
.execute/
├── source/     SOURCE, cloned.  exec-djinn, and any other source needed.
├── void/       BUILD OUTPUT.  Everything built lands here.
├── runtime/    the FINAL build of each tool, installed.
├── audits/     the audit trail  — everything we do
├── logs/       internal logs  (the runtime's own)
├── vault/      sealed secrets  (Enigma, sharded)
├── canon/      this project's declared form
└── djinn       the installed tool, at the root of .execute
```

The order is the point, and each arrow is a different kind of thing:

```
source/  ──build──▶  void/  ──install──▶  runtime/  ──▶  .execute/djinn
(source)             (output)             (final)        (the tool)
```

## The areas, and the one rule each

### `source/` — source, and only source

Source needed **by** the tools, and source **for** supporting tools. `setup.sh`
clones `exec-djinn` here, and anything else a project needs.

> **No binaries live in `source/`.** Nothing built, nothing compiled, nothing
> downloaded as an artifact. Source only.

It can be wiped and re-fetched from version control at any time, and nothing in
it is ever the product of a build step. A binary found in `source/` is a
finding, and the scanner treats it as one — an unexplained binary in a source
tree is exactly the shape of a supply-chain compromise.

### `void/` — build output

Everything built, every artifact, every object file, every intermediate, every
generated source, organised per build type so two configurations do not fight.

It is *managed*, not merely temporary: Djinn knows what it put there, can
attribute each artifact to a source version, and can clear it without guessing.
Never committed.

### `runtime/` — the final builds, installed

A build that passed its gates is installed here, versioned. This is what is
actually *run*. The separation from `void/` is what makes a build reproducible
and a rollback possible: `void/` can be deleted at any moment without taking
the working toolchain with it.

### `hoard/` — the copies, packaged at build

`djinn/hoard/` holds what Djinn **carries and installs into a project**: the
corp standards, the licence and notice templates, the baseline ignore files,
the canon schemas. They are packaged at build time and installed by the wizard.

The hoard is why a clone of any Execute repository carries the company standard
that produced it, rather than referring to a central place the clone left
behind.

### `audits/` — the audit trail

**Everything we do.** Every gate result, every scan, every decision, every
refusal, with the version it applied to and the time it happened. Append-only.

Not a log. A log is for debugging; an audit record exists so a claim about this
project can be checked later by someone who was not there.

### `logs/` — two of them, deliberately

- `.execute/logs/` — the runtime's own internal logs.
- `logs/` at the project root — the project's logs.

Separate owners, separate retention. A migration that dumps both in one place
loses the distinction permanently.

### `vault/` — sealed secrets

Sharded Enigma store. See `docs/secrets.md`. Committed, because the whole point
is that the sealed form is safe to commit — and sharded, so an ever-growing
store stays under the version-control size threshold. What is *not* committed
is the key.

### `canon/` — the declared form

What this project *is*, declared as data: name, version, areas, languages,
registered exceptions. `canon` is the Anomalous term for a thing's
authoritative declared form, which admission validates — never its suffix.

## What is committed

| Area | Committed |
| --- | --- |
| `docs/`, `prompts/`, `analysis/`, `pipeline/` | yes — they travel in the repo |
| `djinn/`, including `hoard/` | yes — source and payload |
| `code/` | yes |
| `logs/` | the directory only, via `.gitkeep` |
| `.execute/canon/` | yes — it is the contract |
| `.execute/vault/` | yes — sealed and sharded; the key is not |
| `.execute/audits/` | yes — an audit trail that can be dropped is not one |
| `.execute/source/` | no — reproducible from version control |
| `.execute/void/` | no |
| `.execute/runtime/` | no — rebuilt from source |
| `.execute/logs/` | no |
