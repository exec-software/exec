#!/bin/sh
# Copyright MMVIII - MMXXVI Execute Software. All rights reserved.
# Compatibility installer. Djinn selects the toolchain and builds the manifest.
set -eu
code_dir="$(CDPATH= cd -P -- "$(dirname -- "$0")/.." && pwd)"
root="$(CDPATH= cd -P -- "$code_dir/../../.." && pwd)"
cd -- "$root"
./djinn build --dashboard
artifact="$code_dir/build/djinn-dash"
if [ ! -f "$artifact" ] || [ -L "$artifact" ] || [ ! -x "$artifact" ]; then
    printf 'Expected a bundled dashboard from Djinn. Check the NIL SDK version.\n' >&2
    exit 1
fi
pending="$(mktemp .execute/.djinn-dash.an.XXXXXXXX)"
trap 'rm -f -- "$pending"' EXIT
cp -- "$artifact" "$pending"
chmod 755 "$pending"
mv -fT -- "$pending" .execute/djinn-dash.an
printf 'Installed .execute/djinn-dash.an\n'
