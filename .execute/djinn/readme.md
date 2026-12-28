# Djinn

The starter ships a Linux VM bundle at `.execute/djinn.an`. Its Matrix entry
point is `code/src/main.matrix`. Run these commands from the project root.

```sh
.execute/djinn.an help
.execute/djinn.an inspect
.execute/djinn.an audit --detectors secrets
.execute/djinn.an audit --staged
.execute/djinn.an notes --help
.execute/djinn.an vcs --help
.execute/djinn.an vcs identify
.execute/djinn.an vcs conflicts
```

Read [private notes and scanning](../../docs/secrets.md) before using a real
notebook. Keep the trusted bundle and its `code/scripts/notes.py` provider
together. The `live` and `vcs` commands also use Python. See the
[VCS guide](../../docs/vcs.md) for agent commands, local conflict alerts
and the two steps to record Forge history in Git.

Use `.execute/djinn.an ci` locally and in CI. Add `--project DIR` to select
another managed checkout. Djinn audits the tree and Git index, checks the
repository and version, then checks, tests and builds the application.
See [bootstrap](../../docs/bootstrap.md) for the NIL and Rust requirements
and optional Git hook. For a single stage, use `check`, `test`, `build` or
`run`. To build the starter itself, set `NIL_SDK`
to a compatible SDK or built [NIL Framework checkout](../../docs/bootstrap.md#nil-framework-checkouts),
then run the following.

```sh
./djinn ci
for suite in .execute/djinn/code/scripts/test_*.py; do
    python3 -I "$suite" || exit 1
done
```

Run `./djinn home --report` for local project status or add `--checks` for
run history, index scan summaries and versions. Prepare the optional
[Lambda desktop](../../docs/home.md) and run `./djinn build --home`.
The deprecated web dashboard still builds with `./djinn build --dashboard` and NIL Web.
See [building the starter tools](../../docs/bootstrap.md#build-the-starter-tools)
for the output locations and recovery steps.

The suites use disposable projects, local Git repositories and generated test
data. They require Git, Python and the notebook's cryptography dependency.
For native VCS tests, install Forge using `./setup.sh` and ensure PyYAML and
libzstd are available as described in the bootstrap guide.

## Live development

Set `NIL_SDK` to a built NIL Framework checkout or the directory of a flat SDK
containing `nilbuild`, `nilcompiler`, `nilinterpreter`, `nilstd` and `hive.zip`.
A checkout uses `build/bin`, `nilstd/src` and `hive/live.py`. Use Python 3 and a
bundle built with foreground process support.

```sh
.execute/djinn.an check
.execute/djinn.an test
.execute/djinn.an build
.execute/djinn.an run -- "application argument"
.execute/djinn.an live -- "application argument"
.execute/djinn.an live --project "another project" -- "application argument"
```

`live` applies the project's usual audit gate and asks `nilbuild describe` for
the absolute entry and include paths. Ny, Matrix and Hivemind modules can
import each other through those paths. The selected SDK's `hive.live` runs in
the manifest directory with inherited stdin, stdout and stderr. A normal
return from main leaves the VM waiting for an edit that reruns the program.
A cooperative loop can keep its state and apply valid edits at reload points.
Use Ctrl+C to stop a session, or use `run` for a single invocation.

To debug a Hivemind graph, use `--live-probe FUNCTION ID` with a node ID from
the entry, or select another imported file with `--live-source FILE`. For a
Ny or Matrix source use `--live-line N` with a one-based line number. Events
appear on stderr. `--live-events FILE` also records them in a new private file.
Relative paths use the manifest directory. Add `--live-wait-for-fix` to
keep watching after an initial compile error and start once the source builds.

A local SDK client can pass `--live-events-fd FD` with one end of an inherited
Unix stream socket pair to receive private JSON events. Pass the descriptor
through `subprocess.Popen(..., pass_fds=(fd,))` and read the other end. Use
these options with a watcher that supports them.

```sh
.execute/djinn.an live --live-probe main 1 --live-events session.jsonl
.execute/djinn.an live --live-source code/scale.matrix --live-line 3
```

The bundled interpreter consumes the first separator. Use `--live-args` to
pass application arguments that would otherwise be mistaken for Djinn's
own options, as in `live --live-args -- --project VALUE`. Run the mixed-source
and terminal checks with `python3 -I .execute/djinn/code/scripts/test_live.py`.
