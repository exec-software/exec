#!/bin/sh
# Install the support toolchain into djinn-runtime/.
#
#   ./scripts/install-runtime.sh
#   NIL_SDK=/path/to/sdk NILWEB=/path/to/nil-web ./scripts/install-runtime.sh
# Look beside the kit for exec-nilf and exec-nilf-web, with the former
# checkout names as fallbacks. A refresh preserves the previous managed
# installation under djinn-void for recovery.
#
# layout.md: "Support tools are cloned into the void, built, and installed
# here."  This is the install half.  What lands in djinn-runtime/ is an
# artifact and is gitignored; this script is the committed recipe, so the
# install is reproducible from a clean clone.
#
# The SDK is NOT committed and cannot be: nilcompiler alone is 43.7 MB and
# nilassembler 40.6 MB, both past the 10 MB shard ceiling, and an executable
# cannot be sharded and still run.
#
# Prefer the SDK published by ./djinn sdk, then the version-matched CMake
# package, then older layouts. Check the actual tools and nil-web APIs too.
#
# Copyright MMVIII - MMXXVI Execute Software.  All rights reserved.
set -eu

fail() { printf 'install-runtime: %s\n' "$1" >&2; exit 2; }
unset CDPATH
script_dir="$(cd -- "$(dirname -- "$0")" && pwd -L)"
[ ! -L "$0" ] && [ "$script_dir" = "$(cd -- "$script_dir" && pwd -P)" ] ||
    fail 'refusing a linked installer path'
code_dir="$(cd -- "$script_dir/.." && pwd)"
exec_dir="$(cd -- "$code_dir/../.." && pwd)"
runtime="$exec_dir/djinn-runtime"
void="$exec_dir/djinn-void"
workspace="$(cd -- "$exec_dir/../.." && pwd)"
for area in "$runtime" "$void"; do
    [ -d "$area" ] && [ ! -L "$area" ] || fail 'expected real runtime and void directories'
done

# --- Does this SDK carry the API nil-web actually calls?
sdk_is_capable() {
    _s="$1"
    for tool in nilbuild nilcompiler nilinterpreter; do
        [ -f "$_s/$tool" ] && [ -x "$_s/$tool" ] || return 1
    done
    [ -f "$_s/nilstd/prelude.ny" ] || return 1
    grep -rqs "read_rooted_snapshot" "$_s/nilstd" || return 1
    grep -rqs "fn from_bytes" "$_s/nilstd" || return 1
    return 0
}

# Within one layout, take the most recently updated capable package.
# Skip linked candidates and linked ancestors in automatic discovery.
select_sdk() {
    sdk=""
    for candidate do
        [ -d "$candidate" ] && [ ! -L "$candidate" ] || continue
        [ -z "$sdk" ] || [ "$candidate" -nt "$sdk" ] || continue
        [ "$(cd -- "$candidate" && pwd -P)" = "$candidate" ] || continue
        if sdk_is_capable "$candidate"; then sdk="$candidate"; fi
    done
    [ -n "$sdk" ]
}

# The SDK publisher can activate a single generation with an sdk symlink.
# Only accept a direct child of the adjacent store. select_sdk also checks
# the generation itself and its ancestors for links.
select_current_sdk() {
    current="$1/sdk"
    if [ -L "$current" ]; then
        target="$(readlink -- "$current")" || return 1
        case "$target" in
            /*) current="$target" ;;
            *) current="$1/$target" ;;
        esac
        [ "${current%/*}" = "$1/.sdk.store/versions" ] || return 1
    fi
    select_sdk "$current"
}

printf '  ..   locating an SDK that carries the nil-web API\n'
sdk=""
if [ -n "${NIL_SDK:-}" ]; then
    sdk="$(cd -- "$NIL_SDK" && pwd -P)" || fail 'cannot open NIL_SDK'
    sdk_is_capable "$sdk" || fail 'NIL_SDK lacks the build tools, prelude or nil-web APIs'
    sdk_origin=NIL_SDK
else
    for sdk_origin in exec-nilf exec-nil-framework; do
        framework="$workspace/$sdk_origin"
        [ -d "$framework" ] && [ ! -L "$framework" ] || continue
        output="$framework/.execute/djinn-void"
        select_current_sdk "$output" && break
        packages="$output/packages"
        release_file="$framework/VERSION"
        if [ -f "$release_file" ] && [ ! -L "$release_file" ]; then
            release="$(head -c 257 -- "$release_file")"
            case "$release" in *[!0-9.]*) release="" ;; esac
            if [ "${#release}" -lt 256 ] && printf '%s' "$release" | grep -Eq '^[0-9]+[.][0-9]+[.][0-9]+$'; then
                select_sdk "$packages/nilf-v$release" && break
                select_sdk "$packages/nil-framework-v$release" && break
            fi
        fi
        select_current_sdk "$framework" && break
        select_sdk "$framework/.sdk.store/versions"/* && break
    done
fi
[ -n "$sdk" ] || fail 'no capable packaged SDK found. Set NIL_SDK.'

# --- nil-web: a source library.  NIL has no library linker, so "installed"
#     means its source tree sits on the include path.
web="${NILWEB:-}"
if [ -n "$web" ]; then
    web_origin=NILWEB
else
    for web_origin in exec-nilf-web exec-nil-framework-web; do
        candidate="$workspace/$web_origin"
        [ -d "$candidate/src/nilweb" ] && [ ! -L "$candidate" ] || continue
        web="$candidate"
        break
    done
fi
[ -n "$web" ] && [ -d "$web/src/nilweb" ] || fail 'no nil-web source found. Set NILWEB.'
web="$(cd -- "$web" && pwd -P)"

# --- Install.
printf '  ..   installing into djinn-runtime/\n'
# Guard the three destinations together. Never truncate an existing file or
# delete an unrecognized directory. Only this invocation's staging tree is
# disposable, even when copying a source or publishing a directory fails.
lock="$void/.install-runtime.lock"
mkdir -m 700 -- "$lock" || fail 'runtime install already in progress or interrupted'
previous=""
published=""
done_install=no
move_new() {
    mv -nT -- "$1" "$2" && [ ! -e "$1" ] && [ ! -L "$1" ]
}
cleanup() {
    trap - EXIT HUP INT TERM
    if [ "$done_install" = no ]; then
        for name in $published; do
            [ -e "$lock/$name" ] || move_new "$runtime/$name" "$lock/$name" || :
        done
        if [ -n "$previous" ]; then
            for name in nil-sdk nil-web installed.nildata; do
                [ ! -e "$previous/$name" ] || move_new "$previous/$name" "$runtime/$name" ||
                    printf 'install-runtime: previous files retained under djinn-void\n' >&2
            done
            rmdir -- "$previous" 2>/dev/null || :
        fi
    fi
    rm -rf -- "$lock"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
receipt="$runtime/installed.nildata"
for name in nil-sdk nil-web installed.nildata; do
    [ ! -L "$runtime/$name" ] || fail 'refusing a linked runtime target'
done
if [ -e "$receipt" ] || [ -e "$runtime/nil-sdk" ] || [ -e "$runtime/nil-web" ]; then
    [ -f "$receipt" ] && [ -d "$runtime/nil-sdk" ] && [ -d "$runtime/nil-web" ] &&
        grep -Fxq '  schema is "djinn.runtime.installed.v1"' "$receipt" ||
        fail 'refusing to replace an incomplete or unrecognized installation'
fi

copy_tree() {
    for output in "$runtime/" "$lock/"; do
        case "$output" in "${1%/}/"*) fail 'output cannot be inside an input tree' ;; esac
    done
    unusual="$(find "$1" ! -type d ! -type f -print -quit)" || fail 'cannot inspect toolchain'
    [ -z "$unusual" ] || fail 'links and special files are not supported in runtime inputs'
    cp -a -- "$1" "$2"
}
mkdir -- "$lock/nil-sdk" "$lock/nil-web"
copy_tree "$sdk" "$lock/nil-sdk/bin"
copy_tree "$web/src" "$lock/nil-web/src"
if [ -e "$web/docs" ] || [ -L "$web/docs" ]; then
    [ -d "$web/docs" ] || fail 'expected a nil-web docs directory'
    copy_tree "$web/docs" "$lock/nil-web/docs"
fi

sdk_id="$(basename "$sdk")"
case "$sdk_id" in *[!a-zA-Z0-9._+-]*) sdk_id=local ;; esac
web_rev=unknown
web_desc=unknown
if [ -e "$web/.git" ] && [ ! -L "$script_dir/vcs-git.sh" ]; then
    web_rev="$("$script_dir/vcs-git.sh" -C "$web" rev-parse --short HEAD 2>/dev/null || echo unknown)"
    web_desc="$("$script_dir/vcs-git.sh" -C "$web" describe --always --dirty 2>/dev/null || echo unknown)"
fi
case "$web_desc" in *[!a-zA-Z0-9._+/-]*) web_desc=unknown ;; esac

cat > "$lock/installed.nildata" <<NILEOF
nildata 1
object
  schema is "djinn.runtime.installed.v1"
  installedAt is "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  sdk is an object
    id is "$sdk_id"
    origin is "$sdk_origin"
    path is "djinn-runtime/nil-sdk/bin"
    chosenBy is "capability: read_rooted_snapshot, from_bytes"
  end object
  nilweb is an object
    revision is "$web_rev"
    described is "$web_desc"
    origin is "$web_origin"
    path is "djinn-runtime/nil-web/src"
    note is "source library; NIL has no library linker, so it is installed as source on the include path"
  end object
end object
NILEOF

if [ -e "$receipt" ]; then
    previous="$(mktemp -d "$void/previous-runtime.XXXXXXXX")"
    for name in installed.nildata nil-sdk nil-web; do
        move_new "$runtime/$name" "$previous/$name" || fail 'cannot preserve previous runtime'
    done
fi
for name in nil-sdk nil-web installed.nildata; do
    published="$name $published"
    move_new "$lock/$name" "$runtime/$name" || fail 'cannot publish the staged runtime'
done
done_install=yes
if [ -n "$previous" ]; then
    printf '  ok   previous runtime retained in djinn-void/%s\n' "${previous##*/}"
fi

printf '  ok   nil-sdk  %s\n' "$(du -sh "$runtime/nil-sdk" | cut -f1)"
printf '  ok   nil-web  %s  (rev %s)\n' "$(du -sh "$runtime/nil-web" | cut -f1)" "$web_rev"
printf '  ok   recorded in djinn-runtime/installed.nildata\n'
