# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Run the installed Djinn against an isolated project with binary Hivemind source."""

import hashlib
import subprocess
import tempfile
from pathlib import Path

DJINN = Path(__file__).resolve().parents[3] / "djinn.an"


def audit(root, expected):
    result = subprocess.run(
        [DJINN, "audit", "--config", str(root / "djinn.fixture.nildata")],
        cwd=root,
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    if result.returncode != expected:
        raise AssertionError(result)
    return result.stdout


def main():
    with tempfile.TemporaryDirectory(prefix="hivemind audit ") as tmp:
        root = Path(tmp)
        audits = root / ".execute" / "djinn-runtime" / "audits"
        audits.mkdir(parents=True)
        (root / "djinn.fixture.nildata").write_text(
            """nildata 1
object
  schema is "djinn.project.v1"
  name is "fixture"
  audit is an object
    enabled is true
    detectors is an array
      item is "secrets"
      item is "integrity"
    end array
    gateBuild is true
  end object
end object
""",
            encoding="utf-8",
        )

        # A bare prefix is harmless. Only the text fixture below completes the shape.
        marker = b"AK" + b"IA"
        source = root / "main.hvb"
        source.write_bytes(
            bytes.fromhex("11 01 04 64 65 6d 6f 00 12 01 04 6d 61 69 6e 01 03 69 33 32 1a")
            + bytes.fromhex("1e 14 01 01 78 01 03 69 33 32 f0 2e 02 01 37 00 00")
            + bytes.fromhex("1c 2d 01 04")
            + marker
            + bytes.fromhex("00 1b 2e 02 01 30 00 00 00")
        )
        mixed = root / "module.HvB"
        mixed.write_bytes(bytes.fromhex("11 01 04") + marker + b"\0")
        nested = root / "assets.hvb"
        nested.mkdir()
        text_path = nested / "ordinary.txt"
        text_path.write_text("ordinary text", encoding="utf-8")

        audit(root, 0)
        entries = (audits / "integrity-manifest.nildata").read_text().splitlines()
        for path in (source, mixed, text_path):
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if f"{path}={digest}" not in entries:
                raise AssertionError(f"Missing or incorrect byte digest for {path}")
        audit(root, 0)

        # Change a single numeric digit after both an embedded NUL and the mut flag.
        source.write_bytes(source.read_bytes().replace(b"\x01" + b"7", b"\x01" + b"8"))
        if f"integrity: {source}" not in audit(root, 1):
            raise AssertionError("Changed binary source did not stop the audit")
        text_path.write_bytes(marker + b"Z" * 16)
        if f"secret: {text_path}" not in audit(root, 1):
            raise AssertionError("The text detector was not applied to the nested text file")
    print("Hivemind binary integrity and text audit checks passed.")


if __name__ == "__main__":
    main()
