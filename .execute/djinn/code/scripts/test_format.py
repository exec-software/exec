# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Exercise Matrix formatting through the installed Djinn in disposable projects."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


DJINN = Path(__file__).resolve().parents[3] / "djinn.an"
HEAD = "    variable result as thing is build thing with"
RECORD = (HEAD + ' name being "a, b plus c", ciphertext-path being '
          '(select with a being 1, b being [2, 3]), tags being ["x", "y, z"]\n')
WRAPPED = (HEAD + '\n'
           '        name            being "a, b plus c",\n'
           '        ciphertext-path being (select with a being 1, b being [2, 3]),\n'
           '        tags            being ["x", "y, z"]\n')
GIVE = '    give (x.name plus "|") plus (x.digest plus "|") plus x.end\n'
ALIGNED = ('    give (x.name plus "|")   plus\n'
           '         (x.digest plus "|") plus\n'
           '         x.end\n')


class FormatTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="djinn format ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.profile = self.root / ".execute/djinn-hoard/standards/profiles/matrix.nildata"
        self.profile.parent.mkdir(parents=True)
        self.source = self.root / "example file.matrix"

    def configure(self, *settings):
        fields = "".join(f"    {item}\n" for item in settings)
        self.profile.write_text(
            'nildata 1\nobject\n  schema is "djinn.profile.language.v1"\n'
            '  language is "matrix"\n  formatting is an object\n'
            + fields + '  end object\nend object\n'
        )

    def check(self, original, expected, *, invalid=False):
        self.source.write_bytes(original.encode())
        for _ in range(1 if invalid else 2):
            result = subprocess.run(
                [DJINN, "format", self.source.name], cwd=self.root,
                env={"HOME": str(self.root), "PATH": os.defpath},
                capture_output=True, text=True, timeout=30,
            )
            if invalid:
                self.assertGreater(result.returncode, 0, result.stdout + result.stderr)
            else:
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(self.source.read_bytes(), expected.encode())

    def test_absent_profile_wraps_record_and_preserves_nested_values(self):
        self.check(RECORD + GIVE, WRAPPED + GIVE)

    def test_default_width_wraps_only_past_column_100(self):
        self.configure()
        prefix = '    give x plus "'
        boundary = prefix + "a" * (99 - len(prefix)) + '"\n'
        longer = boundary[:-2] + 'a"\n'
        self.check(boundary + longer, boundary + longer.replace("x plus ", "x plus\n         "))

    def test_custom_width_indent_and_aligned_outer_plus(self):
        self.configure("wrapColumn is 60", "recordContinuationSpaces is 2")
        shorter = HEAD + " name being x, ciphertext-path being y\n"
        expected = HEAD + "\n      name            being x,\n      ciphertext-path being y\n"
        self.check(shorter + GIVE, expected + ALIGNED)

    def test_only_outer_operators_wrap(self):
        self.configure("wrapColumn is 60")
        nested = '(join with left being "a plus b", right being [x plus y, z])'
        self.check("    give " + nested + " plus x.tail\n",
                   "    give " + nested + " plus\n         x.tail\n")

    def test_large_literal_does_not_expand_other_lines(self):
        self.configure("wrapColumn is 45")
        literal = '"a build with x plus y, !!! ' + "z" * 50 + '"'
        self.check(f"    give {literal} plus a plus bbb plus tail\n",
                   f"    give {literal} plus\n         a   plus\n         bbb plus\n         tail\n")

    def test_shipped_profile_matches_the_vault_layout(self):
        self.profile.write_bytes((DJINN.parent / "djinn-hoard/standards/profiles/matrix.nildata").read_bytes())
        head = "    variable result as vault-entry-record is build vault-entry-record with"
        fields = ["name", "digest", "wrapped-key", "nonce", "ciphertext-path"]
        one_line = ", ".join(f"{name} being (parts at {i})" for i, name in enumerate(fields))
        rows = ",\n".join(f"        {name:<15} being (parts at {i})" for i, name in enumerate(fields))
        self.check(head + " " + one_line + "\n", head + "\n" + rows + "\n")

    def test_comments_and_ambiguous_nested_call_remain_on_one_line(self):
        self.configure("wrapColumn is 40")
        original = (GIVE.rstrip() + " !!! keep the original comment\n"
                    + HEAD + " name being select with x being a, b being c, tags being y\n")
        self.check(original, original)

    def test_rules_can_be_disabled_independently(self):
        self.configure("wrapColumn is 60", "wrapRecordInitializers is false")
        self.check(RECORD + GIVE, RECORD + ALIGNED)
        self.configure("wrapColumn is 60", "wrapGivePlus is false")
        self.check(RECORD + GIVE, WRAPPED + GIVE)

    def test_comments_unknown_statements_and_incomplete_syntax_are_preserved(self):
        self.configure("wrapColumn is 60")
        unchanged = (
            "    !!! " + RECORD + "# " + GIVE + GIVE.replace("give ", "say ")
            + RECORD.replace("tags being", "tags")
            + GIVE.replace("(x.digest", "((x.digest")
            + RECORD.replace("[2, 3]", "[2, 3")
            + GIVE.replace('x.end', '"unterminated plus string')
        )
        self.check(unchanged, unchanged)

    def test_invalid_settings_fail_without_rewriting_the_file(self):
        original = RECORD + GIVE
        for field in ('wrapColumn is "60"', "wrapColumn is 0",
                      'wrapGivePlus is "false"', "wrapRecordInitializers is 1",
                      "recordContinuationSpaces is -1", 'recordContinuationSpaces is "2"'):
            with self.subTest(setting=field):
                self.configure(field)
                self.check(original, original, invalid=True)


if __name__ == "__main__":
    unittest.main()
