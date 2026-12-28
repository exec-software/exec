# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Locate a real SDK for the package and live integration suites."""

import os
from pathlib import Path
import re


def candidates(root, explicit):
    if explicit:
        yield root
    yield root / ".execute/djinn-void/sdk"
    version = root / "VERSION"
    if version.is_file() and not version.is_symlink():
        with version.open("rb") as stream:
            release = stream.read(257).strip()
        if len(release) < 256 and re.fullmatch(rb"[0-9]+[.][0-9]+[.][0-9]+", release):
            for name in ("nilf", "nil-framework"):
                yield root / ".execute/djinn-void/packages" / f"{name}-v{release.decode('ascii')}"
    if not explicit:
        yield root
    yield root / "sdk"


def fixture_sdk():
    workspace = Path(__file__).resolve().parents[5]
    selected = os.environ.get("NIL_SDK")
    roots = [Path(selected)] if selected else [workspace / "exec-nilf", workspace / "exec-nil-framework"]
    for root in roots:
        for sdk in candidates(root, bool(selected)):
            for tools, library in ((sdk, sdk / "nilstd"), (sdk / "build/bin", sdk / "nilstd/src")):
                if ((tools / "nilbuild").is_file() and (tools / "nilcompiler").is_file()
                        and (library / "prelude.ny").is_file()):
                    return sdk.resolve()
    return roots[0].resolve()
