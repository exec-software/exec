# ADR 0005: The warehouse root key lives in the vault, wrapped by a passphrase

- Status: Accepted
- Date: 2026-12-24
- Unblocks: the `djinn.warehouse` encryption layer, and with it the Enigma
  stripe the notebooks, the vault and the rest migrate into

## Context

The Enigma databases live under `.execute/djinn-runtime/warehouse/`. The hoard
layout states the rule plainly:

> Their shard names are chosen so they expose nothing — not that they are a
> shard database, not that they hold anything of value. They are **dual-encrypted
> at rest** by the Djinn encryption layer (the Cromptomancer idea, re-implemented
> in our own Matrix tooling), and still safe to sit in a public tree.

Two halves of that rule are already settled by machinery that exists:

- **The shard names expose nothing** because Enigma's sharded storage
  (`exec-enigma` `feat/sharded-full-database`) names every shard by the hex
  SHA-256 of its bytes. A content-addressed name carries no meaning to read off;
  a shard on its own is an unlabelled fragment. There is nothing left to hide in
  the name itself.
- **The encryption is real and verified.** `nil.std.security` now carries
  ChaCha20 (RFC 8439 §2.4), Poly1305 (RFC 8439 §2.5) and the
  ChaCha20-Poly1305 AEAD (RFC 8439 §2.8), all pure Ny, each verified against its
  published RFC vector and wired into CI. `chacha20_poly1305_encrypt` /
  `chacha20_poly1305_decrypt` are the primitives the warehouse will call.

What is **not** settled is the one question that decides everything else:

> **Where does the key that decrypts the warehouse live?**

The layout already answers the negative half — *"the key is not here"*, i.e. not
in the repository, not in the public tree. But "not here" is not a location. A
key that is nowhere is a key nobody can use; a key that is somewhere reachable
from the repo is a key that leaks. The roadmap deferred exactly this:

> **Vault encryption at rest.** Blocked on **ADR 0005 — where the vault's root
> key lives.** `enigma.records` stores bodies *plaintext* by its own README, so
> Enigma is not itself the answer. Until 0005 closes, secrets live in
> `exec-corp-vault` at mode 600 and the repository holds only non-reversible
> verifiers.

So the question is concrete: the warehouse is dual-encrypted at rest, safe to sit
in a public tree, and the devs hold the key to decrypt what is private. Where is
that key, and how does it reach a decrypt without ever landing in the repo?

## Decision

**The warehouse root key is a high-entropy random key that lives only in
`exec-corp-vault`, wrapped by a passphrase, and the repository holds only
non-reversible verifiers.**

Concretely:

1. **The root key is random, not derived-and-stored.** It is a 256-bit value
   drawn from the OS CSPRNG (`secrets.token_bytes(32)` or equivalent), generated
   once and stored **only** in `exec-corp-vault`, at mode `600`, in the same
   folder and under the same rules as the dashboard password and the SSH and GPG
   material. It is never committed, never written into `.execute/`, never present
   in the working tree of any repository.

2. **The root key is wrapped by a passphrase.** The stored form in the vault is
   not the raw root key but the root key encrypted (wrapped) under a key derived
   from a passphrase the devs hold. The derivation is a memory-hard KDF —
   Argon2id where available, PBKDF2-HMAC-SHA-256 with a high iteration count
   where not — over a per-vault salt. Unwrapping therefore requires the
   passphrase; the vault file alone does not yield the root key. This is the
   "passphrase-wrapped" half of the decision: the thing at rest in the vault is
   ciphertext, and the passphrase is the second factor.

3. **Per-database keys are derived from the root key, not stored.** The warehouse
   may hold more than one Enigma database (the stripe, the notebooks, the vault
   migration). Each gets its own ChaCha20-Poly1305 key, derived from the root key
   by a key-derivation function over a per-database label —
   `HKDF(root_key, "warehouse/" + database_id)` or equivalent. The root key never
   encrypts a database directly; it only seeds the per-database keys. Losing one
   database key compromises one database, not the root and not the others.

4. **The repository holds verifiers, never keys.** Following the dashboard
   pattern exactly: what lives in the repo (a shard manifest, a database header)
   is a **non-reversible verifier** of the key — enough to check that a candidate
   key is the right one without revealing it. The dashboard already proves the
   pattern works: `djinn-http/dashboard.nildata` stores a salt and a verifier and
   no plaintext password. The warehouse stores the same shape and nothing more.

5. **Unlock is explicit and per-session.** A decrypt does not happen because a
   file appeared. The dev runs an unlock step that reads the wrapped root key
   from the vault, derives the unwrap key from the passphrase, unwraps the root
   key, derives the per-database key, and holds it in memory for the session. The
   root key and the per-database keys live in process memory only; nothing writes
   them back to disk.

## Why this shape

**It matches machinery that already exists and is already trusted.** The vault is
the central key store — mode `700`, never a repository, holding SSH, GPG,
signing, tokens, connections and documents. The dashboard password established
the exact pattern this ADR reuses: generate high entropy, keep the plaintext only
in the vault, store only a verifier in the repo. The warehouse does not invent a
new secret-handling story; it joins the one the corp already runs.

**The key is not in the repo, and that is checkable.** "The key is not here"
becomes a property `djinn inspect` can enforce the way it enforces the warehouse
rule today: scan the tree for anything that looks like a key or a verifier where
a key should not be, and fail. A design whose safety depends on nobody
accidentally committing a file is a design one `git add -A` away from failure;
this one's safety is a property the tooling checks.

**Passphrase-wrapping means the vault file alone is not enough.** A USB backup of
the vault, a leaked `exec-corp-vault`, a stolen laptop with the vault on it — none
of those yield the root key, because the stored root key is ciphertext under a
passphrase-derived key. The vault readme already names the real trade-off —
*a second copy of a private key is a second thing that can leak* — and
passphrase-wrapping narrows that: the copy in the vault is only as exposed as the
passphrase is.

**Per-database derivation keeps the blast radius small.** The root key seeds
per-database keys; it never encrypts directly. A database key that leaks (a
memory dump, a debug print) compromises one database. The root key itself never
leaves the unwrap step.

## Why not the alternatives

**Passphrase-derived, no stored key.** Deriving the key from a passphrase each
session (Argon2id over the passphrase, nothing stored) is the purest "the key is
not here" posture — there is literally no key file to leak. It was not chosen
because:

- It makes **rotation** awkward. Rotating a stored key is re-encrypting the
  databases under a new key; rotating a derived key means re-deriving, which is
  the same work, but with no stored artifact to confirm the rotation against.
- It couples **every decrypt to the passphrase** with no caching story. A
  long session re-derives or holds the key in memory either way, but a derived
  key has no stable identity to hang a verifier on — the repo cannot check
  "is this the right passphrase" without doing the expensive derivation.
- The corp already runs a vault. Adding a "no vault, passphrase only" path for
  the warehouse means two secret-handling stories instead of one.

The stored-and-wrapped key gives up a little purity (there *is* a key artifact,
in the vault) for rotation, verifiability, and one consistent story. The vault
is mode `700` and never a repo; the artifact is exactly as exposed as the vault
is, and the passphrase-wrapping means even the vault is not the whole secret.

**GPG-sealed key file in the vault.** Sealing the root key with GPG (the vault
already carries `gpg/`) ties unlock to GPG keys and a GPG agent. It was not
chosen because it adds a **toolchain dependency to the unlock path** — a decrypt
that fails because `gpg` is missing, the agent is dead, or the key is expired is
a decrypt that fails for reasons unrelated to the warehouse. A passphrase plus a
memory-hard KDF has no external dependency; it is the same primitive the
dashboard and the KDF story already use. GPG remains the right tool for *signing*
and for the SSH/GPG material it already holds; it is not needed to unwrap a
symmetric root key.

**Key in the environment / a config file / the runtime tree.** Rejected
outright: any of these puts the key within reach of the repo or the working
tree, which is the one thing the layout rule forbids. The key is not here.

## What this decides, and what it leaves open

**Decides:** the root key is vault-held and passphrase-wrapped; per-database keys
are derived from it; the repo holds verifiers only; unlock is explicit and
per-session. This unblocks `djinn.warehouse`, `djinn.seal` and `djinn.vault`,
which are placeholders today and can now be built against a settled key story.

**Leaves open, deliberately:**

- **The exact KDF and parameters.** Argon2id vs PBKDF2, iteration counts, the
  salt format. This is an implementation detail of the unlock step, settled when
  `djinn.seal` is built, not a question that needs an ADR.
- **Whether devs share one root key or hold per-dev keys.** The decision here is
  *where the key lives and how it is protected*, not the sharing topology. A
  single shared root key is the simplest start; per-dev keys (each dev's
  passphrase wraps their own copy) are a rotation and audit improvement that
  builds on this decision rather than contradicting it.
- **The verifier format.** What exactly the repo stores to check a candidate key
  — the dashboard's salt-and-verifier shape is the starting point, refined when
  the warehouse manifest is written.

None of these change the decision; they are the build-out of it.

## Consequences

- `djinn.warehouse`, `djinn.seal` and `djinn.vault` move from placeholder to
  implemented, calling `chacha20_poly1305_encrypt` / `chacha20_poly1305_decrypt`
  for the at-rest encryption and the vault for the key.
- `djinn inspect` gains a check that no key material is present in the tree —
  the warehouse rule becomes enforceable, not aspirational.
- The Enigma stripe the notebooks and the vault migrate into can be encrypted at
  rest and committed to a public tree, looking like normal operating files, with
  the devs holding the key.
- A new unlock step exists (`djinn` learns to unwrap the warehouse key), and its
  failure modes — wrong passphrase, vault absent, KDF unavailable — are part of
  the developer experience and get documented with it.