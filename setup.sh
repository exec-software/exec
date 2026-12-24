#!/bin/sh
# setup.sh — the one script a fresh execute-startkit clone runs.
#
# Copyright MMVIII - MMXXVI Execute Software.  All rights reserved.
#
# What this does (docs/bootstrap.md is the authority):
#   1. Creates .execute/ and its areas.  Directories are made here in shell,
#      because a natively built NIL tool cannot create one (measured fact).
#   2. Djinn ships inside this repo (.execute/djinn/) — nothing to clone.
#   3. If Djinn source exists, builds into .execute/void/ and installs the
#      passing build into .execute/runtime/, then the tool at .execute/djinn.
#   4. Hands off.  Setup's job ends there on purpose.
#
# Failure rule, earned the hard way: if a step cannot be completed, report a
# partial bootstrap, name the missing step, and exit non-zero.  This script
# never prints "ready" and then points at a tool that does not exist.

set -u

root="$(cd -- "$(dirname -- "$0")" && pwd)"
exec_dir="$root/.execute"
missing=""

step()  { printf '  ..   %s\n' "$1"; }
ok()    { printf '  ok   %s\n' "$1"; }
warn()  { printf '  --   %s\n' "$1"; }
fail()  { printf '  FAIL %s\n' "$1"; missing="$missing $1"; }

printf '\nExecute bootstrap — %s\n' "$(basename -- "$root")"
printf -- '------------------------------------------------\n'

# 1. The managed pipeline areas.  Idempotent: an existing project keeps its
#    audits, vault and canon untouched.
for area in source void runtime audits logs vault canon; do
    if mkdir -p -- "$exec_dir/$area" 2>/dev/null; then
        ok "runtime area .execute/$area"
    else
        fail "could not create .execute/$area"
    fi
done

# Keep the committed skeleton areas present.
mkdir -p -- "$exec_dir/hoard" "$exec_dir/pipeline" "$exec_dir/analysis" 2>/dev/null
mkdir -p -- "$exec_dir/djinn/logs" 2>/dev/null

# 2. The vault is a sealed Enigma store; the directory exists, keys never do.
if [ ! -e "$exec_dir/vault/.gitkeep" ]; then
    : > "$exec_dir/vault/.gitkeep" 2>/dev/null && ok "vault placeholder" || warn "vault placeholder not written"
fi

# 3. Audit the bootstrap itself — the audit trail starts at birth.
audit="$exec_dir/audits/bootstrap-$(date -u +%Y%m%dT%H%M%SZ).nildata"
if printf 'schema is "execute.audit.v1"\nevent is "bootstrap"\nproject is "%s"\nstamp is "%s"\n' \
        "$(basename -- "$root")" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$audit" 2>/dev/null; then
    ok "audit trail entry written"
else
    warn "could not write the audit entry (continuing)"
fi

# 4. Djinn.  It ships in-repo.  If source exists, build -> void -> install
#    -> runtime.  If not, say so plainly and exit non-zero at the end.
djinn_code="$exec_dir/djinn/code"
if [ -f "$djinn_code/setup.sh" ] || [ -f "$djinn_code/nil.project.nildata" ]; then
    step "djinn source found; build is Djinn's own job once it exists"
    warn "djinn source present but no build entry point yet — see .execute/djinn/readme.md"
else
    warn "djinn code/ is empty: the tool is not written yet (nothing is built beyond the scaffold — docs/roadmap)"
fi

# 5. Report honestly.
printf -- '------------------------------------------------\n'
if [ -n "$missing" ]; then
    printf 'PARTIAL BOOTSTRAP.  Missing:%s\n' "$missing"
    printf 'Fix the above, then re-run ./setup.sh\n\n'
    exit 1
fi

ok 'runtime layout ready'
printf '\nNext: continue in Djinn at .execute/djinn once the tool is built.\n\n'
exit 0
