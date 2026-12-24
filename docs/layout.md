# The canonical layout

Every managed project has this shape. A migration's job is to make an existing
directory match it. `djinn inspect` reports every deviation.

```
exec-<project>/
├── .djinn/              the Execute runtime  — the managed pipeline
│   ├── canon/           this project's declared form        (nildata, committed)
│   ├── origin/          SOURCE for tools and supporting tools  (source only)
│   ├── toolchain/       installed, versioned builds of tools
│   ├── temp/            managed temp  — ALL build output lands here
│   ├── devnull/         the void  — temporary clones, scratch, trash
│   ├── vault/           sealed project secrets               (Enigma store)
│   ├── audits/          the audit trail  — every gate, scan and decision
│   └── logs/            internal logs  (the runtime's own)
├── code/                the project's own source
├── docs/                the project's documents
├── libs/                libraries the project depends on and builds against
├── logs/                the project's own logs  (not the runtime's)
├── standards/           inherited coding standards, verified against upstream
├── license
├── notice.md
├── readme.md
├── seed.md
└── VERSION
```

**All repository file names are lowercase.** `license`, not `LICENSE`.
`readme.md`, not `README.md`. Set by the owner; do not reintroduce the
uppercase spellings.

## The areas, and the one rule each

### `origin/` — source, and only source

Source needed **by** the tools, and source **for** supporting tools, lives
here. It is how a managed project gets the code of the things it is built with
without vendoring them into `code/`.

> **No binaries live in `origin/`.** Nothing built, nothing compiled, nothing
> downloaded as an artifact. Source only.

Everything that gets built out of it goes to `temp/`. That separation is the
whole value: `origin/` can be wiped and re-fetched from version control at any
time, and nothing in it is ever the product of a build step. A binary found in
`origin/` is a finding, and the scanner treats it as one — an unexplained
binary in a source tree is exactly the shape of a supply-chain compromise.

### `temp/` — managed temp

All build output. Every artifact, every object file, every intermediate, every
generated source. Organised per build type so two configurations do not fight.

It is *managed*, not merely temporary: Djinn knows what it put there, can
attribute each artifact to a source version, and can clear it without guessing.
It is never committed.

### `devnull/` — the void

Temporary clones, scratch, and trash. This is where a unit is cloned when a
large project is assembled out of independently managed units. It is the
reason the microservice-shaped layout works at all.

Distinct from `temp/`: `temp/` holds *our* build output, `devnull/` holds
*other people's trees* and anything being thrown away. Different lifetimes,
different trust, different cleanup rules.

### `audits/` — the audit trail

**Everything we do.** Every gate result, every scan, every decision, every
refusal, with the version it applied to and the time it happened. Append-only.

This is not a log. A log is for debugging; an audit record exists so that a
claim about this project can be checked later by someone who was not there.

### `logs/` — two of them, deliberately

- `.djinn/logs/` — the runtime's own internal logs.
- `logs/` at the project root — the project's logs.

They are separate because they have different owners and different retention.
A migration that dumps both in one place loses the distinction permanently.

### `canon/` — the declared form

What this project *is*, declared as data: its name, its version, its areas, its
languages, its registered exceptions. `canon` is the Anomalous term for a
thing's authoritative declared form, which admission validates — never its
suffix. Committed, because it is the contract.

### `vault/` — sealed secrets

See `docs/secrets.md`. Committed, because the whole point is that the sealed
form is safe to commit. What is *not* committed is the key.

## What is committed

| Area | Committed |
| --- | --- |
| `canon/` | yes — it is the contract |
| `vault/` | yes — sealed; the key is not |
| `origin/` | no — fetched, and reproducible from version control |
| `toolchain/` | only the tool source |
| `temp/` | no |
| `devnull/` | no |
| `audits/` | yes — an audit trail that can be dropped is not one |
| `.djinn/logs/` | no |
| `code/`, `docs/`, `libs/`, `standards/` | yes |
| `logs/` | no — the directory, with a `.gitkeep`, not its contents |
