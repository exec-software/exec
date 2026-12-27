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

# SDK discovery, by CAPABILITY rather than by path existence — the same rule
# install-runtime.sh applies.  A directory that merely exists is not an SDK:
# the runtime toolchain is installed once and goes stale, and a stale nilstd
# lacks functions the source calls (directory_names, directory_exists,
# nil.std.markup::escape_text), so building against it fails with confusing
# "undefined identifier" errors that point at the source rather than the SDK.
#
# Two SDK layouts are understood, because the framework ships both:
#   - a flat SDK:        <root>/nilcompiler, <root>/nilstd        (the packaged snapshot)
#   - the framework tree: <root>/build/bin/nilcompiler, <root>/nilstd/src  (the live source)
# The packaged snapshots lag the live source — no snapshot carries both the
# directory functions and nil.std.markup that djinn's doc feature calls — so the
# framework tree is a first-class candidate, not a fallback of last resort.
#
# Each candidate is resolved to a compiler and a stdlib directory, both checked
# for the functions this tool actually calls, and the first capable one wins.
resolve_sdk() {
    _root="$1"
    # Flat SDK layout.  -f guards against a directory of the same name (the
    # framework repo has a nilcompiler/ source directory at its root, and -x is
    # true for a traversable directory).
    if [ -f "$_root/nilcompiler" ] && [ -x "$_root/nilcompiler" ] && [ -f "$_root/nilstd/prelude.ny" ]; then
        compiler="$_root/nilcompiler"
        stdlib="$_root/nilstd"
        return 0
    fi
    # Framework source-tree layout.
    if [ -f "$_root/build/bin/nilcompiler" ] && [ -x "$_root/build/bin/nilcompiler" ] && [ -f "$_root/nilstd/src/prelude.ny" ]; then
        compiler="$_root/build/bin/nilcompiler"
        stdlib="$_root/nilstd/src"
        return 0
    fi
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

compiler=""
stdlib=""
for candidate in \
    "${NIL_SDK:-}" \
    "$exec_dir/djinn-runtime/nil-sdk/bin" \
    "$exec_dir/djinn-runtime/nil-sdk" \
    "$exec_dir/../../exec-nil-framework"
do
    [ -n "$candidate" ] || continue
    if resolve_sdk "$candidate" && stdlib_is_capable "$stdlib"; then
        break
    fi
    compiler=""
    stdlib=""
    # An explicit SDK is a selection, not a hint to try an unrelated SDK.
    if [ -n "${NIL_SDK:-}" ]; then break; fi
done

if [ -z "$compiler" ] || [ -z "$stdlib" ]; then
    printf 'build: set NIL_SDK to a compatible SDK with nilcompiler and nilstd (directory, markup, regular file, text, JSON and foreground process APIs).\n' >&2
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
