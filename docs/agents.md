# Agent rules

**Binding on every agent that touches a Djinn-managed project, human or
machine.** Djinn checks what it can mechanically; the rest is on you. If you
are an agent and you have read nothing else, read this.

These are not advice. They were each paid for with a wasted day.

## 1. Verify the artifact

> "Supported in code" is not "present in the running system."

The dominant failure across the whole Execute stack. Fourteen instances were
found in a single session once, every one of them by *calling the thing* and
measuring independently.

- Do not report a command as working because its source looks right. **Run
  it.**
- Do not report a feature as present in a build because the build supports it.
  **Call it in the artifact.**
- Audit a command surface against its **dispatch**, not its help text. Three
  commands were once advertised in the help *and in the tool's own error
  messages* while having no case arm, one of them with a complete
  implementation sitting unreachable.
- Check a build's exit code directly. Piping it through `tail` reports the
  pipe's status and has hidden a failing build more than once.

## 2. Fix support projects at the source

A defect in a shared library can affect multiple applications. Within the
authorized scope, fix it in the support project and document the change
there and in the consuming project's roadmap. Report any dependency that
requires separate access or review.

## 3. Commit, push and open a PR for every completed unit

Each independently testable change gets a review handoff as soon as it is
ready. Do not wait for the end of the day or bundle unrelated work.

1. Run the relevant checks. Review the staged diff and scan for secrets.
2. Commit the completed unit and push its working branch.
3. Open a pull request against the intended integration branch. If a PR
   already covers this unit, push follow-up commits there and update its
   description. Resolve conflicts and rerun the affected checks.
4. Share the PR link, the steps to test the change, the expected result and
   any checks that failed or could not run. Use feedback to guide the next unit.

Respect explicit local-only instructions and repository permissions. If a step
is blocked, report what is still pending. Leave the PR open for review unless
you have explicit authority to merge.

Use [Djinn VCS](vcs.md) for repository operations. Check `djinn vcs status`
and `djinn vcs conflicts` before integrating changes. A Forge snapshot
records the staged tree and adds native history to the Git index. Review
that index before the separate Git commit. Publication and review creation
are explicit actions.

Advance the version by one for every build, starting at `v1`. Keep build
outcomes separate from the number. Follow the [rolling release workflow](versioning.md#rolling-application-releases)
through the managed build server. Keep source review and release promotion
separate. A request to commit, push or open a PR grants no deployment
authority. Use the application's rollout plan to choose staging targets.

## 4. Nothing is fully retired

Never rule anything out as fully "bad" or "done". Retired means *this
implementation was falsified at this scale*, never *the idea is dead forever*.

- Preserve retired documents and trees. Do not delete them.
- Frame a null result as **how it failed**, never as "impossible".
- A recycled name does not erase what held it. Record what it was.

## 5. Report honestly

- A stub says it is a stub. A tool that names a stage it cannot perform exits
  non-zero saying what it needs. It never prints a description of work it did
  not do.
- A refusal can be handled; a half-finished destructive operation cannot.
  **Refuse rather than half-do.** `void clean` in the prior tool refuses and
  exits 1 naming what it needs, and that is the correct behaviour.
- If a gate is open, say which gate and what closes it.
- Numbers come from measurement. If you did not measure it, do not quote it.

## 6. Write it down where it will be found

- A decision that changes a name, a format, a keyword or a layout gets an
  **ADR** in `docs/adr/`. No exceptions for "small" ones.
- Keep reusable operating guidance in `.execute-adam/seed.md`.
- Keep `docs/roadmap.md` current *as you work*, not at the end.
- A platform-level term gets a row in the nomenclature table before it is used
  in code.
- **Claim an ADR number against the remote, never against a local checkout.**
  Numbers have collided twice this way, both times because the number was taken
  on a branch cut before the other work landed.

## 7. Secrets

- A key, token, certificate or credential **never** enters a repository, not
  even in a test fixture, not even commented out, not even "temporarily".
- If you find a credential, report its location without copying the value.
  Follow the project's incident procedure for revocation or rotation.
- Keep IP, personal data and credentials outside repositories. Request an
  operator-approved action via `djinn vault agent use`. Never ask for the
  underlying record or place it in a prompt, command, environment or guest.
  See `docs/vault.md` for the approval and `docs/secrets.md` for recovery.
- Run `djinn audit --staged` before committing. A worktree scan cannot tell
  you what the Git index contains.
- If you are unsure whether something is a secret, treat it as one.

## 8. Standards are inherited, not invented

- Do not start a competing convention in a project. If the standard is wrong,
  change the standard in `.execute/djinn-hoard/standards/` and let it propagate.
- Add a language guide under `standards/languages/` and its matching profile
  under `standards/profiles/` in the hoard when either is missing. Start
  with the conventions the project actually uses.
- Every source file carries the copyright. One definition, in
  `.execute/djinn-hoard/standards/profiles/copyright.nildata`.

## 9. Scope

- Do the work asked. Do not quietly widen it, and do not quietly narrow it.
- If part of the scope is blocked, finish every other part and say plainly what
  you left out and why. Scaling the work down is the owner's call.
- Bring introspection and phenomenology alongside the papers when designing
  anything that models a mind. AGI has no benchmark, so the specification has
  to come from the only interrogable general intelligence available.

## 10. Tripwires before time

Catch the problem before the day is spent: write the tripwire, instrument the
self-check, pre-register the gate, chat before you tweak. A pre-registered
gate that fails is a result. A gate invented after the numbers are in is not.
