#!/bin/sh
# Install the support toolchain into djinn-runtime/.
#
#   ./scripts/install-runtime.sh
#   NIL_SDK=/path/to/sdk NILWEB=/path/to/nil-web ./scripts/install-runtime.sh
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
# The SDK is chosen by CAPABILITY, not by version string or path.  nil-web
# needs read_rooted_snapshot and from_bytes, which the published 1.0.0 SDK
# does not have; picking by "newest" or by a pinned hash both go stale, and a
# pinned hash is what this script exists to remove.
#
# Copyright MMVIII - MMXXVI Execute Software.  All rights reserved.
set -eu

code_dir="$(cd -- "$(dirname -- "$0")/.." && pwd)"
exec_dir="$(cd -- "$code_dir/../.." && pwd)"
runtime="$exec_dir/djinn-runtime"
store="$HOME/Desktop/exec-nil-framework/.sdk.store/versions"

# --- Does this SDK carry the API nil-web actually calls?
sdk_is_capable() {
    _s="$1"
    [ -x "$_s/nilcompiler" ] && [ -x "$_s/nilinterpreter" ] && [ -d "$_s/nilstd" ] || return 1
    grep -rqs "read_rooted_snapshot" "$_s/nilstd" || return 1
    grep -rqs "fn from_bytes" "$_s/nilstd" || return 1
    return 0
}

printf '  ..   locating an SDK that carries the nil-web API\n'
sdk=""
if [ -n "${NIL_SDK:-}" ]; then
    if sdk_is_capable "$NIL_SDK"; then sdk="$NIL_SDK"
    else printf 'install-runtime: NIL_SDK lacks read_rooted_snapshot/from_bytes.\n' >&2; exit 2; fi
else
    # Newest first, but capability still decides.
    for c in $(ls -1dt "$store"/* 2>/dev/null); do
        if sdk_is_capable "$c"; then sdk="$c"; break; fi
    done
fi
[ -n "$sdk" ] || { printf 'install-runtime: no capable SDK found.  Set NIL_SDK.\n' >&2; exit 2; }
printf '  ok   sdk  %s\n' "$sdk"

# --- nil-web: a source library.  NIL has no library linker, so "installed"
#     means its source tree sits on the include path.
web=""
for c in "${NILWEB:-}" "$HOME/Desktop/exec-nil-framework-web"; do
    [ -n "$c" ] && [ -d "$c/src/nilweb" ] && { web="$c"; break; }
done
[ -n "$web" ] || { printf 'install-runtime: no nil-web source found.  Set NILWEB.\n' >&2; exit 2; }
printf '  ok   nil-web  %s\n' "$web"

# --- Install.
printf '  ..   installing into djinn-runtime/\n'
rm -rf "$runtime/nil-sdk" "$runtime/nil-web"
mkdir -p "$runtime/nil-sdk/bin" "$runtime/nil-web"
cp -a "$sdk/." "$runtime/nil-sdk/bin/"
cp -a "$web/src" "$runtime/nil-web/src"
[ -d "$web/docs" ] && cp -a "$web/docs" "$runtime/nil-web/docs" || true

sdk_id="$(basename "$sdk")"
web_rev="$(git -C "$web" rev-parse --short HEAD 2>/dev/null || echo unknown)"
web_desc="$(git -C "$web" describe --always --dirty 2>/dev/null || echo unknown)"

cat > "$runtime/installed.nildata" <<NILEOF
nildata 1
object
  schema is "djinn.runtime.installed.v1"
  installedAt is "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  sdk is an object
    id is "$sdk_id"
    origin is "$sdk"
    path is "djinn-runtime/nil-sdk/bin"
    chosenBy is "capability: read_rooted_snapshot, from_bytes"
  end object
  nilweb is an object
    revision is "$web_rev"
    described is "$web_desc"
    origin is "$web"
    path is "djinn-runtime/nil-web/src"
    note is "source library; NIL has no library linker, so it is installed as source on the include path"
  end object
end object
NILEOF

printf '  ok   nil-sdk  %s\n' "$(du -sh "$runtime/nil-sdk" | cut -f1)"
printf '  ok   nil-web  %s  (rev %s)\n' "$(du -sh "$runtime/nil-web" | cut -f1)" "$web_rev"
printf '  ok   recorded in djinn-runtime/installed.nildata\n'
