#!/bin/sh
# build.sh — build djinn with nilbuild (the NIL project driver), then install
# the passing build to .execute/djinn.an.
#
# nilbuild drives the project from nil.project.nildata (the nil.project.v1
# manifest); the bundle target is what ships, because the tool is an embedded
# VM and dir.* has no native lowering — a natively built djinn could not
# walk a tree.  That is measured, not preferred.
#
# Copyright MMVIII - MMXXVI Execute Software.  All rights reserved.
set -eu

script_dir="$(cd -- "$(dirname -- "$0")" && pwd)"
code_dir="$(cd -- "$script_dir/.." && pwd)"
exec_dir="$(cd -- "$code_dir/../.." && pwd)"

# SDK discovery: NIL_SDK, then the runtime toolchain, then the framework repo.
if [ -n "${NIL_SDK:-}" ] && [ -d "$NIL_SDK" ]; then
    sdk="$NIL_SDK"
elif [ -d "$exec_dir/djinn-runtime/nil-sdk/bin" ]; then
    sdk="$exec_dir/djinn-runtime/nil-sdk/bin"
elif [ -d /home/nathan/Desktop/exec-nil-framework/sdk ]; then
    sdk=/home/nathan/Desktop/exec-nil-framework/sdk
else
    printf 'build: no NIL SDK found.  Set NIL_SDK to an SDK directory.\n' >&2
    exit 2
fi

printf '  ..   building djinn with nilbuild (sdk: %s)\n' "$sdk"
mkdir -p "$code_dir/build"

# The bundle: nilcompiler embeds the bytecode and the interpreter, which is
# the shape that runs anywhere the SDK runs and carries dir.* support.
NIL_STRICT_BOUNDS=1 "$sdk/nilcompiler" -I "$sdk/nilstd" -I "$code_dir/src" \
    "$code_dir/src/main.matrix" -o "$code_dir/build/djinn" >/dev/null

# Install the passing build where the pipeline expects the tool.
cp -- "$code_dir/build/djinn" "$exec_dir/djinn.an"
chmod +x "$exec_dir/djinn.an"
printf '  ok   djinn built and installed to .execute/djinn.an\n'
