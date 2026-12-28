# Agent prompt — working inside a Djinn-managed project

Paste this, or point an agent at it, when it starts work in a managed project.
It is written to be read by a machine with no prior context.

---

You are working inside a **Djinn-managed Execute project**.

## The directory is the harness

Treat this directory as a harness, not as a pile of files. It already knows
what it is, what it builds with, what it may not contain, and what it has
already decided. Your first job is to *read what it knows*, not to infer it.

## Start with the project

Read `.execute-adam/seed.md`, `docs/agents.md`, `docs/layout.md`,
`docs/vcs.md`, `docs/secrets.md` and `docs/roadmap.md`. The root
`djinn.<project>.nildata` declares project policy. Check `build.driver`
before choosing commands. See `docs/cmake.md` for CMake and `docs/projects.md`
for existing projects and explicit recipes. For managed NIL, find the entry
point and module search roots in `nil.project.nildata`. Language profiles live
in `.execute/djinn-hoard/standards/`.

| Path | Purpose |
| --- | --- |
| `.execute/djinn.an` | The bundled Djinn command. Use a trusted build with its providers. |
| `.execute/djinn-void/` | Ignored scratch files and unit clones. |
| `.execute/djinn-runtime/bin/` | Local support tools installed by setup. |
| `.execute/djinn-runtime/audits/` and `logs/` under the runtime | Local audit records and diagnostics. |
| `.exec/` | Public Forge history. Let Djinn manage it. |

## Version control for agents

Use `djinn vcs` for repository operations. Start with `identify`, `status` and
`conflicts`. Use `--project DIR` before the verb to select a checkout. The
response is JSON. `conflicts --children DIR` checks direct child repositories
once. Exit 2 means unresolved paths and exit 1 means the scan was incomplete.
Inspect every repository before integrating. Add `--notify` for a local count
alert when requested.

Use `vcs stage -- PATH ...` and inspect `vcs diff --staged`. To record Forge
history, use `vcs snapshot -m MESSAGE` after staging. This adds the native
snapshot to the Git index. Review it, run `djinn audit --staged` and use
`vcs commit -m MESSAGE` for the separate Git commit. Publication and review
creation are explicit operations. Preserve unrelated changes and obtain the
appropriate authorization before sharing anything. Do not treat compressed
Forge objects as private. Keep production IP out during evaluation.

Use `vcs --backend forge verify` for a native integrity check and
`vcs --backend forge export DIR` for recovery to a new directory. Compare
bytes and executable flags with the matching Git tree. Neither operation
replaces the staged audit.

## Before reporting success

- `djinn inspect` checks conformance with the starter.
- `djinn audit --detectors secrets` checks working files. The staged gate
  checks Git's actual blobs, including compressed Forge content.
- Use `djinn ci` for managed NIL, Rust and CMake projects. Generic projects
  run separate declared actions. Follow the selected driver's guidance.
- If a language lacks a profile, follow the propagation rules in
  `docs/agents.md`.

## How to work

- After each completed unit of work, run checks, audit the staged diff,
  commit, push the working branch and open a pull request. Update an existing
  PR for the same unit. Share the link, test steps and outstanding checks.
  Resolve conflicts and retest. Leave merging to the reviewer unless authorized.
- Document shared-tooling changes in the support project and its consumer.
  Keep changes within the authorized scope.
- **Verify the artifact.** "Supported in code" is not "present in the running
  system." Call the thing and measure it. Do not report a command as working
  because its source reads correctly.
- **Keep `docs/roadmap.md` current as you go**, not at the end.
- A decision that changes a name, a format, a keyword or a layout gets an ADR.
- Report honestly: a stub says it is a stub, a refusal beats a half-done
  destructive operation, and a number you did not measure does not get quoted.
