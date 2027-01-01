# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Read the local release identity without running recipes, fetching refs or building."""

from functools import lru_cache
import json
import os
from pathlib import Path
import re
import stat
import subprocess

from cmake_audit import audit_arguments
from cmake_driver import VERSION, canon, local, one_file, relative, require
from project_sources import source_name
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
    return _validate(doc, parsed.stdout)


def _validate(doc, raw):
    data = json.loads(raw)
    require(isinstance(data, dict) and data.get("schema") == "djinn.project.v1", "invalid canon")
    name, version, build = data.get("name"), data.get("version"), data.get("build", {})
    require(isinstance(name, str) and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name)
            and doc.name == f"djinn.{name}.nildata", "invalid project identity")
    require(isinstance(build, dict) and isinstance(version, str) and len(version) <= 256
            and VERSION.fullmatch(version), "invalid release")
    audit_arguments([name, version])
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
    # Retain a count for Home, never the package paths or recipe arguments.
    inputs = build.get("packageFiles", [])
    try:
        require(isinstance(inputs, list), "expected a package input list")
        for entry in inputs:
            relative(entry)
            if driver in ("project", "project-unit"):
                source_name(entry)
        require(len(set(inputs)) == len(inputs), "duplicate package input")
        count = len(inputs)
    except ValueError:
        count = None
    # Home reports declarations only. Discard provider settings and tool arguments.
    vm = data.get("vm")
    profiles = ()
    if isinstance(vm, dict):
        names = sorted(key for key, profile in vm.items() if isinstance(profile, dict)
                       and re.fullmatch(r"[a-z][a-z0-9-]{0,47}", key))
        try:
            audit_arguments(names)
            profiles = tuple(names)
        except ValueError:
            pass  # A withheld profile must not change the project's release status.
    return driver, version, path, buildable, name, count, profiles


@lru_cache(maxsize=32)
def _batch(tool, tool_stamp, documents):
    # Cache only the validated identity fields, never manifest bodies or recipes.
    # Both the parser stamp and every (path, stamp) pair are part of the key.
    request = b"".join(bytes(doc) + b"\n" for doc, _ in documents)
    cwd = tool.parent if os.name == "nt" else "/"
    parsed = subprocess.run([tool, "__home-data"], cwd=cwd, timeout=10, input=request,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    lines = parsed.stdout.replace(b"\r\n", b"\n").split(b"\n")
    require(parsed.returncode == 0 and len(lines) == len(documents) + 1 and not lines[-1],
            "incomplete manifest batch")
    fields = []
    for (doc, _), raw in zip(documents, lines):
        try:
            fields.append(_validate(doc, raw))
        except (ValueError, RecursionError):
            fields.append(None)
    return tuple(fields)


def prefetch(tool, rows):
    """Amortize the NILData parser startup across trusted, audited project roots."""
    ready = {}
    try:
        tool_stamp = _stamp(tool)
    except (OSError, ValueError):
        return ready

    def collect(batch):
        try:
            parsed = _batch(tool, tool_stamp, tuple(batch))
        except (OSError, ValueError, subprocess.SubprocessError):
            return  # Individual reads handle incomplete batches and older kits.
        for (doc, stamp), fields in zip(batch, parsed):
            ready[tool_stamp, doc, stamp] = fields

    batch = []
    size = 0
    for row in rows:
        if row["state"] == "unavailable":
            continue
        try:
            root = Path(row["root"])
            if root.resolve(strict=True) != root:
                continue
            doc = canon(root)
            stamp = _stamp(doc)
            # The single-document path also handles non-UTF-8 and multiline roots.
            if not 0 < stamp[2] <= 1048576 or b"\n" in bytes(doc) or str(doc).encode() != bytes(doc):
                continue
        except (OSError, RuntimeError, ValueError):
            continue
        if len(batch) == 32 or size + stamp[2] > 1048576:
            collect(batch)
            batch, size = [], 0
        size += stamp[2]
        batch.append((doc, stamp))
    if batch:
        collect(batch)
    return ready


def declared_vms(tool, rows):
    """Use the same bounded parser batch as Checks and Packages, including single roots."""
    profiles = {}
    for (_, doc, stamp), fields in prefetch(tool, rows).items():
        if fields and fields[-1]:
            try:
                if _stamp(doc) == stamp:
                    profiles[str(doc.parent)] = list(fields[-1])
            except (OSError, ValueError):
                pass
    return profiles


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


def release(tool: Path, root: Path, revision: str, *, capabilities=False, package=False, prefetched=None):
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
        # Only use a batch slot if the parser and file still match the request.
        key = tool_stamp, doc, stamp
        if prefetched is not None and key in prefetched:
            fields = prefetched[key]
            require(fields is not None, "invalid manifest")
        else:
            fields = _identity(tool, tool_stamp, doc, stamp)
        driver, version, path, buildable, name, inputs, _ = fields
        if driver not in _EXTERNAL:
            require(len(manifests) == 1 and "CMakeLists.txt" not in names,
                    "ambiguous native project")
            require(driver == "rust" or not {"Cargo.toml", "Cargo.lock"} & names,
                    "missing rust tag")
        result.update(driver=driver, version=version)
        if package:
            result.update(_manifest=stamp, packageName=name, packageFiles=inputs)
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
