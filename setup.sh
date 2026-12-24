#!/bin/sh
# setup.sh — the one script a fresh execute-startkit clone runs.
#
# Copyright MMVIII - MMXXVI Execute Software.  All rights reserved.
#
# The layout (docs are in djinn-hoard, which is the gospel):
#
#   .execute/
#   ├── djinn.an           the built tool, installed at the root of .execute
#   │                      (.an: Anomalous has no file extensions; the tool
#   │                      is an embedded VM, so the extension is the same
#   │                      on every OS)
#   ├── djinn/             Djinn's in-source working folder; all code in code/
#   ├── djinn-hoard/       the gospel documents: canon, standards, prompts,
#   │                      templates, profiles.  Everything conforms to this.
#   ├── djinn-runtime/     compiled support applications, versioned.  Support
#   │                      tools are cloned into void, built, and installed
#   │                      here, organized and versioned.  The Enigma
#   │                      databases live under runtime/warehouse.
#   ├── djinn-void/        the void: temp clones, scratch, trash.  Never canon.
#   ├── djinn-templates/   what djinn.an generates from the hoard templates
#   └── djinn-licensing/   licensing artifacts djinn.an produces
#
# Failure rule, earned the hard way: if a step cannot be completed, report a
# partial bootstrap, name the missing step, and exit non-zero.  This script
# never prints "ready" and then points at a tool that does not exist.

set -u

# Flags.  --debug runs verbosely; --name records the project name.
debug_mode=no
project_name=""
while [ $# -gt 0 ]; do
    case "$1" in
        --debug) debug_mode=yes ;;
        --name)  shift; project_name="${1:-}" ;;
        --name=*) project_name="${1#--name=}" ;;
        *) printf '  FAIL unknown flag: %s\n' "$1"; exit 2 ;;
    esac
    shift
done

root="$(cd -- "$(dirname -- "$0")" && pwd)"
exec_dir="$root/.execute"
missing=""

step()  { printf '  ..   %s\n' "$1"; }
ok()    { printf '  ok   %s\n' "$1"; }
warn()  { printf '  --   %s\n' "$1"; }
fail()  { printf '  FAIL %s\n' "$1"; missing="$missing $1"; }
note()  { if [ "$debug_mode" = yes ]; then printf '  [debug] %s\n' "$1"; fi; }

printf '\nExecute bootstrap — %s\n' "$(basename -- "$root")"
printf -- '------------------------------------------------\n'

# 1. The runtime areas ship with the repo, each carrying a placeholder keep
#    file — they are NOT generated here.  Setup only verifies they exist, and
#    says so honestly when one is missing.  (djinn-hoard and djinn-runtime are
#    checked below / are real content, not placeholders.)
for area in djinn-void djinn-templates djinn-licensing djinn-api djinn-archive \
            djinn-runtime/audits djinn-runtime/logs djinn-runtime/warehouse; do
    if [ -d "$exec_dir/$area" ]; then
        ok "runtime area .execute/$area"
    else
        fail "runtime area .execute/$area is missing (ships with the repo — was it deleted?)"
    fi
done

# 2. The hoard is the single source of truth — the gospel.  Everything,
#    including Djinn itself and every sandbox project, conforms to the files
#    already in djinn-hoard.  If it is gone, nothing can be trusted, so fail.
hoard="$exec_dir/djinn-hoard"
if [ -d "$hoard" ]; then
    ok "hoard present (the gospel): .execute/djinn-hoard"
    # Conformance check: corp docs that exist in both places must match.
    for doc in "$hoard"/*.md; do
        [ -f "$doc" ] || continue
        name="$(basename -- "$doc")"
        if [ -f "$root/docs/$name" ]; then
            if cmp -s "$doc" "$root/docs/$name"; then
                note "hoard conforms: docs/$name"
            else
                warn "docs/$name differs from the hoard copy — hoard wins; reconciled"
                cp -- "$doc" "$root/docs/$name"
            fi
        fi
    done
else
    fail "djinn-hoard is missing — the single source of truth is gone"
fi

# 3. The vault placeholder: sealed Enigma store directory; keys never commit.
if [ ! -e "$exec_dir/djinn-runtime/warehouse/.gitkeep" ]; then
    : > "$exec_dir/djinn-runtime/warehouse/.gitkeep" 2>/dev/null \
        && ok "warehouse placeholder" || warn "warehouse placeholder not written"
fi

# 4. Audit the bootstrap itself — the audit trail starts at birth.
audit="$exec_dir/djinn-runtime/audits/bootstrap-$(date -u +%Y%m%dT%H%M%SZ).nildata"
if printf 'schema is "execute.audit.v1"\nevent is "bootstrap"\nproject is "%s"\nstamp is "%s"\n' \
        "$(basename -- "$root")" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$audit" 2>/dev/null; then
    ok "audit trail entry written"
else
    warn "could not write the audit entry (continuing)"
fi

# 5. Djinn.  Source lives in .execute/djinn/code; the exe installs to
#    .execute/djinn.an.  If the code is not written yet, say so plainly.
if [ -d "$exec_dir/djinn/code" ] && [ -n "$(ls -A "$exec_dir/djinn/code" 2>/dev/null)" ]; then
    step "djinn code present; build is Djinn's own job once it exists"
    if [ -x "$exec_dir/djinn.an" ]; then
        ok "djinn.an installed"
    else
        warn "djinn code present but djinn.an is not built yet"
    fi
else
    warn "djinn/code is empty: the tool is not written yet (nothing is built beyond the scaffold)"
fi

# 6. Report honestly.
printf -- '------------------------------------------------\n'
if [ -n "$missing" ]; then
    printf 'PARTIAL BOOTSTRAP.  Missing:%s\n' "$missing"
    printf 'Fix the above, then re-run ./setup.sh\n\n'
    exit 1
fi

# 7. The project canon: djinn.<name>.nildata at the PROJECT ROOT, not under
#    .execute/.  This is the project's declared form.  It carries TAGS, not
#    workflows: the tags say what the project is (c, matrix, ny, rust, ...),
#    and the build system knows internally how each tag builds and where it
#    installs.  Individual projects arrange their own space outside .execute
#    however their language requires; Djinn routes builds to the right target
#    from the tags.  Written on first run (--name); kept after.
if [ -n "$project_name" ]; then
    canon="$root/djinn.$project_name.nildata"
    if [ -f "$canon" ]; then
        note "project canon already present: $canon (kept)"
    elif printf 'nildata 1\nobject\n  schema is "djinn.project.v1"\n  name is "%s"\n  version is "v1-rc.1"\n  tags is an array\n    item is "matrix"\n    item is "ny"\n  end array\n  areas is an array\n    item is "code"\n    item is "docs"\n    item is "logs"\n  end array\n  build is an object\n    output is "djinn-void"\n    install is "djinn-runtime"\n    in-source-debug is "code"\n  end object\nend object\n' "$project_name" > "$canon" 2>/dev/null; then
        ok "project canon written: djinn.$project_name.nildata"
        note "canon at $canon — the build pipeline reads this"
    else
        fail "could not write the project canon"
    fi
else
    note "no --name given; existing canon kept"
fi

ok 'runtime layout ready'
printf '\nNext: continue in Djinn — .execute/djinn.an once it is built.\n\n'
exit 0
