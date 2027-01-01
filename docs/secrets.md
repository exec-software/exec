# Private notes and secret scanning

Keep PII, IP, tokens, credentials and keys outside the project. Use
[one-use vault approvals](vault.md) when an agent needs a private operation.
The backed-up catalogue and its unlock key belong in separate private locations.

The earlier `djinn notes` workflow below remains available for recovery and
synthetic tests. Keep production IP out of repository-backed notebooks.
The older `seal` and `vault` commands expose names and plaintext digests in a
local index. Never publish that index or use it for IP notes.
The [December 25 review](security-review-2026-12-25.md) records the checks,
their results and remaining limits. Keep using disposable data until the new
format and implementation have had an independent review.

## Start a notebook

Use a trusted Linux build of Djinn with procfs, Python 3.9 or later and
`cryptography` 41 or later available to `python3 -I`. Use a trusted PATH.
Run from inside the managed project. For a checkout you have not reviewed,
invoke the absolute path to a separately trusted kit's `.execute/djinn.an`.
The executable loads the notes provider beside itself. Review both before
entering a passphrase. Never run repository code with access to a production
key just because the repository passes a scan.

Start with a synthetic draft. Use a private directory that you own outside
Git. The following example creates a new private directory and keeps the
source in place. Run `init` once per notebook. For an existing notebook,
use its backed-up key and start with `verify`.

```sh
tool=.execute/djinn.an
key="$HOME/.djinn-example-notebook/notebook.key"
draft_dir=$(mktemp -d "$HOME/private-research.XXXXXXXX") || exit 1
(umask 077 && printf '%s\n' 'Disposable recovery check' > "$draft_dir/draft.md") || exit 1
"$tool" notes init --key "$key" || exit 1
id=$("$tool" notes seal "$draft_dir/draft.md" --key "$key") || exit 1
"$tool" notes verify --key "$key" || exit 1
```

Choose a strong, unique passphrase of at least 12 characters. The key directory
must belong to you and have mode 0700 for creation. Djinn can create its last
component. The wrapped key is created once with mode 0600. **Back it up outside Git and
store the passphrase separately.** Losing either makes recovery impossible.
Test recovery on a disposable note and a fresh clone before trusting the workflow.

`seal` checks the title and body for credentials before encryption. It leaves the
original in place. Every save creates a new immutable object and prints its ID.
Before publishing, Djinn authenticates the existing objects with the same key.
This takes time proportional to the bytes already stored. Local Djinn writers
coordinate through a directory lock. Keep Git operations separate from saves.

`notes verify` requires at least one object. It authenticates every present
object under the supplied key and prints only a count. It cannot detect missing
revisions or prove which objects should be present. `notes list --key PATH`
also reveals IDs and escaped basenames on success. Keep that output private.
Use one key per notebook. If a listing fails, a known good ID can still be opened.
The example below uses the ID just saved. To recover an earlier revision,
set `id` to the ID from the listing and choose a new external file.

```sh
"$tool" notes open "$id" --out "$draft_dir/recovered.md" --key "$key" || exit 1
cmp "$draft_dir/draft.md" "$draft_dir/recovered.md" || exit 1
```

When ready to version a reviewed object, stage just that ID and scan the index.

```sh
"$tool" vcs stage -- ".execute/djinn-runtime/warehouse/objects/$id" || exit 1
"$tool" audit --staged
```

Inputs, key and recovered files must be outside the project and Git worktrees.
Use single-link files you own with mode 0400 or 0600. Use a private parent
directory you own with mode 0700, or 0500 for reading. Djinn refuses linked
paths and existing destinations. It writes recovered bytes to a new mode-0600
file only after authenticating both layers. Local filenames can appear in
shell history and process arguments. Choose generic local filenames if needed.

For automation, `--passphrase-stdin` accepts one UTF-8 record through EOF with
optional LF or CRLF. A directly redirected file must meet the same private
input rules. For a pipe, the caller must trust the sender. Keep the passphrase
out of arguments, environment variables and logs. The notebook never reads
`DJINN_ROOT_KEY`. The provider and its scanner disable ordinary file core dumps.
Host crash collection and other programs remain outside that protection.

The public name is a SHA-256 digest of the complete encrypted object. There is
no cleartext list, title, source path or plaintext digest. Objects are padded
to 4 KiB boundaries and limited to 10,000,000 bytes including framing and padding.
Observers can see the format, object count, approximate sizes and Git history.
The two layers depend on one local private key. Compromise of that key and
passphrase exposes past revisions. Authentication detects edits but cannot
prove that a valid old object was not replayed or removed. See
[ADR 0006](adr/0006-private-notebook-objects.md) for the format and trust model.

## Keep secrets out of commits

```sh
./setup.sh --install-hook
.execute/djinn.an audit
.execute/djinn.an audit --staged
```

Hook installation is opt-in for an ordinary Git checkout. It preserves other
hooks and custom hook locations. It copies the reviewed executable and Forge
object reader under `.git/hooks` and checks both SHA-256 digests on every run.
After reviewing either component, rerun `./setup.sh --install-hook` to refresh
the copies. Changing branches or rebuilding leaves them in place. Keep the
Git metadata, installer, system Python packages and PATH trusted. The pin
covers the two local scanner components.
The hook runs the last command above against
**the full index**, including force-added ignored files. It reads Git blobs by
object ID, so unstaged changes cannot mask a staged value. The same command
works in CI after checkout. Use a trusted tool in CI. A local hook can be
bypassed. The hook scans the current index only.

[Djinn VCS](vcs.md) checks a temporary index before accepting a stage or
snapshot. A refused stage leaves the active index unchanged. Git may retain
unreferenced local blobs. The commit command rechecks the index and message.
`vcs publish` reads advertised branch tips from the selected remote. It checks
each outgoing commit's metadata and full tree, including files deleted again
before the tip. It requires complete local ancestry and one matching fetch
and push URL. Historical commits already reachable from advertised branches
are outside this check. No history is rewritten.

Forge blobs can contain ordinary public text. The scanner verifies their
addresses, parses the native format, decompresses zstd and scans the decoded
payload. It also checks tree and commit metadata. For a staged main tip, the
gate follows every parent, tree and blob in the index. Missing objects and
unreferenced objects block the commit even if the working copy looks complete.
Only native objects and the main refs may be staged under `.exec/`.
`vcs --backend forge verify` checks native integrity without scanning for
secrets. It cannot replace the staged gate. Native exports contain readable
files, so use a private, untracked destination. Keep production IP out of
these repositories during evaluation.

The following limits describe the Djinn audit command and the managed NIL
and Rust build gates. The [CMake](cmake.md) and [generic project](projects.md)
drivers have separate source checks. Run the staged gate explicitly before
a Git commit.

* `audit PATH` checks an individual file or a subtree, including hidden files
  and extensionless text. `audit --stdin` checks a pipe. Both avoid creating
  partial integrity baselines. Use `audit --detectors secrets` for a worktree
  scan without updating the baseline.
* The worktree scan skips Git internals, package and Python caches, local
  Antimatter state, staging, the void, Djinn build output, installed SDK/web
  trees, runtime binaries, the installed opencodesesh clone and runtime logs and audits.
  The index scan has no directory exclusions. It also refuses private file
  types such as real dotenv files, PEM files, local keys, keystores, password
  databases and crash dumps. It rejects tracked links, legacy vault paths,
  and runtime logs or audit records. Keep the empty runtime placeholders.
* Patterns cover common provider tokens, signed tokens, private-key headers,
  signed cloud URLs, webhooks, registry credentials, authorization headers,
  literal password or key assignments and common XML, ODBC and netrc fields.
  Adjacent lines and ASCII credential syntax in UTF-16LE and UTF-16BE are
  checked as well. Findings show a location and category without
  matched text. Suspect path components are redacted. No pattern scanner
  covers every format. Review encoded, fragmented and unusual credentials
  manually. Known binary Hivemind, executable and image
  formats are outside the text scan. Archives are not unpacked. Keyless
  warehouse checks verify framing, size and ciphertext address only.
* Missing targets, unreadable files, oversized inputs, invalid options and
  incomplete scans fail. Files and captured Git output must each be below
  16 MiB. Resolve conflicts and inspect submodules separately. A normal
  `audit` honors the project's audit settings. Use `--no-gate` for advisory
  reporting. Build, check, test, run, stdin and the Git gate always enforce
  secret checks regardless of project opt-outs.
* The first clean project integrity scan records a local snapshot in
  `.execute/djinn-runtime/audits/`. Generated `artifacts/` are excluded from
  this snapshot. A failed scan never advances it. After reviewing changes,
  run `djinn audit --accept-integrity` to record the new state. This local
  baseline is unsigned and is not a substitute for trusted version control.

If a real secret has been exposed, revoke or rotate it immediately. Remove the
value from the index and working tree and follow the team's incident procedure
for history and copies. Encrypting an already published value cannot undo the
exposure.

## Recovering a legacy vault

The separate `vault init`, `vault unlock` and `seal` commands use the Ny
standard library. Terminal prompts disable echo, and piped input retains the
historical first-line behavior. The v1 reader expects the exact five-line
record emitted by the writer. A metadata error stops the command before a
prompt. Preserve the original and recover a known-good backup if necessary.
The v1 index still contains names and plaintext digests. Keep it local.
