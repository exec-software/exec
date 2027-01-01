# Private records and one-use approvals

Use `djinn vault agent` for an operator-controlled record store outside
project directories. The agent can ask for a named operation and receive a
completion status. Only a separately reviewed local program receives the
selected value. No command returns the record to the caller.

This follows Antimatter's practice of approving each use. Djinn has its own
encrypted files and approval terminal. It never reads Antimatter profiles,
the desktop keyring or grants from a chat. Older `djinn vault` commands
and `djinn notes` have separate formats. They do not import these records.

Use synthetic data until the design and your consumer have been reviewed.
Run the reviewed Linux kit from a trusted installation outside projects
that can modify it. The broker needs Linux with procfs, pidfds, memfd
sealing, Python 3.10+ and the same isolated Python `cryptography` package
as [notes](secrets.md). Operator commands require a controlling terminal.

## Set up a backup

Choose a new owner-only directory outside all projects and a separate
location for the unlock key. The example uses the default key path
`~/.config/djinn/keys/agent.key`. To use a different file, pass its
absolute path with `--key` on every operator command.

```sh
tool=/opt/execute/djinn
vault="$HOME/exec-corp-vault-djinn"
mkdir -m 700 "$vault"
"$tool" vault agent init --vault "$vault"
```

Skip `mkdir` for an existing private folder. Type a long unique passphrase
at the hidden prompts. Use at least 12 characters. Djinn generates a
random unlock key, wraps it using the passphrase and creates an empty
encrypted catalogue. Initialization refuses to replace either file.
If interrupted after writing the key, check both locations before
attempting recovery. Do not delete a key that could belong to a backup.

- Back up the vault directory containing `records.djn`.
- Back up the wrapped key file separately from that directory and its
  backups. Keep the passphrase independently available.
- Restore both files to separate private locations and run
  `"$tool" vault agent verify --vault "$vault"`. Verification authenticates
  the whole catalogue. It cannot detect a rollback to a valid older copy.
- Keep both directories at mode 0700 and each file at 0600. Symlinks,
  additional hard links and repository locations are refused. Losing
  either file or the passphrase can prevent recovery.

Vault records, private tags and the key are encrypted at rest. The file
sizes and modification times are visible to backup software. Removing
or rotating a record does not purge older backups or revoke a credential
at its issuer. Configure backup retention and revocation independently.

## Manage records as the operator

```sh
"$tool" vault agent put --vault "$vault"
"$tool" vault agent inventory --vault "$vault"
"$tool" vault agent put --replace --vault "$vault"
"$tool" vault agent remove --vault "$vault"
```

Enter the private tag and value at the hidden prompts. Use short opaque
tags beginning with a lowercase letter, followed by lowercase letters,
digits, underscores or hyphens, up to 40 characters. Inventory shows
tags only on the operator's terminal. Avoid terminal recording and shared
sessions. No value, tag or passphrase belongs in a command line.

For multiline or binary records, use `put --stdin` with an anonymous
pipe from a trusted producer. Only the record comes from that pipe.
The tag and passphrase still come from the operator terminal. Plain files
and named pipes are refused as standard input. Do not put the value in a
shell literal, project recipe, environment variable or agent conversation.
Limits are 1 MiB per record, 64 records and 8 MiB of payload altogether.

## Offer one action

Choose a purpose-specific program and review its code, dependencies,
destination and side effects. Choose a public action name that reveals
no private tag, identity or service account. In your own terminal, run

```sh
"$tool" vault agent serve check-sample --project /work/sample \
  --vault "$vault" --consumer /opt/approved/check-sample
```

The operator alone selects the program and target project. The agent
uses a separate process under the same local account.

```sh
"$tool" vault agent list --project /work/sample
"$tool" vault agent use check-sample --project /work/sample
```

The terminal shows the project, action, program and SHA-256 digest.
Check them against your reviewed installation. Type the operation name
to approve once, then select the private record by tag and unlock it.
Any other response declines. Press Ctrl+C to cancel. The offer expires
after five minutes or a shorter `--seconds` setting. Only one matching
request can proceed. Further uses need another attended offer.

A successful caller gets `{"status":"completed"}`. A refusal, failed check,
changed program, disconnected requester or expired offer returns nonzero.
The caller receives no program output, private tag, key or account value.
A failure after the program starts cannot undo its effects. Check with
the operator before requesting a retry.

## Consumer contract

A consumer is a dedicated native Linux executable. It must contain the
NUL-terminated string `DJINN_VAULT_CONSUMER_V1` in a loadable segment.
For a C program an externally visible constant can declare this contract.

```c
const char contract[] = "DJINN_VAULT_CONSUMER_V1";
```

Install an owner-only executable in a private directory outside Git,
Forge and the project. Use mode 0700 for both. The provider also accepts
root-controlled system locations. The program must take no arguments,
read one opaque value from standard input through EOF and exit with zero
only after completing the approved operation. It gets an empty environment,
working directory `/`, disabled core dumps, discarded stdout and stderr,
and a 30-second deadline. Never pass private material to logs, temporary
files, other programs, guests or an unapproved service.

The operator trusts the program, its libraries and its dependencies.
Opt-in and digest checks do not sandbox it. A reviewed consumer can
deliberately contact its service. The broker cannot constrain every action
of a program running as the same OS user. Use a separate account or host
boundary for untrusted agents. The local socket checks the account and
project identity. It cannot authenticate an individual chat or model.

## What the starter checks

The staged audit blocks the private record filename and recognizes the
binary headers of the key and catalogue even after renaming. File, stdin,
source package and VM input checks also recognize these headers. An
archive or transformed file can hide data from scanners. Keep every
copy outside the checkout from the start.

For a disposable end-to-end check, run
`python3 -I -B .execute/djinn/code/scripts/test_vault_agent.py` from the
starter with a local C compiler. It creates temporary synthetic records,
uses separate terminal and requester processes, and verifies that even a
consumer writing its input to both output streams cannot echo the record
into the caller's response.
