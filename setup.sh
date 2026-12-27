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

# --name initializes the canon. The Git commit gate is strictly opt-in.
debug_mode=no
project_name=""
install_hook=no
install_forge=yes
forge_source=""
offline=no
while [ $# -gt 0 ]; do
    case "$1" in
        --debug) debug_mode=yes ;;
        --install-hook) install_hook=yes ;;
        --without-forge) install_forge=no ;;
        --offline) offline=yes ;;
        --forge-source|--forge-source=*)
            if [ "$1" = --forge-source ]; then
                shift
                forge_source="${1:-}"
            else
                forge_source="${1#--forge-source=}"
            fi
            case "$forge_source" in
                ''|-*) printf '  FAIL --forge-source requires a local Git mirror path\n' >&2
                       exit 2 ;;
            esac ;;
        --name|--name=*)
            if [ "$1" = --name ]; then
                shift
                project_name="${1:-}"
            else
                project_name="${1#--name=}"
            fi
            case "$project_name" in
                ''|-*|*-|*--*|*[!a-z0-9-]*)
                    printf '  FAIL --name requires lowercase words separated by hyphens\n' >&2
                    exit 2 ;;
            esac ;;
        *) printf '  FAIL unknown flag: %s\n' "$1"; exit 2 ;;
    esac
    shift
done
if [ "$install_forge" = no ] && [ -n "$forge_source" ]; then
    printf '  FAIL --forge-source cannot be combined with --without-forge\n' >&2
    exit 2
fi

root="$(cd -- "$(dirname -- "$0")" && pwd -P)" || exit 1
exec_dir="$root/.execute"
script_dir="$exec_dir/djinn/code/scripts"
git_backend="$script_dir/vcs-git.sh"
missing=""

step()  { printf '  ..   %s\n' "$1"; }
ok()    { printf '  ok   %s\n' "$1"; }
warn()  { printf '  --   %s\n' "$1"; }
fail()  { printf '  FAIL %s\n' "$1"; missing="$missing $1"; }
note()  { if [ "$debug_mode" = yes ]; then printf '  [debug] %s\n' "$1"; fi; }

temporary=""
forge_home=""
cleanup_setup() {
    if [ -n "$temporary" ]; then rm -f -- "$temporary"; fi
    if [ -n "$forge_home" ]; then rm -rf -- "$forge_home"; fi
}
trap cleanup_setup EXIT
trap 'exit 1' HUP INT TERM

# Do not let setup reach another tree through a checked-out directory link.
# Check before the first write, including reconciliation and the audit trail.
for local_path in "$root/docs" "$exec_dir" "$exec_dir/djinn-hoard" \
        "$exec_dir/djinn" "$exec_dir/djinn/code" "$script_dir" "$git_backend" \
        "$exec_dir/djinn-runtime" "$exec_dir/djinn-runtime/audits" \
        "$exec_dir/djinn-runtime/logs" "$exec_dir/djinn-runtime/warehouse" \
        "$exec_dir/djinn-runtime/warehouse/.gitkeep" "$exec_dir/djinn.an"; do
    if [ -L "$local_path" ]; then
        fail 'refusing a linked bootstrap path'
        exit 1
    fi
done

printf '\nExecute bootstrap — %s\n' "$(basename -- "$root")"
printf -- '------------------------------------------------\n'

# 1. The runtime areas ship with the repo, each carrying a placeholder keep
#    file — they are NOT generated here.  Setup only verifies they exist, and
#    says so honestly when one is missing.  (djinn-hoard and djinn-runtime are
#    checked below / are real content, not placeholders.)
for area in djinn-void djinn-templates djinn-licensing djinn-api djinn-archive \
            djinn-runtime/audits djinn-runtime/logs djinn-runtime/warehouse; do
    if [ -d "$exec_dir/$area" ] && [ ! -L "$exec_dir/$area" ]; then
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
        name="${doc##*/}"
        if [ -L "$doc" ] || [ -L "$root/docs/$name" ]; then
            fail 'refusing a linked documentation file'
            exit 1
        fi
        [ -f "$doc" ] || continue
        if [ -f "$root/docs/$name" ]; then
            if cmp -s "$doc" "$root/docs/$name"; then
                note "hoard conforms: docs/$name"
            else
                temporary="$(mktemp "$root/docs/.djinn-doc.XXXXXXXX")" &&
                    cp -- "$doc" "$temporary" &&
                    chmod 644 "$temporary" &&
                    mv -fT -- "$temporary" "$root/docs/$name" ||
                    { fail 'could not reconcile the hoard copy'; exit 1; }
                temporary=""
                warn "reconciled docs/$name with the hoard copy"
            fi
        fi
    done
else
    fail "djinn-hoard is missing — the single source of truth is gone"
fi

# 3. Only the empty placeholder and sealed notebook objects are public.
keep="$exec_dir/djinn-runtime/warehouse/.gitkeep"
if [ ! -e "$keep" ]; then
    (set -C; : > "$keep") 2>/dev/null || fail 'cannot create warehouse placeholder'
elif [ ! -f "$keep" ] || [ -s "$keep" ]; then
    fail 'expected an empty warehouse placeholder'
fi

# 4. Use a new private audit file even for two runs within one second.
audit_project="${root##*/}"
case "$audit_project" in
    ''|*[!a-zA-Z0-9._-]*) audit_project="local" ;;
esac
if temporary="$(mktemp "$exec_dir/djinn-runtime/audits/bootstrap-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXXXX.nildata" 2>/dev/null)" &&
        printf 'schema is "execute.audit.v1"\nevent is "bootstrap"\nproject is "%s"\nstamp is "%s"\n' \
        "$audit_project" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$temporary"; then
    temporary=""
    ok "audit trail entry written"
else
    cleanup_setup
    temporary=""
    fail "could not write the audit entry"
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

# 7. A managed project has one canon. Never replace an edited starter, or
# leave Djinn choosing between a new canon and the original by sort order.
write_canon() {
    cat <<EOF
nildata 1
object
  schema is "djinn.project.v1"
  name is "$1"
  version is "v1-rc.1"
  tags is an array
    item is "matrix"
    item is "ny"
  end array
  areas is an array
    item is "code"
    item is "docs"
    item is "logs"
  end array
  build is an object
    output is "djinn-void"
    install is "djinn-runtime"
    inSourceDebug is "code"
  end object
  audit is an object
    enabled is true
    detectors is an array
      item is "secrets"
      item is "integrity"
    end array
    gateBuild is true
    sweepMinutes is 30
  end object
end object
EOF
}

existing=""
for candidate in "$root"/djinn.*.nildata; do
    [ -e "$candidate" ] || [ -L "$candidate" ] || continue
    if [ -n "$existing" ] || [ -L "$candidate" ] || [ ! -f "$candidate" ]; then
        fail 'expected one regular djinn.<name>.nildata project canon at the root'
        exit 1
    fi
    existing="$candidate"
done

if [ -n "$project_name" ]; then
    canon="$root/djinn.$project_name.nildata"
    if [ "$existing" = "$canon" ]; then
        note "project canon already present: $canon (kept)"
    else
        if [ -n "$existing" ] && { [ "$existing" != "$root/djinn.execute.nildata" ] ||
                ! write_canon execute | cmp -s - "$existing"; }; then
            fail "an existing project canon differs from the starter; keep or rename it manually: $existing"
            exit 1
        fi
        temporary="$(mktemp "$root/.djinn-canon.XXXXXXXX")" &&
            write_canon "$project_name" > "$temporary" &&
            chmod 644 "$temporary" &&
            ln -T -- "$temporary" "$canon" || { fail 'could not create project canon'; exit 1; }
        cleanup_setup
        temporary=""
        if [ -n "$existing" ] && ! rm -- "$existing"; then
            rm -- "$canon"
            fail 'could not retire the original starter canon'
            exit 1
        fi
        ok "project canon written: djinn.$project_name.nildata"
    fi
else
    note "no --name given; existing canon kept"
fi

# 8. Reuse only the pinned Forge release. Never invoke init on an existing
# store, including a partial checkout, a non-main branch or a linked path.
valid_forge_head() {
    [ -d "$root/.exec" ] && [ ! -L "$root/.exec" ] &&
        [ -d "$root/.exec/refs" ] && [ ! -L "$root/.exec/refs" ] &&
        [ -f "$root/.exec/refs/HEAD" ] && [ ! -L "$root/.exec/refs/HEAD" ] &&
        printf 'ref: heads/main\n' | cmp -s - "$root/.exec/refs/HEAD"
}
if [ "$install_forge" = yes ]; then
    if [ -e "$root/.exec" ] || [ -L "$root/.exec" ]; then
        valid_forge_head || { fail 'expected an existing regular Forge HEAD on main; no reset performed'; exit 1; }
    fi
    installer="$script_dir/install-forge.py"
    if [ ! -f "$installer" ] || [ -L "$installer" ] ||
            [ ! -f "$exec_dir/djinn.an" ] || [ ! -x "$exec_dir/djinn.an" ]; then
        fail 'Forge requires the starter installer and executable .execute/djinn.an'
        exit 1
    fi
    set --
    if [ -n "$forge_source" ]; then set -- "$@" --source "$forge_source"; fi
    if [ "$offline" = yes ]; then set -- "$@" --offline; fi
    python3 -I -B "$installer" "$@" || { fail 'could not install or verify Forge'; exit 1; }
    if [ ! -e "$root/.exec" ] && [ ! -L "$root/.exec" ]; then
        forge_home="$(mktemp -d "$exec_dir/djinn-void/forge-home.XXXXXXXX")" || exit 1
        (cd -- "$root" && env -i HOME="$forge_home" PATH="${PATH:-/usr/bin:/bin}" \
            "$exec_dir/djinn.an" vcs --backend forge init) ||
            { fail 'Djinn could not initialize Forge'; exit 1; }
        cleanup_setup
        forge_home=""
    fi
    valid_forge_head || { fail 'Forge initialization did not produce a main HEAD'; exit 1; }
    ok 'Forge installed and .exec/refs/HEAD verified'
fi

# 9. Git runs pre-commit from the worktree root with the active index in
# its environment. Keep both intact, including during a partial commit.
if [ "$install_hook" = yes ]; then
    if [ ! -f "$exec_dir/djinn.an" ] || [ ! -x "$exec_dir/djinn.an" ]; then
        fail 'build .execute/djinn.an before installing the pre-commit hook'
        exit 1
    fi
    objects="$script_dir/vcs_objects.py"
    if [ ! -f "$objects" ] || [ -L "$objects" ] ||
            [ ! -f "$git_backend" ] || [ ! -x "$git_backend" ]; then
        fail 'the commit hook requires the Git backend and the Forge object reader'
        exit 1
    fi
    top="$("$git_backend" -C "$root" rev-parse --show-toplevel 2>/dev/null)" || top=""
    if [ "$top" != "$root" ]; then
        fail 'install the hook at the root of a Git worktree'
        exit 1
    fi
    status=0
    "$git_backend" -C "$root" config --get core.hooksPath >/dev/null || status=$?
    if [ "$status" -ne 1 ]; then
        fail 'cannot install the default hook with a configured or unreadable core.hooksPath'
        exit 1
    fi
    hooks="$("$git_backend" -C "$root" rev-parse --path-format=absolute --git-path hooks)" || exit 1
    if [ "$hooks" != "$root/.git/hooks" ] || [ -L "$root/.git" ] || [ -L "$hooks" ]; then
        fail 'refusing to install outside this checkout or through a symlink'
        exit 1
    fi
    mkdir -p -- "$hooks" || { fail 'cannot create Git hooks directory'; exit 1; }
    hook="$hooks/pre-commit"
    # Pin the reviewed bundle in Git's local metadata. A different branch or
    # a later rebuild must not change the scanner a commit invokes. A deliberate
    # reinstallation publishes the new snapshot before switching the hook.
    write_hook() {
        printf '%s\n' '#!/bin/sh' '# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.' \
            "digest=$1" "objects_digest=$2"
        cat <<'HOOK'
scanner="$(dirname -- "$0")/djinn-audit-$digest-$objects_digest"
reader="$scanner.objects.py"
if [ -L "$scanner" ] || [ ! -f "$scanner" ] || [ ! -x "$scanner" ] ||
        ! actual="$(sha256sum < "$scanner")" || [ "${actual%% *}" != "$digest" ]; then
    printf '%s\n' 'Djinn scanner missing or changed. Reinstall the hook from a reviewed kit.' >&2
    exit 1
fi
if [ -L "$reader" ] || [ ! -f "$reader" ] ||
        ! actual="$(sha256sum < "$reader")" || [ "${actual%% *}" != "$objects_digest" ]; then
    printf '%s\n' 'Djinn object reader missing or changed. Reinstall the hook from a reviewed kit.' >&2
    exit 1
fi
exec "$scanner" audit --staged
HOOK
    }
    # Only exact older Djinn templates may be upgraded automatically.
    bundle_only_hook() {
        printf '%s\n' '#!/bin/sh' '# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.' "digest=$1"
        cat <<'HOOK'
scanner="$(dirname -- "$0")/djinn-audit-$digest"
if [ -L "$scanner" ] || [ ! -f "$scanner" ] || [ ! -x "$scanner" ] ||
        ! actual="$(sha256sum < "$scanner")" || [ "${actual%% *}" != "$digest" ]; then
    printf '%s\n' 'Djinn scanner missing or changed. Reinstall the hook from a reviewed kit.' >&2
    exit 1
fi
exec "$scanner" audit --staged
HOOK
    }
    previous_hook() {
        cat <<'HOOK'
#!/bin/sh
# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
exec ./.execute/djinn.an audit --staged
HOOK
    }
    replace_hook=no
    if [ -e "$hook" ] || [ -L "$hook" ]; then
        if [ -L "$hook" ] || [ ! -f "$hook" ] || [ ! -x "$hook" ]; then
            fail 'refusing to replace an existing pre-commit hook'
            exit 1
        fi
        previous="$(sed -n '3s/^digest=\([0-9a-f]\{64\}\)$/\1/p' "$hook")" || exit 1
        previous_objects="$(sed -n '4s/^objects_digest=\([0-9a-f]\{64\}\)$/\1/p' "$hook")" || exit 1
        if previous_hook | cmp -s - "$hook"; then
            replace_hook=yes
        elif [ -n "$previous" ] && bundle_only_hook "$previous" | cmp -s - "$hook"; then
            replace_hook=yes
        elif [ -n "$previous" ] && [ -n "$previous_objects" ] &&
                write_hook "$previous" "$previous_objects" | cmp -s - "$hook"; then
            replace_hook=yes
        else
            fail 'refusing to replace a custom pre-commit hook'
            exit 1
        fi
    fi
    publish_snapshot() {
        temporary="$(mktemp "$hooks/.djinn-scanner.XXXXXXXX")" || exit 1
        cp -- "$1" "$temporary" && chmod "$3" "$temporary" || exit 1
        actual="$(sha256sum < "$temporary")" || exit 1
        if [ "${actual%% *}" != "$4" ]; then
            fail 'the scanner or reader changed during installation'
            exit 1
        fi
        if ! ln -T -- "$temporary" "$2" 2>/dev/null; then
            if [ -L "$2" ] || [ ! -f "$2" ] || { [ "$3" = 500 ] && [ ! -x "$2" ]; } ||
                    ! cmp -s "$temporary" "$2"; then
                fail 'refusing to overwrite a local scanner or reader snapshot'
                exit 1
            fi
        fi
        cleanup_setup
        temporary=""
    }
    digest="$(sha256sum < "$exec_dir/djinn.an")" || exit 1
    digest="${digest%% *}"
    objects_digest="$(sha256sum < "$objects")" || exit 1
    objects_digest="${objects_digest%% *}"
    scanner="$hooks/djinn-audit-$digest-$objects_digest"
    publish_snapshot "$exec_dir/djinn.an" "$scanner" 500 "$digest"
    publish_snapshot "$objects" "$scanner.objects.py" 400 "$objects_digest"
    temporary="$(mktemp "$hooks/.djinn-pre-commit.XXXXXXXX")" || exit 1
    write_hook "$digest" "$objects_digest" > "$temporary" && chmod 700 "$temporary" || exit 1
    if [ "$replace_hook" = yes ]; then
        if cmp -s "$temporary" "$hook"; then
            ok 'Djinn pre-commit hook already installed'
        else
            mv -fT -- "$temporary" "$hook" || exit 1
            temporary=""
            ok 'updated Djinn pre-commit hook and local scanner'
        fi
    elif ln -T -- "$temporary" "$hook" 2>/dev/null; then
        ok 'installed Djinn pre-commit hook and local scanner (audit --staged)'
    else
        fail 'could not install pre-commit without replacing an existing hook'
        exit 1
    fi
fi

ok 'runtime layout ready'
printf '\nNext: continue in Djinn — .execute/djinn.an once it is built.\n\n'
exit 0
