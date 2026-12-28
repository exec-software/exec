# The naming scheme

**One scheme, enforced.** `djinn inspect` fails a project whose repository
name does not conform. Djinn Home currently reports VCS state. Use
`djinn inspect` separately to check project conventions.

```
exec-<project>[-<area>[-<subsystem>]]
```

- **`exec`** — the fixed prefix. Every Execute repository carries it.
- **`<project>`** — the product. `anomalous`, `nilf`, `antimatter`, `liz`,
  `djinn`.
- **`<area>`** — the division within the product. Cascades.
- **`<subsystem>`** — the unit within the area. Cascades further.

Each segment is lowercase, ASCII, and uses `-` as the only separator. A
segment is one word; a multi-word segment is a sign the cascade is missing a
level.

## It cascades

NIL Framework uses `nilf` as its project segment.

```
exec-nilf-runtime-freestanding
│    │    │       └── subsystem
│    │    └────────── area
│    └─────────────── project
└──────────────────── prefix
```

A name tells you where a thing sits without opening it, and a sorted list of
repositories *is* the tree.

## Well formed

```
exec-djinn                        the tool
exec-djinn-map                    the root repo a project is cloned from
exec-nilf                         NIL Framework root
exec-nilf-compiler                compiler unit
exec-nilf-runtime-freestanding
exec-anomalous-vessel-testbed
exec-antimatter-staging
```

## Not well formed

| Name | Why |
| --- | --- |
| `exec-webthing` | no project segment; `webthing` is an area pretending to be a product |
| `exec-nilf-runtimefreestanding` | compound segment — use `-runtime-freestanding` |
| `exec-NILF-compiler` | not lowercase |
| `exec_nilf_compiler` | wrong separator |
| `nilf-compiler` | missing prefix |
| `exec-liz-untracked-backup` | `untracked-backup` is a state, not a subsystem — this is a working copy, not a repository |

## The open tension with Anomalous

`exec-anomalous` fixed its own scheme in its ADR 0172:

```
exec-anomalous-<category>-<name>
```

where *category* is a **closed set** — `vessels` (OS services), `applications`
(support apps), `grimoire` (libraries), `canon` (authoritative declared forms).

The cascading scheme generalises this: *area* occupies the same slot as
*category*, and *subsystem* is *name*. So Anomalous repositories are already
conforming. What is **not** settled is whether the area vocabulary is closed
across the whole estate the way Anomalous's categories are closed within
Anomalous.

Both readings have a real cost. A closed vocabulary makes the estate
navigable and makes the check meaningful; an open one lets a new product name
its own divisions without an ADR per division. **This is ADR 0003 and it is
open.** Until it closes, the check validates *shape* — prefix, segment count,
character set, cascade depth — and warns rather than fails on an unregistered
area.

## Repository names and local paths

Use `exec-nilf` and `exec-nilf-*` for new repository references. Existing
checkouts can keep their `exec-nil-framework` directory names. The parent
repository's `.gitmodules` records each component's mount. For example,
`exec-nilf-compiler` mounts at `nilcompiler`, and `exec-nilf-check` mounts
at `framework/nilcheck`. Use those paths in project manifests.

## Registered products

`standards/profiles/naming.nildata` holds the registry — products, their
areas, and the subsystems seen so far. It is data, not prose, because the
check reads it. Adding a product is a pull request against that file.
