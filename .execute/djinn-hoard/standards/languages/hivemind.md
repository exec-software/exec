# Hivemind

This draft describes the NIL Framework’s binary Hivemind source format.

## Files and tools

Store source in `.hvb` files and mark the extension as binary in Git. Preserve every byte, including zeroes, high bytes and line-ending sequences. The `exec-nilf-compiler` unit defines the wire identifiers at `exec-nilf/nilcompiler/src/hive_opcodes.def` in a recursive checkout.

Use the existing NIL compiler for semantic checks and code generation. Use `nilassembler --hvb-check` for structure, `--hvb-dump` for node byte ranges and `--hvb-roundtrip` for canonical encoding. Compare canonical output byte for byte when checking a source generator.

## Data and diagnostics

Emit explicit block nodes and length-prefixed payloads. Pass string bytes directly without a source-text escape pass. Treat an inspector's start offset as inclusive and its end offset as exclusive. Keep copyright information in a program string that can be displayed with `--version`.

Djinn hashes Hivemind bytes for integrity. The line-based secrets detector operates on text files and skips binary Hivemind input. Inspect embedded data before distributing any binary source.
