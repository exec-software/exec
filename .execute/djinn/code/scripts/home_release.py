# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Read the local release identity without running recipes, fetching refs or building."""

from functools import lru_cache
import json
from pathlib import Path
import re
import stat
import subprocess

from cmake_audit import audit_arguments
from cmake_driver import VERSION, canon, local, one_file, relative, require
from vcs_git import Git, Refused


_ROLLING = re.compile(r"v[1-9][0-9]*(?:-rc\.[1-9][0-9]*)?")
_EXTERNAL = ("project", "project-unit", "cmake", "cmake-unit")


def _stamp(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode), "expected a regular file")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@lru_cache(maxsize=512)
def _identity(tool, tool_stamp, doc, doc_stamp):
    # Reuse the shipped NILData parser. Cache only validated fields and invalidate
    # on changes to either the parser or the file, including same-size rewrites.
    require(0 < doc_stamp[2] <= 1048576, "invalid canon size")
    parsed = subprocess.run([tool, "__cmake-data", doc.name], cwd=doc.parent, timeout=10,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL)
    require(parsed.returncode == 0 and _stamp(doc) == doc_stamp, "cannot parse canon")
    data = json.loads(parsed.stdout)
    require(isinstance(data, dict) and data.get("schema") == "djinn.project.v1", "invalid canon")
    name, version, build = data.get("name"), data.get("version"), data.get("build", {})
    require(isinstance(name, str) and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name)
            and doc.name == f"djinn.{name}.nildata", "invalid project identity")
    require(isinstance(build, dict) and isinstance(version, str) and len(version) <= 256
            and VERSION.fullmatch(version), "invalid release")
    audit_arguments([version])
    if "driver" in build:
        driver = build["driver"]
        require(driver in _EXTERNAL, "unsupported driver")
    else:
        tags = data.get("tags", [])
        require(isinstance(tags, list) and all(isinstance(tag, str) for tag in tags),
                "invalid tags")
        driver = "rust" if "rust" in tags else "nil"
        # VERSION accepts exactly two families. NIL uses rolling versions, Rust SemVer.
        require(bool(_ROLLING.fullmatch(version)) == (driver == "nil"), "wrong version scheme")
    path = None
    if driver in ("project", "project-unit") and "versionFile" in build:
        path = relative(build["versionFile"])
    buildable = bool(build.get("command")) or build.get("cargoWorkspace") is True
    return driver, version, path, buildable


def _matches(root, driver, version, path):
    if driver in ("project", "project-unit"):
        if path is None:
            return True
        source = local(root, path)
    elif driver in ("cmake", "cmake-unit"):
        source = one_file(root, "version", "VERSION")
    else:
        # Managed CI reads only lowercase version and permits one final LF.
        source = one_file(root, "version")
    require(0 < _stamp(source)[2] <= 256, "invalid version file")
    if driver in ("nil", "rust"):
        return source.read_bytes() in (version.encode(), (version + "\n").encode())
    declared = source.read_text(encoding="utf-8").removesuffix("\n")
    if driver in ("project", "project-unit"):
        return declared in (version, version[1:])
    if source.name == "VERSION" and re.match(r"[0-9]+\.[0-9]+\.[0-9]+", declared):
        declared = "v" + declared
    return declared == version


def release(tool: Path, root: Path, revision: str, *, capabilities=False):
    """Compare declarations only. Cargo metadata and qualification remain CI checks."""
    result = dict(state="unavailable", driver="", version="", tagged=None)
    try:
        if root.resolve(strict=True) != root or not root.is_dir():
            return result
        names = {entry.name for entry in root.iterdir()}
        manifests = [n for n in names if n.startswith("djinn.") and n.endswith(".nildata")]
        if not manifests:
            return dict(result, state="unmanaged")
        tool_stamp = _stamp(tool)
    except (OSError, ValueError, RuntimeError):
        return result
    try:
        doc = canon(root)
        stamp = _stamp(doc)
        driver, version, path, buildable = _identity(tool, tool_stamp, doc, stamp)
        if driver not in _EXTERNAL:
            require(len(manifests) == 1 and "CMakeLists.txt" not in names,
                    "ambiguous native project")
            require(driver == "rust" or not {"Cargo.toml", "Cargo.lock"} & names,
                    "missing rust tag")
        result.update(driver=driver, version=version)
        if capabilities:
            result["_manifest"] = stamp
            result["buildable"] = driver != "cmake-unit" and (driver not in ("project", "project-unit") or buildable)
        result["state"] = "matched" if _matches(root, driver, version, path) else "mismatch"
    except (ValueError, FileNotFoundError, RecursionError):
        result["state"] = "invalid"
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return result
    if result["state"] == "matched" and revision and ".git" in names:
        try:
            git = Git(root, tool, discover=False)
            git.env.update(GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_OPTIONAL_LOCKS="0")
            result["tagged"] = git.release_tag(version, revision)
        except (OSError, Refused, subprocess.SubprocessError):
            pass  # A failed tag read is unknown, never evidence that a tag is missing.
    return result
