# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Exercise the installed Djinn's detectors with synthetic, temporary input only."""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

DJINN = Path(__file__).resolve().parents[3] / "djinn.an"


def audit(tool, root, expected, canary):
    result = subprocess.run(
        [tool, "audit", "--detectors", "secrets"],
        cwd=root,
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    if canary in result.stdout + result.stderr:
        raise AssertionError("A secret value appeared in the CLI output")
    if result.returncode != expected:
        raise AssertionError(f"Expected exit {expected}, got {result.returncode}: {result.stdout}")
    return result.stdout


def check_encodings(tool, root, path, canary):
    # The note provider prepends a UTF-8 title to a potentially binary body.
    literal = '{"api_key": \r\n  "' + canary * 2 + '"}'
    token_line = "gh" + "p_" + canary * 3
    harmless = '{"api_key":\n  "' + "${MODEL_KEY}" + '"}'
    cases = [
        (literal.encode(), 1),
        (("password =\n  '" + canary + "'").encode(), 1),
        (harmless.encode(), 0),
        (b"binary\0\xff\xfe\0\x80\n" + bytes(range(256)), 0),
    ]
    for encoding, mark in (("utf-16-le", b"\xff\xfe"), ("utf-16-be", b"\xfe\xff")):
        cases.extend([
            (literal.encode(encoding), 1),
            (mark + ("notes λ\r\n" + token_line).encode(encoding), 1),
            (token_line.encode(encoding), 1),
            (mark + harmless.encode(encoding), 0),
        ])
    for data, expected in cases:
        path.write_bytes(data)
        audit(tool, root, expected, canary)
        for prefix in (b"", b"draft.md\n"):
            result = subprocess.run(
                [tool, "audit", "--stdin"],
                cwd=root,
                input=prefix + data,
                capture_output=True,
                timeout=30,
                check=False,
            )
            if result.returncode != expected:
                raise AssertionError(f"stdin expected exit {expected}, got {result.returncode}")
            if canary.encode() in result.stdout + result.stderr:
                raise AssertionError("A secret value appeared in the stdin audit output")
    return len(cases)


def main(tool):
    # Never put a working credential or even a complete provider-shaped value in source.
    canary = "Djinn" + "Fixture09"
    body = (canary * 3)[:36]
    aws_body = (canary.upper() * 2)[:16]
    hex_body = (canary.encode().hex() * 3)[:64]
    password_open = "<password>"
    password_close = "</password>"
    samples = [
        ("github-token", "gh" + subtype + "_" + body) for subtype in "pousr"
    ] + [
        ("github-token", "github_" + "pat_" + body + "_" + body),
        ("aws-access-key", "AK" + "IA" + aws_body),
        ("aws-access-key", "AS" + "IA" + aws_body),
        ("google-api-key", "AI" + "za" + body[:35]),
        ("google-api-key", "ya" + "29." + body),
        ("google-oauth-secret", "GOC" + "SPX-" + body),
        ("digitalocean-token", "do" + "p_v1_" + hex_body),
        ("docker-token", "dckr_" + "pat_" + body),
        ("vault-token", "hv" + "s." + body),
        ("shopify-secret", "shp" + "at_" + hex_body[:32]),
        ("discord-webhook", "https://discord.com/api/webhooks/" + "7" * 18 + "/" + body * 2),
        ("stripe-key", "wh" + "sec_" + body),
        ("sendgrid-key", "S" + "G." + body[:22] + "." + (body * 2)[:43]),
        ("slack-token", "xox" + "b-" + body),
        ("slack-token", "https://hooks.slack.com/" + "services/A/B/" + body),
        ("stripe-key", "rk_" + "test_" + body),
        ("gitlab-token", "gl" + "pat-" + body),
        ("npm-token", "np" + "m_" + body),
        ("pypi-token", "pyp" + "i-" + body),
        ("huggingface-token", "h" + "f_" + body),
        ("api-key", "sk-" + "proj-" + body),
        ("signed-token", "ey" + "J" + body + "." + body + "." + body),
        ("private-key", "-----BEGIN " + "ENCRYPTED PRIVATE KEY-----"),
        ("private-key", "-----BEGIN " + "OPENSSH PRIVATE KEY-----"),
        ("private-key", "-----BEGIN " + "PGP PRIVATE KEY BLOCK-----"),
        ("password-in-url", "https://host and postgres://user:" + body + "@db.invalid"),
        ("password-in-url", "https:" + "//user:password@host"),
        ("password-in-url", "scheme:" + "//user:password@host.example.org"),
        ("authorization-header", "Authorization: " + "Bearer " + body),
        ("authorization-header", "bearer " + body),
        ("authorization-header", "AUTHORIZATION: " + "Basic " + body),
        ("signed-url", "https://object.invalid/?X-Amz-" + "Signature=" + hex_body),
        ("signed-url", "https://object.invalid/file?X-Goog-" + "Signature=" + hex_body),
        ("signed-url", "https://blob.invalid/?sv=2024-01-01&sp=r&" + "sig=" + body),
        ("netrc-password", "machine example.invalid login demo password " + body),
        ("xml-credential", password_open + body + password_close),
        ("xml-credential", '<add key="ServiceAPIKey" value="' + body + '"/>'),
        ("registry-credential", '{"auth": "' + body + '=="}'),
        ("registry-credential", "//registry.invalid/:_auth=" + body + "=="),
        ("connection-password", "Server=demo;UID=demo;Pwd" + "={" + body + ";more text};"),
        ("literal-credential", "AccountName=demo;AccountKey" + "=" + body + "==;"),
        ("literal-credential", "Endpoint=sb://example.invalid;SharedAccessKey" + "=" + body + ";"),
        ("literal-credential", 'export %s="%s"' % ("SERVICE_API_KEY", body)),
        ("literal-credential", '{"%s": "%s"}' % ("clientSecret", body)),
        ("literal-credential", "access_token: " + body),
        ("literal-credential", 'passphrase is "' + body + " with spaces" + '"'),
        ("literal-credential", "AWS_SECRET_ACCESS_KEY=" + body),
        ("literal-credential", "password=" + body),
        ("literal-credential", "password=" + "p@$$!" + body),
        ("literal-credential", "token=example; token=" + body),
        ("literal-credential", "${API_KEY:-" + body + "}"),
        ("github-token", "ghp_ is a prefix, " + "ghu_" + body),
        ("aws-access-key", " " * 16380 + "AK" + "IA" + aws_body),
    ]
    negatives = [
        "The prefixes ghp_, github_pat_, AKIA, ASIA, AIza and xoxb- are examples.",
        "task-" + "a" * 24,
        "Provider prefixes GOCSPX-, dop_v1_, dckr_pat_, hvs., shpat_ and whsec_",
        "https://discord.com/api/webhooks/000000000000000000",
        "https://blob.invalid/?sv=2024-01-01&sp=r",
        "https://example.invalid/?sig=" + hex_body,
        "X-Request-Checksum=" + hex_body,
        "AccountName=demo;EndpointSuffix=example.invalid",
        "Endpoint=sb://example.invalid;SharedAccessKeyName=ForReading",
        "Server=example.invalid;Database=sample;Integrated Security=True",
        "machine example.invalid login demo password " + "$PASSWORD",
        password_open + "${service.password}" + password_close,
        password_open + "redacted" + password_close,
        '<add key="ApiKey" value="' + "${SERVICE_KEY}" + '"/>',
        '{"auth": "certificate", "enabled": true}',
        "//registry.invalid/:_auth=" + "${REGISTRY_AUTH}",
        "secret=",
        "BUILD_PROFILE=release",
        "URL grammar: scheme:" + "//user:password@host.",
        "https://user@host.invalid/api and https://host.invalid/org/@name",
        "https://host.invalid:9090/docs contact@example.invalid",
        "postgres://user:" + "${DB_PASSWORD}@db.invalid",
        "-----BEGIN " + "PUBLIC KEY-----",
        "token = os.getenv('TOKEN')",
        "password = process.env.PASSWORD",
        'API_KEY="' + "${API_KEY}" + '"',
        "ClientSecret: <redacted>",
        "export SERVICE_TOKEN=your_token_here",
        "${%s:-necromancer-local}" % "ANTHROPIC_AUTH_TOKEN",
        'apiKey: "REDACTED"',
        "authorization: Bearer " + "$ACCESS_TOKEN",
    ]
    with tempfile.TemporaryDirectory(prefix="djinn credential tests ") as directory:
        root = Path(directory)
        (root / ".execute").mkdir()
        path = root / "fixture.txt"
        path.write_text("\n".join(negatives), encoding="utf-8")
        audit(tool, root, 0, canary)

        # Leave the last line unterminated. Mix newline conventions and an embedded NUL.
        contents = "clean\r\nclean\rdata\x00" + "\n".join(line for _, line in samples)
        path.write_bytes(contents.encode())
        output = audit(tool, root, 1, canary)
        if aws_body in output or hex_body[:32] in output:
            raise AssertionError("A synthetic value appeared in the CLI output")
        actual = re.findall(r"secret: [^\n]*fixture\.txt:(\d+)\n\s+possible ([\w-]+)", output)
        expected = [(str(i), kind) for i, (kind, _) in enumerate(samples, start=4)]
        if actual != expected:
            raise AssertionError(f"Detector kinds or line numbers differ: {actual} != {expected}")
        encoded = check_encodings(tool, root, path, canary)
        for log in (root / ".execute").rglob("*"):
            if log.is_file() and canary.encode() in log.read_bytes():
                raise AssertionError("A secret value appeared in Djinn's runtime files")
    print(f"Passed {len(samples)} detections, {len(negatives)} clean cases, "
          f"{encoded} multiline/encoding cases for files and stdin, and redaction.")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DJINN)
