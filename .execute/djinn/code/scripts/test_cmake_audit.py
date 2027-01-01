# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Local only. Every credential-shaped string is synthesized in a temporary fixture."""

import contextlib
import io
import os
from pathlib import Path
import runpy
import secrets
import tempfile
import unittest
from unittest.mock import patch


GATE = runpy.run_path(str(Path(__file__).with_name("cmake_audit.py")))
audit_tree = GATE["audit_tree"]
audit_file = GATE["audit_file"]
audit_arguments = GATE["audit_arguments"]


class CMakeAuditTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="cmake audit ")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.root = self.folder / "source tree"
        self.root.mkdir()
        self.canary = secrets.token_hex(18)
        self.marker = ("gh" + "p_" + self.canary).encode()

    def put(self, name, data=None):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.marker if data is None else data)
        return path

    def refused(self, call, argument):
        with self.assertRaises(ValueError) as error:
            call(argument)
        message = str(error.exception)
        self.assertFalse(self.canary in message, "credential leaked into diagnostics")
        self.assertNotIn("\n", message)
        return message

    def test_all_source_names_and_real_unit_contents_are_checked(self):
        self.put("vendor/unit/.git", b"gitdir: ../../.git/modules/unit\n")
        for name in ("CMakeLists.txt", "CMakePresets.json", "cmake/sample.cmake",
                     ".env", ".github/workflows/build.yml", ".execute/code/file.cxx",
                     "vendor/unit/src/app.cpp", "src/helper.HPP", "config.h.in",
                     "modules.py/unusual", "src/build/actual.c", ".gitmodules"):
            with self.subTest(name=name):
                file = self.put(name, b"safe\n" + self.marker)
                self.assertIn("line 2", self.refused(audit_tree, self.root))
                file.unlink()

    def test_only_managed_outputs_and_configured_root_build_are_skipped(self):
        for area in (".git", ".execute/djinn-void", ".execute/djinn-runtime/audits",
                     ".execute/djinn-runtime/logs", ".execute/djinn-runtime/nil-sdk",
                     "unit/.execute/djinn-void", "unit/.execute/djinn-runtime/logs"):
            self.put(area + "/cache.txt")
        self.put("build/main.cpp")
        self.refused(audit_tree, self.root)
        self.put("build/CMakeCache.txt", b"# generated\n")
        audit_tree(self.root)
        self.refused(audit_tree, self.root / "unit/.execute/djinn-void")
        for path in ("target/source.c", "dist/source.c", "my/djinn-void/source.cpp",
                     ".execute/djinn-runtime/config.txt", "unit/build/source.c"):
            with self.subTest(path=path):
                source = self.put(path)
                self.refused(audit_tree, self.root)
                source.unlink()

    def test_providers_keys_urls_and_passwords(self):
        data = self.canary.encode()
        fixtures = (
            b"AK" + b"IA" + data.upper()[:16], b"AI" + b"za" + data,
            b"sk_" + b"live_" + data, b"xox" + b"b-" + data,
            b"sk" + b"-" + data, b"Authorization: Bearer " + data,
            b'{"token": "' + data + b'"}', b'secret = "' + data + b'"',
            b"-----BEGIN " + b"ENCRYPTED PRIVATE KEY-----",
            b"https://service:" + data + b"@example.invalid",
            b'const char *pass' + b'word = "' + data + b'";',
            b'set(SERVICE_PASS' + b'WORD "' + data + b'")',
            b'{"client_secret":\n "' + data + b'"}',
            b"PASSWORD = " + data,
            ("pass" + "word=" + self.canary).encode("utf-16-le"),
        )
        for index, fixture in enumerate(fixtures):
            with self.subTest(index=index):
                self.refused(audit_file, self.put("build.cmake", fixture))

    def test_options_are_checked_without_disclosing_arguments(self):
        for index, args in enumerate((
            ["-DDB_PASS" + "WORD:STRING=" + self.canary],
            ["--password", self.canary],
            ["-DURL=https://reader:" + self.canary + "@example.invalid"],
            ["--target", self.marker.decode()],
        )):
            with self.subTest(index=index):
                self.refused(audit_arguments, args)

    def test_local_vault_files_are_refused_before_binary_detection(self):
        for magic in (b"DJINNK01", b"DJINNBK1", b"DJINNBR1"):
            self.refused(audit_file, self.put("copy.dat", magic + bytes(48)))
        self.refused(audit_file, self.put("records.djn", b""))

    def test_expected_source_examples_and_inputs_are_silent(self):
        self.put("CMakeLists.txt", b'set(DB_PASSWORD "$ENV{DB_PASSWORD}")\n')
        self.put("app.cpp", b'const char *password = getenv("PASS");\n')
        self.put("manual.md", b"ssh://git@example.invalid/source\n")
        self.put("name.png", b"ordinary text\n")
        self.put("api.txt", b"gh" + b"p_ placeholder\n")
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            audit_tree(self.root)
            audit_arguments(["--target", "demo", "-DCMAKE_BUILD_TYPE=Debug"])
        self.assertEqual(stdout.getvalue() + stderr.getvalue(), "")

    def test_doc_slugs_and_adjacent_provider_keys(self):
        slug = b"task-bound-native-document-open-and-save"
        link = b"[Decision](adr/0056-prove-" + slug + b".md)"
        self.put("docs/" + slug.decode() + ".md", link)
        audit_tree(self.root)
        token = b"sk" + b"-" + self.canary.encode()
        for prefix in (b"", b'"', b"=", b"/", b"_", b"-", b" "):
            self.refused(audit_file, self.put("guide.md", prefix + token))
        message = self.refused(audit_file, self.put("guide.md", link + b"\n" + token))
        self.assertIn("line 2", message)
        self.refused(audit_arguments, ["--example", token.decode()])

    def test_rust_redaction_marker_is_scoped_to_the_test_binding(self):
        header = b"#[test]\n    fn display_errors_redact_content() {\n        let "
        marker = b"private-display-value"
        binding = b'secret = "' + marker + b'";'
        sample = header + binding + b"\n    }\n"
        audit_file(self.put("main.rs", sample))
        for name, data in (("app.rs", binding), ("guide.md", sample),
                           ("test.rs", sample.replace(b"redact", b"load")),
                           ("main.rs", sample.replace(marker, self.canary.encode())),
                           ("main.rs", sample.replace(b"secret", b"token")),
                           ("main.rs", sample.replace(b"#[test]", b"")),
                           ("main.rs", sample.replace(binding, binding + b' let token = "' +
                                                      self.canary.encode() + b'";'))):
            self.refused(audit_file, self.put(name, data))

    def test_context_at_block_and_overlap_boundaries(self):
        slug = b"task-bound-native-document-open-and-save"
        header = b"#[test]\nfn redact_text() {\n    let "
        sample = header + b'secret = "' + b'private-display-value";\n}\n'
        for end in (8192, 8192 + GATE["_BLOCK"]):
            for edge in (end, end - GATE["_OVERLAP"]):
                for prefix, value in ((2, slug), (len(header), sample)):
                    data = b" " * (edge - prefix) + value + b" " * GATE["_BLOCK"]
                    audit_file(self.put("example.rs", data))
            data = b" " * (end - 2) + b"sk" + b"-" + self.canary.encode()
            self.refused(audit_file, self.put("example.rs", data))

    def test_translation_labels_require_a_matching_user_label_and_known_caption(self):
        left = b"'account.username': 'Name',\n  'account." + b"password': '"
        for caption in ("Password", "Passwort", "Parolă", "Пароль", "Mot de passe", "Contraseña"):
            audit_file(self.put("locale.ts", left + caption.encode() + b"',"))
        for content in (left + self.canary.encode() + b"',",
                        b"'account.%s': 'Password'," % b"password",
                        left.replace(b"account.username", b"service.username") + b"Password',",
                        left + b"Password', %s: '%s'" % (b"password", self.canary.encode())):
            self.refused(audit_file, self.put("locale.ts", content))

    def test_input_variant_and_ui_ternaries_still_scan_their_neighbors(self):
        for source in (b"type=variant === 'password' ? '%s' : 'text'",
                       b"<label>{provider ? 'App %s' : 'Bot token'}</label>",
                       b"<summary>{p ? 'Use an app %s' : 'Use an existing bot token'}</summary>"):
            source = source % b"password"
            audit_file(self.put("input.tsx", source))
            real = b"const settings = { %s: '%s' };" % (b"password", self.canary.encode())
            self.refused(audit_file, self.put("input.tsx", source + b"; " + real))
        self.refused(audit_file, self.put("config.ts", b"flag ? { '%s': 'text' } : {}" % b"password"))

    def test_typescript_member_references_are_distinct_from_literals(self):
        source = (b"interface Auth { %s: string; %s: Auth.Key; }\n"
                  b"const %s = registration.secret;\n"
                  b"const obj = { %s: process.env[name], %s: secret.accessToken };\n"
                  % (b"password", b"apiKey", b"clientSecret", b"apiKey", b"accessToken"))
        for name in ("app.ts", "app.tsx", "app.mjs"):
            audit_file(self.put(name, source))
        for name, text in ((".env", b"%s=config.value" % b"API_KEY"),
                           ("app.ts", b"const url = '?%s=config.value';" % b"api_key"),
                           ("app.ts", b"const data = { %s: 'config.value' };" % b"apiKey"),
                           ("app.ts", b"const data = { %s: %s };" % (b"apiKey", self.marker))):
            self.refused(audit_file, self.put(name, text))
        self.refused(audit_arguments, ["--api-key", "config.value"])

    def test_matrix_encoded_form_sentinel_stays_in_parser_example(self):
        field = b"pass" + b"word=a%26b"
        form = b'"name=ada+lovelace&' + field + b'"'
        example = b"plus " + form + b")\nexpected being " + form
        audit_file(self.put("parser.matrix", example))
        for content in (form, field, example.replace(b"a%26b", b"x%26y"),
                        example + b"\nexpected being " + form.replace(b"a%26b", self.canary.encode())):
            self.refused(audit_file, self.put("parser.matrix", content))
        self.refused(audit_file, self.put("config.ini", example))
        self.refused(audit_arguments, [field.decode()])

    def test_split_form_and_member_are_checked_with_their_delimiters(self):
        form = b'plus "name=ada+lovelace&%s=a%%26b"' % b"password"
        member = b"const obj = { %s: settings.value };" % b"apiKey"
        for name, text in (("test.matrix", form), ("app.ts", member)):
            for cut in range(1, 8):
                audit_file(self.put(name, text.rjust(8192 + cut)))
        for suffix in (b"", b"\x00", b"\n"):
            value = (b"%s=" % b"PASSWORD" + self.canary.encode()).rjust(8192)
            self.refused(audit_file, self.put(".env", value + suffix))

    def test_markers_across_read_boundaries_and_nul_bytes(self):
        for boundary in (8192, 8192 + 128 * 1024):
            with self.subTest(boundary=boundary):
                data = b"\0" + b"x" * (boundary - 6) + b"\n" + self.marker
                self.assertIn("line 2", self.refused(audit_file, self.put("asset.bin", data)))

    def test_large_binary_reads_only_a_header_and_text_suffixes_do_not_exempt_data(self):
        path = self.put("image.png", b"\x89PNG\r\n\x1a\n")
        with path.open("ab") as handle:
            handle.truncate(128 * 1024 * 1024)
        with patch.object(os, "read", wraps=os.read) as reads:
            audit_file(path)
        self.assertEqual(reads.call_count, 1)
        self.assertLessEqual(reads.call_args.args[1], 8192)
        self.refused(audit_file, self.put("image.png"))
        with path.open("ab") as handle:
            handle.truncate(128 * 1024 * 1024)
        self.refused(audit_file, path)

    def test_internal_file_link_is_checked_and_unsafe_links_are_refused(self):
        target = self.put(".execute/djinn-void/header.h", b"safe")
        link = self.root / "src/header.h"
        link.parent.mkdir()
        link.symlink_to("../.execute/djinn-void/header.h")
        audit_tree(self.root)
        target.write_bytes(self.marker)
        self.refused(audit_tree, self.root)
        link.unlink()
        external = self.folder / "external.h"
        external.write_bytes(b"safe")
        for name in (external, "../../external.h", "missing.h", "header.h", "../.execute"):
            with self.subTest(name=name):
                link.symlink_to(name)
                self.refused(audit_tree, self.root)
                link.unlink()
        outside = self.root / "outside"
        outside.symlink_to(self.folder, target_is_directory=True)
        self.refused(audit_file, outside / "external.h")
        self.refused(audit_tree, self.root)

    def test_unreadable_and_nonregular_inputs_are_errors(self):
        self.refused(audit_tree, self.root / "missing")
        self.refused(audit_file, self.root / "missing")
        self.refused(audit_file, self.root)
        self.put("regular.cpp", b"safe")
        with patch.object(os, "read", side_effect=OSError(self.canary)):
            self.refused(audit_tree, self.root)
        os.mkfifo(self.root / "pipe")
        self.refused(audit_tree, self.root)

    def test_a_sensitive_file_name_is_never_displayed(self):
        path = self.put(self.marker.decode() + ".cpp")
        self.refused(audit_file, path)
        self.refused(audit_tree, self.root)


if __name__ == "__main__":
    unittest.main()
