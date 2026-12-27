# Djinn security review · 25 December 2026

**Release decision — keep real IP out for now.** The local builds passed the
functional checks below. The notebook format is new. An independent review
of its design, implementation and operational deployment remains open.
Tests used generated data in disposable local repositories. No production
key, proprietary note or live service was used as a test target. This was a defensive code and conformance review.
It did not include cryptanalysis, exploit development or an independent
penetration test.

## Which implementation protects a note?

| Operation | Implementation exercised | Evidence |
| --- | --- | --- |
| Public-repository notebook | Matrix dispatch in Djinn's embedded NIL VM runs a separate isolated Python process. The provider uses `cryptography` with OpenSSL. | Five published examples and 15 notebook tests, including recovery from a fresh Git clone. |
| Legacy local vault | Matrix calls the hex interfaces in the Ny standard library. The legacy vault stores an index with names and plaintext digests. | Ny tests on both VM routes, three input and metadata tests, and independent Python recovery of all 275 bytes of a generated binary entry. |
| Repository and commit checks | The embedded VM scans working files, stdin and Git blobs. The pre-commit scanner runs without a notebook key. | 11 gate tests, 12 setup tests, the detector corpus and a separate Hivemind integrity check. |

Antimatter shares a code-graph format with Djinn. Enigma supplies a storage
convention here. Neither runs the notebook ciphers. The Enigma database
adapter is pending. The embedded interpreter matched the complete local
`nilinterpreter` binary at the start of the Djinn bundle.

## Findings, changes and retests

### Cryptography and recovery

| ID | What needed attention | Change and observed result |
| --- | --- | --- |
| C1 | The Ny AEAD case labeled RFC 8439 used stream-cipher inputs and four associated-data bytes. The stream case checked only a prefix. | Kept the four-byte case as a regression. Both VM routes matched the complete 114-byte stream output and the complete AEAD ciphertext and tag. Ny also decrypted the literal reference through the Matrix-facing interface. |
| C2 | The long HMAC and HKDF cases used inputs different from their RFC labels. The automated runner omitted the key derivation suite and accepted any pass line. | Restored the published HMAC and HKDF inputs, retained both custom cases, and checked both PBKDF2 output blocks. The runner now requires named results. All four suites passed under the interpreter and embedded VM. |
| C3 | A successful round trip alone can hide a shared serialization error. | The notebook provider matched five published examples. A separate reader checked both notebook layers and the authenticated payload. A Python reader independently reproduced the legacy derivation, verified the stored root and entry, and recovered the exact input sealed by Ny. No cipher or persisted format changed. |
| C4 | Checking an entire notebook previously required listing its private titles. Saving with a different local key could mix entries the original key could no longer list together. | Added `notes verify`, which authenticates all present objects and returns only a count. Saves now check the existing collection under a directory lock. Empty verification, wrong key, unreadable objects and a second-key append failed. An individual good object remained recoverable. |
| C5 | Keyless checks establish only an object's shape and public address. | Kept that boundary explicit. Keyed opening and verification rejected authentication errors in either layer. Failed opens created no output file. A failed listing disclosed no partial titles. |

The Ny findings above concern the quality of the previous test evidence.
They do not establish a failure of a cryptographic primitive.

### Local handling and publication

| ID | What needed attention | Change and observed result |
| --- | --- | --- |
| L1 | The notebook accepted overly broad local access to drafts and ambiguous passphrase records. | Enforced owner-only input files and directories, protected output directories, one bounded UTF-8 record and stable file metadata. Private input, permission, extra-record, missing-terminal and no-overwrite tests passed. Ordinary file core dumps are disabled in the provider and its scanner child. |
| L2 | The legacy vault read interactive passphrases through a normal echoed line reader. Its metadata reader did not enforce the writer's exact record. | Disabled echo before prompting. Verified restoration on success and cancellation with a real pseudoterminal, including UTF-8 input and piped recovery. Noncanonical v1 metadata and nonregular inputs failed before prompting. |
| G1 | The old hook executed the current checkout's mutable tool. | Setup now pins a reviewed scanner under Git's local hooks directory and checks its SHA-256 on use. Changing the working copy left the active scanner unchanged. Explicit refresh switched it. A missing or changed snapshot blocked the hook. Custom hooks were preserved. |
| G2 | Local-only file types, legacy metadata and credential-shaped directory names needed consistent publication checks. | Expanded ignore and staged-file rules. Tracked links, private files, logs and legacy metadata failed. Suspect path text was redacted. A real partial commit with a synthetic token was refused and HEAD stayed unchanged. |
| G3 | Bootstrap wrote through existing paths when reconciling documents and recording setup. | Added link checks, atomic document replacement and unique private audit files. Tests preserved unrelated files and refused linked targets. |
| G4 | Credential coverage was incomplete for cloud links, webhooks, registries and configuration formats. | Extended the scanner. It passed 58 positive, 31 clean and 12 encoding or multiline cases. Tests checked redaction, UTF-16, stdin and false positives. The four build actions still enforced the gate with optional project checks disabled. |

### Clean starter

Ignore rules do not remove previously tracked files from the index or from
earlier commits. Review both before publishing. In a disposable starter, the
working-tree and full index scans passed. The pinned pre-commit hook checked
124 files. The same checkout passed `inspect`, a repeat integrity audit and
`build`.

## What still needs a decision before real IP

1. **Independent review.** Both notebook layers depend on one long-term
   private key. An independent reviewer should assess [the design](adr/0006-private-notebook-objects.md)
   and the release implementation. These tests prove agreement for the
   tested examples only.
2. **Recovery and history.** Keep an offline backup of the wrapped key,
   keep its passphrase separately and rehearse a fresh-clone restore.
   A count of authenticated objects cannot establish completeness or freshness.
   Deletion, rollback and access to old clones remain possible. Git exposes
   timing, object counts, recognizable framing and approximate sizes.
3. **Host trust.** Review the bundle, adjacent provider, interpreter, Python
   packages, PATH and Git configuration. A local digest pin trusts its original
   installation and Git metadata. Other processes, shell history, backups
   and host crash collectors remain outside Djinn's control.
4. **Publication controls.** Install the hook only from a reviewed copy and
   refresh it after upgrades. Enforce the staged check separately in trusted CI.
   Local hooks are optional and can be skipped. The scan covers the current
   index and selected working files. It does not inspect earlier commits,
   unpack archives or recognize every encoding. See [scope and usage](secrets.md).

## Reproduce the checks

Use a trusted Linux checkout with Git, procfs, Python and the dependencies
listed in the [notebook guide](secrets.md). The tests use disposable directories.
The legacy derivations can take several minutes. Run from the starter root
with `NIL_SDK` pointing to the matching built NIL Framework source checkout.

```sh
set -eu
sdk="${NIL_SDK:?Set NIL_SDK to the built NIL Framework checkout}"
python3 -I "$sdk/tests/tools/crypto_vectors_contract.py" --also-bundle \
    --compiler "$sdk/build/bin/nilcompiler" --interpreter "$sdk/build/bin/nilinterpreter" \
    --nilstd "$sdk/nilstd/src" --tests "$sdk/nilstd/tests"
for suite in .execute/djinn/code/scripts/test_*.py; do
    python3 -I -B "$suite"
done
.execute/djinn.an inspect
.execute/djinn.an audit --detectors secrets
.execute/djinn.an audit --staged
sha256sum .execute/djinn.an .execute/djinn/code/scripts/notes.py
```

Tested locally on Linux x86-64 with Git 2.43.0, Python 3.12.3,
`cryptography` 41.0.7, OpenSSL 3.0.13 and NIL 1.0.0. The following hashes
identify the local artifacts used on the review date. They are an unsigned
historical record and do not identify later releases.

| Artifact | SHA-256 |
| --- | --- |
| Djinn bundle | `2c55f0f2ee2f00cd419b9fc6432898493fd49ba8d05551f441411b4450fa92e2` |
| Notebook provider | `03eb62457b94128f4b5dd1312da98ccc9d94845d6a7e9bbe1543ecbf9bf96dbb` |
| NIL compiler | `ddec398d2da406379e6c23442eeb5440deae8c65494d9be1b6f5c296d0e5c21f` |
| NIL interpreter | `758d037cd14710d162128460c81da00c7f220c37a0c01f7f0b7802d18c8fe42b` |

### Reference examples

The Ny and provider tests use [RFC 8439 §2.4.2](https://www.rfc-editor.org/rfc/rfc8439#section-2.4.2),
[§2.5.2](https://www.rfc-editor.org/rfc/rfc8439#section-2.5.2) and
[§2.8.2](https://www.rfc-editor.org/rfc/rfc8439#section-2.8.2),
[RFC 4231](https://www.rfc-editor.org/rfc/rfc4231#section-4.7),
[RFC 5869 A.1](https://www.rfc-editor.org/rfc/rfc5869#appendix-A.1),
[RFC 7914 §§11–12](https://www.rfc-editor.org/rfc/rfc7914#section-11),
[RFC 7748 §5.2](https://www.rfc-editor.org/rfc/rfc7748#section-5.2) and
[NIST GCM-AES256 example 2](https://csrc.nist.gov/CSRC/media/Projects/Cryptographic-Standards-and-Guidelines/documents/examples/AES_GCM.pdf#page=22).
