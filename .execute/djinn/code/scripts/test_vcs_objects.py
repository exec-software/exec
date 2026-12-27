# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Offline Forge object reader tests. Every object and Git store is disposable."""

import ctypes
import hashlib
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest


HELPER = Path(__file__).resolve().with_name("vcs_objects.py")
READER = runpy.run_path(str(HELPER))
read_object = READER["read_object"]
object_digest = READER["object_digest"]


def envelope(kind, raw):
    lib = ctypes.CDLL("libzstd.so.1")
    size = ctypes.c_size_t
    lib.ZSTD_compressBound.argtypes = [size]
    lib.ZSTD_compressBound.restype = size
    lib.ZSTD_compress.argtypes = [ctypes.c_void_p, size, ctypes.c_void_p, size, ctypes.c_int]
    lib.ZSTD_compress.restype = size
    out = ctypes.create_string_buffer(lib.ZSTD_compressBound(len(raw)))
    count = lib.ZSTD_compress(out, len(out), raw, len(raw), 3)
    if not 0 < count <= len(out):
        raise RuntimeError("fixture compression failed")
    data = kind + len(raw).to_bytes(4, "little") + out.raw[:count]
    return data, hashlib.sha256(raw).hexdigest()


def blob(payload, mime=None):
    text = payload.hex()
    if not text or text.isdecimal():
        text = f"'{text}'"
    if mime is None:
        mime = "text/plain" if payload and payload.isascii() and b"\0" not in payload else "application/octet-stream"
    raw = f"data: {text}\nmime_type: {mime}\nsize: {len(payload)}\n"
    return envelope(b"b", raw.encode())


class ForgeObjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn forge reader ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {
            "HOME": tmp.name, "PATH": "/usr/bin:/bin",
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
        }

    def put(self, data, digest):
        path = self.root / ".exec/objects" / digest[:2] / digest
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def cli(self, *args, cwd=None, refused=False):
        result = subprocess.run(
            [sys.executable, "-I", "-B", HELPER, *args], cwd=cwd or self.root,
            env=self.env, capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, int(refused))
        self.assertEqual(result.stderr, (READER["ERROR"] + "\n").encode() if refused else b"")
        if refused:
            self.assertEqual(result.stdout, b"")
        return result.stdout

    def test_binary_and_empty_blob_outputs_are_exact(self):
        for payload in (b"", b"12345", bytes(range(256))):
            data, digest = blob(payload)
            path = self.put(data, digest)
            self.assertEqual(object_digest(path), digest)
            kind, record = read_object(data, digest)
            self.assertEqual(kind, "blob")
            self.assertEqual(record["data"], payload)
            self.assertEqual(self.cli(path, digest), payload)

    def test_tree_and_commit_preserve_native_metadata(self):
        _, identifier = blob(b"fixture")
        tree = (
            f"entries:\n  on:\n    name: on\n    object_id: {identifier}\n"
            "    object_type: blob\n    mode: 33188\n"
        ).encode()
        data, digest = envelope(b"t", tree)
        kind, obj = read_object(data, digest)
        self.assertEqual(kind, "tree")
        self.assertEqual(obj["entries"]["on"]["mode"], 0o100644)
        self.assertEqual(self.cli(self.put(data, digest), digest), tree)
        person = (
            "  name: Fixture\n  email: test@example.invalid\n  timestamp: 2026-12-25T00:00:00Z\n"
        )
        commit = (
            f"tree: {digest}\nparents: []\nauthor:\n{person}committer:\n{person}"
            "message: 'checkpoint'\nai_metadata: null\n"
        ).encode()
        data, digest = envelope(b"c", commit)
        kind, obj = read_object(data, digest)
        self.assertEqual(kind, "commit")
        self.assertIsNone(obj["ai_metadata"])
        self.assertEqual(self.cli(self.put(data, digest), digest), commit)

    def test_native_blob_signatures_must_match_the_stored_type(self):
        pairs = ((b"", "application/octet-stream"), (b"\0abc", "application/octet-stream"),
                 (b"\x89PNG\x00", "image/png"), (b"\xff\xd8\xff", "image/jpeg"),
                 (b"GIF89a", "image/gif"), (b"%PDF", "application/pdf"),
                 (b"{}", "application/json"), (b"[]", "application/json"),
                 (b"<?xml", "application/xml"), (b"abc\r\n\t", "text/plain"))
        for payload, expected in pairs:
            with self.subTest(payload=payload):
                kind, record = read_object(*blob(payload, expected))
                self.assertEqual((kind, record["data"]), ("blob", payload))
                wrong = "text/plain" if expected != "text/plain" else "application/octet-stream"
                with self.assertRaises(ValueError):
                    read_object(*blob(payload, wrong))

    def test_reserved_tree_names_and_unusable_commit_metadata_are_refused(self):
        _, oid = blob(b"example")
        for name in (".Git", ".EXEC"):
            tree = (f"entries:\n  {name}:\n    name: {name}\n    object_id: {oid}\n"
                    "    object_type: blob\n    mode: 33188\n")
            with self.assertRaises(ValueError):
                read_object(*envelope(b"t", tree.encode()))
        person = "  name: Agent\n  email: agent@example.invalid\n  timestamp: 2026-12-25T01:02:03Z\n"
        base = (f"tree: {oid}\nparents: []\nauthor:\n{person}committer:\n{person}"
                "message: test\nai_metadata: null\n")
        for original, replacement in (("Agent", "''"), ("Agent", r'"name\tpart"'),
                                      ("2026-12-25", "2026-02-30"), ("message: test", "message: ' '"),
                                      ("parents: []", f"parents: [{oid}, {oid}]")):
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                read_object(*envelope(b"c", base.replace(original, replacement).encode()))

    def test_file_entries_preserve_exact_names_and_allow_only_supported_modes(self):
        _, identifier = blob(b"fixture")

        def entry(mode):
            name = '"\\t leading and trailing \\t"'
            tree = (
                f"entries:\n  {name}:\n    name: {name}\n    object_id: {identifier}\n"
                f"    object_type: blob\n    mode: {mode}\n"
            )
            return read_object(*envelope(b"t", tree.encode()))[1]["entries"]

        for mode in (0o100644, 0o100755):
            self.assertEqual(entry(mode)["\t leading and trailing \t"]["mode"], mode)
        for mode in (0o100600, 0o100777, 0o120000, 0o040000, 0o160000):
            with self.assertRaises(ValueError):
                entry(mode)

    def test_invalid_framing_and_schema_are_refused(self):
        data, digest = blob(b"fixture")
        for bad in (b"", b"x" + data[1:], data[:-1], data + data[5:], data + b"trailing",
                    b"b" + bytes(4) + data[5:], b"b" + b"\xff" * 4 + data[5:]):
            with self.assertRaises(ValueError):
                read_object(bad, digest)
        with self.assertRaises(ValueError):
            read_object(data, "0" * 64)
        for kind, raw in (
            (b"b", b"data: '00'\nmime_type: text/plain\nsize: 2\n"),
            (b"t", b"entries: {}\nentries: {}\n"),
            (b"t", b"entries: []\n"),
            (b"t", b"entries: &empty {}\n"),
            (b"t", b"entries: !custom {}\n"),
            (b"t", b"entries: {}\n---\nentries: {}\n"),
            (b"c", b"message: disposable marker\n"),
        ):
            with self.assertRaises(ValueError):
                read_object(*envelope(kind, raw))
        self.cli(self.put(data[:-1], digest), digest, refused=True)

    def test_object_path_and_links(self):
        data, digest = blob(b"fixture")
        path = self.put(data, digest)
        for bad in (path.parent / digest[2:], path.parent.parent / "xy" / digest,
                    self.root / "elsewhere" / "objects" / digest[:2] / digest):
            with self.assertRaises(ValueError):
                object_digest(bad)
        alias = self.root / "linked"
        alias.symlink_to(self.root, target_is_directory=True)
        self.cli(alias / path.relative_to(self.root), digest, refused=True)
        target = path.rename(self.root / "copy")
        path.symlink_to(target)
        self.cli(path, digest, refused=True)

    def test_git_reads_original_blob_from_root_and_subdirectory(self):
        for algorithm in ("sha1", "sha256"):
            root = self.root / algorithm
            folder = root / "nested"
            folder.mkdir(parents=True)

            def git(*args, data=None):
                return subprocess.run(
                    ["git", *args], input=data, cwd=root, env=self.env,
                    capture_output=True, check=True, timeout=10,
                ).stdout.decode().strip()

            git("init", "--quiet", "--template=", f"--object-format={algorithm}")
            data, digest = blob(bytes(range(256)))
            oid = git("hash-object", "-w", "--stdin", data=data)
            other = git("hash-object", "-w", "--stdin", data=blob(b"replacement")[0])
            git("replace", oid, other)
            for directory in (root, folder):
                self.assertEqual(self.cli(oid, digest, "--git", cwd=directory), bytes(range(256)))
            self.cli(oid[:16], digest, "--git", cwd=root, refused=True)


if __name__ == "__main__":
    unittest.main()
