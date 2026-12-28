#!/bin/sh
# build.sh — bundle Djinn with nilcompiler, then install
# the passing build to .execute/djinn.an.
#
# The bundle target is what ships, because the tool is an embedded
# VM and dir.* has no native lowering — a natively built djinn could not
# walk a tree.  That is measured, not preferred.
#
# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
set -eu

script_dir="$(cd -- "$(dirname -- "$0")" && pwd)"
code_dir="$(cd -- "$script_dir/.." && pwd)"
exec_dir="$(cd -- "$code_dir/../.." && pwd)"

# Accept a flat SDK or a built checkout with the standard library mounted
# at nilstd/src. A source directory named nilcompiler is not an executable.
bundle_tools() {
    [ -f "$1/nilcompiler" ] && [ -x "$1/nilcompiler" ] &&
        [ -f "$1/nilinterpreter" ] && [ -x "$1/nilinterpreter" ]
}

resolve_sdk() {
    _root="$1"
    # Flat SDK layout.  -f guards against a directory of the same name (the
    # framework repo has a nilcompiler/ source directory at its root, and -x is
    # true for a traversable directory).
    if bundle_tools "$_root" && [ -f "$_root/nilstd/prelude.ny" ]; then
        compiler="$_root/nilcompiler"
        stdlib="$_root/nilstd"
        return 0
    fi
    # Building the bundle supplies -I explicitly, so a configured CMake
    # build also works before the flat SDK has been installed.
    for bin in build/bin .execute/djinn-void/cmake/bin build/cmake/bin; do
        if bundle_tools "$_root/$bin" && [ -f "$_root/nilstd/src/prelude.ny" ]; then
            compiler="$_root/$bin/nilcompiler"
            stdlib="$_root/nilstd/src"
            return 0
        fi
    done
    return 1
}

# Check both the original documentation APIs and the CMake provider bridge.
stdlib_is_capable() {
    for api in directory_names directory_exists escape_text read_regular_bytes from_bytes to_json run_foreground \
        first_match capture_named run_wait read_line_option inspect_rooted_directory is_input_terminal \
        begin_raw read_available end_raw full_match read_verified_rooted_snapshot; do
        grep -rqs "pub fn $api" "$1" || return 1
    done
    return 0
}

try_sdk() {
    resolve_sdk "$1" && stdlib_is_capable "$stdlib"
}

try_checkout() {
    framework="$1"
    try_sdk "$framework/.execute/djinn-void/sdk" && return 0
    release_file="$framework/VERSION"
    if [ -f "$release_file" ] && [ ! -L "$release_file" ]; then
        release="$(head -c 257 -- "$release_file")"
        # Never substitute an arbitrary path or pick an unrelated cached version.
        case "$release" in *[!0-9.]*) release="" ;; esac
        if [ "${#release}" -lt 256 ] && printf '%s' "$release" | grep -Eq '^[0-9]+[.][0-9]+[.][0-9]+$'; then
            packages="$framework/.execute/djinn-void/packages"
            try_sdk "$packages/nilf-v$release" && return 0
            try_sdk "$packages/nil-framework-v$release" && return 0
        fi
    fi
    try_sdk "$framework" || try_sdk "$framework/sdk"
}

choose_sdk() {
    if [ -n "${NIL_SDK:-}" ]; then
        # An explicit choice never falls through to a different checkout.
        try_sdk "$NIL_SDK" || try_checkout "$NIL_SDK"
        return
    fi
    workspace="$(cd -- "$exec_dir/../.." && pwd)"
    try_sdk "$exec_dir/djinn-runtime/nil-sdk/bin" ||
        try_sdk "$exec_dir/djinn-runtime/nil-sdk" ||
        try_checkout "$workspace/exec-nilf" ||
        try_checkout "$workspace/exec-nil-framework"
}

if ! choose_sdk; then
    printf 'build: set NIL_SDK to a compatible SDK with nilcompiler, nilinterpreter and nilstd.\n' >&2
    exit 2
fi

printf '  ..   building Djinn with nilcompiler (%s)\n' "$compiler"
mkdir -p "$code_dir/build"

# The bundle: nilcompiler embeds the bytecode and the interpreter, which is
# the shape that runs anywhere the SDK runs and carries dir.* support.
NIL_STRICT_BOUNDS=1 "$compiler" -I "$stdlib" -I "$code_dir/src" \
    "$code_dir/src/main.matrix" -o "$code_dir/build/djinn" >/dev/null

# Install the passing build where the pipeline expects the tool.
pending=$(mktemp "$exec_dir/.djinn.an.XXXXXXXX")
trap 'rm -f -- "$pending"' EXIT
cp -- "$code_dir/build/djinn" "$pending"
chmod 755 "$pending"
mv -fT -- "$pending" "$exec_dir/djinn.an"
printf '  ok   djinn built and installed to .execute/djinn.an\n'
