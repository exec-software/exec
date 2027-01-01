# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
"""Build an isolated x64 VM bundle and dispatch Windows project commands."""

import argparse
import json
import os
from pathlib import Path
import runpy
import shutil
import stat
import struct
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
KIT = HERE.parents[3]
OUTPUT = KIT / ".execute/djinn-void/windows/djinn.exe"
NATIVE = os.name == "nt"


def regular(path):
    return path.is_file() and path.resolve(strict=True) == path


def check_pe(path):
    """Check the output type before touching any previously working installation."""
    if regular(path):
        with path.open("rb") as stream:
            header = stream.read(64)
            if len(header) == 64 and header[:2] == b"MZ":
                stream.seek(struct.unpack_from("<I", header, 60)[0])
                pe = stream.read(26)
                if (len(pe) == 26 and pe[:6] == b"PE\0\0\x64\x86"
                        and pe[24:] == b"\x0b\x02" and not pe[23] & 0x20):
                    return
    raise ValueError("expected an x64 Windows PE executable")


def sdk_path():
    setting = os.environ.get("NIL_SDK")
    installed = KIT / ".execute/djinn-runtime/nil-sdk"
    candidates = [Path(setting)] if setting else [installed / "bin", installed]
    suffix = ".exe" if NATIVE else ""
    for root in candidates:
        if all((root / (name + suffix)).is_file() for name in ("nilbuild", "nilcompiler")) and (
                root / "nilstd/prelude.ny").is_file():
            return root.resolve(strict=True)
    raise ValueError("set NIL_SDK to the flat host SDK with nilbuild, nilcompiler and nilstd")


def build(argv):
    parser = argparse.ArgumentParser(prog="djinn build --windows", allow_abbrev=False)
    parser.add_argument("--interpreter", type=Path, required=not NATIVE,
                        help="matching x64 Windows nilinterpreter.exe")
    args = parser.parse_args(argv)
    sdk = sdk_path()
    driver = sdk / ("nilbuild.exe" if NATIVE else "nilbuild")
    vm = (args.interpreter or sdk / "nilinterpreter.exe").absolute()
    check_pe(vm)
    if not NATIVE:
        # Use the ordinary Linux gate before sending source to the cross-build.
        subprocess.run([KIT / ".execute/djinn.an", "audit"], cwd=KIT, check=True)
    for folder in (OUTPUT.parent.parent, OUTPUT.parent):
        folder.mkdir(mode=0o700, exist_ok=True)
        if folder.resolve(strict=True) != folder or not stat.S_ISDIR(folder.lstat().st_mode):
            raise ValueError("expected ordinary managed output directories")
    # nilbuild names VM bundles for its host. Never let a cross-build take the
    # host bundle's path, stamp or lock file, even if compilation fails.
    with tempfile.TemporaryDirectory(prefix=".build-", dir=OUTPUT.parent) as temp:
        stage = Path(temp)
        for name in ("nil.project.nildata", "nil.lock.nildata"):
            source = HERE.parent / name
            if name == "nil.lock.nildata" and not source.exists():
                continue
            if not regular(source):
                raise ValueError("expected a regular project input")
            shutil.copyfile(source, stage / name)
        src = HERE.parent / "src"
        for file in (src, *src.rglob("*")):
            if file.resolve(strict=True) != file or not (file.is_file() or file.is_dir()):
                raise ValueError("expected ordinary Djinn sources")
        shutil.copytree(src, stage / "src")
        subprocess.run([driver, "build", "--project", stage / "nil.project.nildata",
                        "--sdk", sdk, "--target", "vm", "--locked", "--interpreter", vm],
                       cwd=stage, check=True)
        built = stage / "build" / ("djinn.exe" if NATIVE else "djinn")
        check_pe(built)
        if NATIVE:
            subprocess.run([built, "version"], cwd=stage, check=True)
        if os.path.lexists(OUTPUT) and not regular(OUTPUT):
            raise ValueError("refusing to replace an unexpected Windows output")
        os.replace(built, OUTPUT)
    print(f"djinn build: {OUTPUT}", flush=True)
    return 0


def executable(program, root):
    """Resolve explicit native tools without cmd.exe or an implicit cwd search."""
    if program in ("python", "python3", "python.exe", "python3.exe"):
        return sys.executable
    file = Path(program)
    if not file.suffix:
        file = file.with_suffix(".exe")
    if file.suffix.lower() != ".exe":
        raise ValueError("expected a direct Windows executable")
    if "/" in program or chr(92) in program:
        choices = [root / file]
    else:
        choices = [Path(p) / file for p in os.get_exec_path() if Path(p).is_absolute()]
    for candidate in choices:
        if regular(candidate):
            return candidate
    raise ValueError("Windows tool is missing from the trusted application path")


def external(tool, argv):
    """Ask the bundled NILData reader which driver owns the selected project."""
    if argv[0] == "package":
        return True
    if argv[0] not in ("inspect", "check", "build", "test", "ci"):
        return False
    start = 2 if argv[:2] in (["build", "check"], ["build", "test"], ["build", "build"]) else 1
    selected = argv[start:start + 1] == ["--project"]
    if selected and len(argv) <= start + 1:
        raise ValueError("expected a project directory")
    here = Path(os.path.abspath(argv[start + 1])) if selected else Path.cwd()
    for root in (here,) if selected else (here, *here.parents):
        if any(root.glob("djinn.*.nildata")):
            from cmake_driver import canon
            from cmake_audit import audit_file
            doc = canon(root)
            audit_file(doc)
            data = json.loads(subprocess.check_output([tool, "__cmake-data", doc.name], cwd=root))
            if not isinstance(data, dict) or not isinstance(data.get("build", {}), dict):
                raise ValueError("invalid project declaration")
            return "driver" in data.get("build", {}) or (root / "CMakeLists.txt").is_file()
        if (root / ".execute").is_dir():
            return (root / "CMakeLists.txt").is_file()
    return False


def main(argv):
    if argv[:2] == ["build", "--windows"]:
        return build(argv[2:])
    if not NATIVE:
        raise ValueError("use ./djinn on Linux")
    if sys.version_info < (3, 10) or sys.maxsize <= 2**32:
        raise ValueError("use 64-bit Python 3.10 or newer")
    if not OUTPUT.exists():
        build([])
    check_pe(OUTPUT)
    if not argv:
        argv = ["help"]
    verb = argv[0]
    if verb == "ci" or (verb == "audit" and "--staged" in argv):
        from vcs_git import Refused, windows_git
        try:
            os.environ["DJINN_WINDOWS_GIT"] = str(windows_git())
        except Refused as error:
            raise ValueError(str(error)) from None
    if verb == "vm" and argv[1:2] not in (["list"], ["-h"], ["--help"]):
        raise ValueError("Fission needs a Linux x86-64 host. Use --wsl with Linux paths.")
    if verb in ("home", "vcs", "vm"):
        # Resolve scripts beside this launcher even under --project DIR.
        provider = HERE / (verb + ".py")
        if not regular(provider):
            raise ValueError("missing or unsafe provider")
        sys.argv = [str(provider), *argv[1:]]
        runpy.run_path(str(provider), run_name="__main__", init_globals={"DJINN": OUTPUT})
        return 0
    if verb in ("notes", "vault", "seal", "warehouse", "prepare", "live", "setup") or (
            verb == "build" and argv[1:2] in (["--home"], ["--dashboard"])):
        raise ValueError("this operation needs a Linux checkout and ./djinn or the explicit --wsl route")
    if external(OUTPUT, argv):
        from cmake_driver import main as project
        return project(OUTPUT, argv)
    return subprocess.run([OUTPUT, *argv]).returncode


if __name__ == "__main__":
    sys.path.append(str(HERE))
    try:
        raise SystemExit(main(sys.argv[1:]))
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode or 1)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"djinn: {error}", file=sys.stderr)
        raise SystemExit(1)
