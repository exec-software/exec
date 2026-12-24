#!/bin/sh
# Build the Djinn dashboard server.
#
#   ./scripts/build-dashboard.sh
#
# The manifest nil.dashboard.project.nildata is the single source of truth for
# the entrypoint, include roots and SDK.  This script does not restate them: it
# asks nilbuild to resolve the manifest and uses what comes back, so editing
# the manifest is enough and the two cannot drift apart.
#
# Two steps rather than one, and the reason is a toolchain limit:
#
#   1. `nilbuild check` runs manifest-driven analysis.
#   2. `nilcompiler` emits the artifact, because nilbuild's vm target emits a
#      bare .nil that needs nilinterpreter to run, while djinn.an itself ships
#      as a BUNDLED executable.  The dashboard matches djinn.an.
#
# Why not --target native: measured, not preferred.  Native code generation
# refuses with "nominal aggregate globals are not supported by native
# compilation" -- the dashboard holds its settings and session store as
# record-typed book globals.  Going native means threading both through every
# handler and giving answer-parsed a second return value.  file.* intrinsics
# are NOT the obstacle; read_rooted_snapshot is file.read_rooted_snapshot and
# lowers fine.
#
# Copyright MMVIII - MMXXVI Execute Software.  All rights reserved.
set -eu

code_dir="$(cd -- "$(dirname -- "$0")/.." && pwd)"
exec_dir="$(cd -- "$code_dir/../.." && pwd)"
runtime="$exec_dir/djinn-runtime"
manifest="$code_dir/nil.dashboard.project.nildata"
sdk="$runtime/nil-sdk/bin"

if [ ! -x "$sdk/nilbuild" ]; then
    printf 'build-dashboard: the support toolchain is not installed.\n' >&2
    printf '                 run ./scripts/install-runtime.sh first.\n' >&2
    exit 2
fi
[ -f "$manifest" ] || { printf 'build-dashboard: no manifest at %s\n' "$manifest" >&2; exit 2; }

# Resolve the manifest once and read the fields back out of its nildata.
described="$("$sdk/nilbuild" describe --project "$manifest")"
field() { printf '%s\n' "$described" | sed -n "s/^  $1 is \"\\(.*\\)\"\$/\\1/p" | head -1; }

entry="$(field entry)"
sdk_path="$(field sdkPath)"
out_dir="$(field outputDirectory)"
name="$(field name)"
includes="$(printf '%s\n' "$described" | sed -n '/^  includePaths is an array/,/^  end array/p' \
            | sed -n 's/^    item is "\(.*\)"$/\1/p')"

[ -n "$entry" ] || { printf 'build-dashboard: the manifest resolved no entry.\n' >&2; exit 2; }

printf '  ..   checking %s against the manifest\n' "$name"
"$sdk/nilbuild" check --project "$manifest" >/dev/null

inc_flags=""
for i in $includes; do inc_flags="$inc_flags -I $i"; done
[ -n "$sdk_path" ] && inc_flags="$inc_flags -I $sdk_path"

mkdir -p "$out_dir"
printf '  ..   bundling %s\n' "$name"
# shellcheck disable=SC2086
NIL_STRICT_BOUNDS=1 "$sdk/nilcompiler" $inc_flags "$entry" -o "$out_dir/$name" >/dev/null

cp -- "$out_dir/$name" "$exec_dir/$name.an"
chmod +x "$exec_dir/$name.an"
printf '  ok   %s built and installed to .execute/%s.an\n' "$name" "$name"
