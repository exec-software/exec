# ADR 0006 — Private notebook objects in public Git repositories

Accepted 2026-12-25. Extends [ADR 0005](0005-the-warehouse-root-key-lives-in-the-vault.md)
for IP notes. The legacy vault remains a separate local format.

## Decision

Use one local, passphrase-protected X25519 private key per notebook. Keep
it in the developer's private vault outside Git. The public project holds
only extensionless ciphertext objects in
`.execute/djinn-runtime/warehouse/objects/`. Follow Enigma's shard size and naming
conventions. Each object has a 10,000,000-byte upper bound and a lowercase
SHA-256 address computed over ciphertext and its public header. This notebook
format is independent of the pending Enigma database adapter. Using the old vault index would publish entry names, file paths
and plaintext digests.

Djinn's Matrix CLI calls an isolated Python provider in the trusted kit for
X25519, scrypt, HKDF and authenticated encryption through `cryptography`.
The bundled Linux runtime resolves the provider relative to the running
executable. The provider pins directory descriptors and publishes complete
files without replacing prior entries. The private key, title and decrypted
body never enter project logs. Sealing pipes the title and exact input bytes
to the same Djinn scanner before encrypting them. A failed check aborts the save.

## Version 1 format

Integers are unsigned and big-endian. Lengths are in bytes.

* The external 84-byte key file starts with ASCII `DJINNK01`, a random
  16-byte salt and a random 12-byte nonce. Derive 32 bytes with scrypt
  (N = 131072, r = 8, p = 1). ChaCha20-Poly1305 encrypts the 32-byte
  X25519 private value, authenticating the first 36 bytes as additional
  data. The last 16 bytes are its tag.
* The 64-byte object header contains hex `89 44 4a 4e 0d 0a 1a 01`, a
  fresh ephemeral X25519 public value (32), and fresh independent outer
  and inner nonces (12 each). Both layers authenticate the whole header.
* Pack the UTF-8 basename length (2), content length (4), basename (1–255)
  and original bytes. Zero-pad so the complete public object, including the
  header and both 16-byte tags, is a multiple of 4096. No plaintext metadata
  or unwrapped content key is stored alongside the object.
* Both key derivations use HKDF-SHA256 with the header as salt and 32 bytes
  of output. The inner ChaCha20-Poly1305 layer uses the local private bytes
  with info `djinn/notes/v1/inner`. The outer AES-256-GCM layer uses the
  ephemeral-static X25519 shared secret with info `djinn/notes/v1/outer`.
  The inner tag requires the private key even if somebody learns the public
  key and can construct an outer envelope.
* Name the file by the lowercase SHA-256 of header and outer ciphertext with
  tag. Verify the address and structure, then both tags, then the lengths
  and padding before releasing any plaintext. Never take an output path
  from an object.

## Consequences

The same note sealed twice has unrelated addresses. The number of objects,
their padded sizes, format and commit timing are public. Both layers share a
single long-term trust root. This design does not offer independent custodians,
forward secrecy, revocation of old clones, deletion detection or rollback
protection. Listing, verification and appending authenticate every existing
object with the same key. Verification emits only a count and refuses an empty
store. A malformed object, foreign key or concurrent change can interrupt
those operations. Recovery of a known good ID is independent of the other
objects. Rotation, sharing with multiple recipients
and automatic migration of existing notebooks are outside this version.
