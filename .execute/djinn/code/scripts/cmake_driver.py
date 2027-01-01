# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
"""Dispatch CMake and standalone projects from a reviewed Linux kit. Python 3.9+."""

from dataclasses import dataclass
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

from cmake_audit import audit_arguments, audit_file, audit_tree


@dataclass(frozen=True)
class Project:
    root: Path
    name: str
    version: str
    build: dict
    identity: tuple

    @property
    def unit(self):
        return self.build["driver"] in ("cmake-unit", "project-unit")

    @property
    def standalone(self):
        return self.build["driver"] in ("project", "project-unit")

    @property
    def label(self):
        return f"{self.name}-{self.version}"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def run(args, root, *, capture=False):
    if os.name == "nt" and args[0] == "git":
        from vcs_git import Refused, windows_git
        try:
            args = [windows_git(), "--no-replace-objects", *args[1:]]
        except Refused as error:
            raise ValueError(str(error)) from None
    elif os.name == "nt" and args[0] in ("cmake", "ctest"):
        from windows import executable
        args = [executable(args[0], root), *args[1:]]
    result = subprocess.run(args, cwd=root, stdin=subprocess.DEVNULL, check=True,
                            stdout=subprocess.PIPE if capture else None)
    return result.stdout


def relative(text):
    require(isinstance(text, str) and text and not text.startswith(("/", "-")) and
            "\\" not in text and not any(ord(ch) < 32 for ch in text) and
            not any(part in ("", ".", "..", ".git", ".execute", ".exec")
                    for part in text.split("/")), "expected an in-project relative path")
    if os.name == "nt":
        from windows_files import component
        for part in text.split("/"):
            component(part)
            require(part.lower() not in (".git", ".execute", ".exec"), "reserved project path")
    return Path(text)


def local(root, path):
    result = root / path
    require(result.resolve(strict=True) == result, "project inputs cannot traverse symlinks")
    return result


def managed(root, *names):
    for name in (".execute", "djinn-void", *names):
        root /= name
        root.mkdir(mode=0o700, exist_ok=True)
        info = root.lstat()
        require(stat.S_ISDIR(info.st_mode) and not (getattr(info, "st_file_attributes", 0)
                                                   & stat.FILE_ATTRIBUTE_REPARSE_POINT),
                "unsafe managed output directory")
    return root


def canon(root):
    files = sorted(root.glob("djinn.*.nildata"))
    # Public setup keeps its original policy file beside the application.
    if len(files) > 1:
        files = [p for p in files if p.name != "djinn.execute.nildata"]
    require(len(files) == 1, "expected one named djinn.<name>.nildata application manifest")
    return files[0]


def one_file(root, *names):
    # Preserve the on-disk spelling even on a case-insensitive volume.
    entries = [entry for entry in root.iterdir() if entry.name in names]
    require(len(entries) == 1, "expected exactly one " + " or ".join(names))
    path = entries[0]
    require(stat.S_ISREG(path.lstat().st_mode), "expected a regular identity file")
    return path


VERSION = re.compile(
    r"v(?:[1-9][0-9]*(?:-rc\.[1-9][0-9]*)?|(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?)"
)


def project_identity(doc, version, build):
    """Generic projects retain their current layout, license and version spelling."""
    files = [doc]
    for key in ("licenseFile", "versionFile"):
        if key not in build:
            continue
        path = local(doc.parent, relative(build[key]))
        require(path.is_file() and path.stat().st_size > 0 and path not in files,
                f"expected a distinct nonempty regular {key}")
        audit_file(path)
        if key == "versionFile":
            require(path.stat().st_size <= 256, "invalid version file")
            declared = path.read_text(encoding="utf-8").removesuffix("\n")
            require(declared in (version, version[1:]), "project and file versions disagree")
        files.append(path)
    return tuple(files)


def validate_project(project):
    # CMake consumers of the original two-file adapter do not need these extras.
    for name in ("project_recipes.py", "project_python.py", "project_sources.py"):
        provider = Path(__file__).with_name(name)
        require(provider.is_file() and provider.resolve() == provider,
                "missing or unsafe provider in the external kit")
    from project_recipes import validate_recipes
    from project_python import validate_python

    build = project.build
    require(not project.unit or "units" not in build, "only a project root may list units")
    require("target" not in build and "testRegex" not in build,
            "target and testRegex are CMake options")
    validate_recipes(project)
    validate_python(project)


def read_project(bundle, root):
    doc = canon(root)
    audit_file(doc)
    data = json.loads(run([bundle, "__cmake-data", doc.name], root, capture=True))
    require(isinstance(data, dict) and data.get("schema") == "djinn.project.v1",
            "expected djinn.project.v1")
    name, version, build = (data.get(key) for key in ("name", "version", "build"))
    require(isinstance(name, str) and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name)
            and doc.name == f"djinn.{name}.nildata", "project name and filename must agree")
    require(isinstance(build, dict) and build.get("driver") in
            ("cmake", "cmake-unit", "project", "project-unit"),
            "set build.driver to cmake, cmake-unit, project or project-unit")
    require(isinstance(version, str) and VERSION.fullmatch(version), "invalid managed version")
    for field in ("units", "packageFiles"):
        paths = build.get(field, [])
        require(isinstance(paths, list), f"{field} must be an array")
        for path in paths:
            relative(path)
        require(len(set(paths)) == len(paths), f"duplicate {field} entry")
    if build["driver"] in ("project", "project-unit"):
        audit_arguments([name, version])
        project = Project(root, name, version, build, project_identity(doc, version, build))
        validate_project(project)
        return project
    number = one_file(root, "version", "VERSION")
    require(number.stat().st_size <= 256, "invalid version file")
    declared = number.read_text(encoding="utf-8").removesuffix("\n")
    if number.name == "VERSION" and re.match(r"\d+\.\d+\.\d+", declared):
        declared = "v" + declared
    require(declared == version, "project and file versions disagree")
    license_file = one_file(root, "license", "LICENSE")
    with license_file.open("rb") as stream:
        require(b"Execute Software" in stream.read(1048576), "license must name Execute Software")
    if build["driver"] == "cmake":
        require(local(root, "CMakeLists.txt").is_file(), "CMakeLists.txt is required")
    else:
        require("units" not in build, "a shared unit cannot declare its own units")
    if "target" in build:
        require(isinstance(build["target"], str) and
                re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.+-]*", build["target"]), "invalid CMake target")
    if "testRegex" in build:
        regex = build["testRegex"]
        require(isinstance(regex, str) and regex and len(regex) <= 512 and
                not regex.startswith("-") and not any(ord(c) < 32 for c in regex), "invalid testRegex")
    audit_arguments([name, version, build.get("target", ""), build.get("testRegex", "")])
    return Project(root, name, version, build, (doc, number, license_file))


def select(bundle, selector):
    if selector is not None:
        directory = Path(os.path.abspath(selector))
        require(selector and directory.resolve(strict=True) == directory and directory.is_dir(),
                "--project must select a project directory without symlinks")
        return read_project(bundle, directory)
    here = Path.cwd()
    for directory in (here, *here.parents):
        if any(directory.glob("djinn.*.nildata")):
            return read_project(bundle, directory)
    raise ValueError("no managed project found")


def owner(bundle, project):
    if not project.unit:
        return project
    for directory in project.root.parents:
        if any(directory.glob("djinn.*.nildata")):
            parent = read_project(bundle, directory)
            mount = project.root.relative_to(directory).as_posix()
            if not parent.unit and mount in parent.build.get("units", []):
                return parent
            break
    return None


def verify_gitlink(parent_root, child):
    if not (parent_root / ".git").exists():
        return
    mount = child.root.relative_to(parent_root).as_posix()
    row = run(["git", "--literal-pathspecs", "ls-files", "--stage", "-z", "--", mount],
              parent_root, capture=True)
    links = [line for line in row.split(b"\0") if line.startswith(b"160000 ")
             and line.partition(b"\t")[2] == os.fsencode(mount)]
    if not links:
        require(not (child.root / ".git").exists(), "nested Git unit has no parent gitlink")
        return
    require(len(links) == 1 and (child.root / ".git").exists(), "missing or conflicted submodule")
    _, pinned, stage = links[0].partition(b"\t")[0].split()
    head = run(["git", "rev-parse", "--verify", "HEAD"], child.root, capture=True).strip()
    require(stage == b"0" and pinned == head, f"submodule revision differs from the index for {child.name}")


def inspect_tree(bundle, parent, action):
    names = {parent.name}
    for mount in parent.build.get("units", []):
        child = read_project(bundle, local(parent.root, relative(mount)))
        if parent.standalone:
            require(child.build["driver"] == "project-unit", "expected a project-unit at each mount")
            if action == "check":
                check_selection(child)
        else:
            require(not child.standalone, "expected a CMake project at each mount")
        require(child.name not in names, "duplicate project name")
        names.add(child.name)
        if action in ("ci", "package") or (parent.standalone and action == "check"):
            verify_gitlink(parent.root, child)
        print(f"djinn: {mount} = {child.name} {child.version}", flush=True)
    if not parent.standalone and ((parent.root / ".execute/djinn-hoard").exists()
                                  or (parent.root / ".execute/djinn.an").exists()):
        run([bundle, "__cmake-layout"], parent.root)


def cmake(parent, project, action):
    root = parent.root
    folder = managed(root, "cmake")
    run(["cmake", "-S", root, "-B", folder, "-DCMAKE_BUILD_TYPE=Release",
         "-DCMAKE_INSTALL_BINDIR=.", "-DBUILD_TESTING=ON"], root)
    if action == "check":
        return
    args = ["cmake", "--build", folder, "--config", "Release"]
    # CTest may need executables beyond an individual unit's primary target.
    if action == "build" and project.build.get("target"):
        args += ["--target", project.build["target"]]
    run(args, root)
    if action in ("ci", "test"):
        tests = ["ctest", "--test-dir", folder, "-C", "Release",
                 "--output-on-failure", "--no-tests=error"]
        if project.build.get("testRegex"):
            tests += ["-R", project.build["testRegex"]]
        run(tests, root)
    if action == "package":
        package(project, folder)


def source_inputs(project):
    if project.standalone:
        from project_sources import source_inputs as tracked_inputs
        yield from tracked_inputs(project)
        return
    paths = project.build.get("packageFiles")
    require(paths, "source packages require build.packageFiles")
    tracked = None
    if (project.root / ".git").exists():
        raw = run(["git", "ls-files", "--cached", "-z"], project.root, capture=True)
        tracked = {os.fsdecode(name) for name in raw.split(b"\0") if name}
    selected = set(project.identity)
    for entry in paths:
        item = local(project.root, relative(entry))
        is_directory = item.is_dir()
        found = False
        for path in item.rglob("*") if is_directory else (item,):
            name = path.relative_to(project.root)
            require(not path.is_symlink(), "source packages cannot contain links")
            if path.is_dir():
                continue
            if tracked is not None and name.as_posix() not in tracked:
                require(is_directory, "an explicit source package input is untracked")
                continue
            require(not any(p.startswith(".") or p in ("build", "node_modules", "__pycache__")
                            for p in name.parts)
                    and path.suffix.lower() not in (".key", ".pem", ".p12", ".pfx", ".nycrash", ".pyc")
                    and path.name.lower() not in ("credentials.json", "secrets.nildata", "id_rsa", "id_ed25519"),
                    "private or generated source package member")
            require(path.is_file(), "source packages require regular files")
            selected.add(path)
            found = True
        require(found, "empty or untracked source directory")
    for path in sorted(selected):
        name = path.relative_to(project.root)
        require(tracked is None or name.as_posix() in tracked, "untracked package identity file")
        audit_file(path)
        yield path, name, 0o755 if path.stat().st_mode & 0o111 else 0o644, None


def archive_sources(project, stage, archive):
    with archive.open("xb") as raw, gzip.GzipFile(
        filename="", fileobj=raw, mode="wb", mtime=0
    ) as stream, tarfile.open(mode="w|", fileobj=stream) as tar:
        for path, name, mode, oid in source_inputs(project):
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            if oid is not None:
                from project_sources import verify_blob
                verify_blob(target, oid)
                audit_file(target)
            target.chmod(mode)
            info = tarfile.TarInfo(f"{project.label}/{name.as_posix()}")
            info.mode, info.size = mode, target.stat().st_size
            with target.open("rb") as source:
                tar.addfile(info, source)


def package(project, folder=None):
    base = managed(project.root, "packages")
    with tempfile.TemporaryDirectory(prefix=".stage-", dir=base) as tmp:
        stage = Path(tmp) / project.label
        stage.mkdir()
        outputs = [stage]
        if project.unit or project.standalone:
            archive = Path(tmp) / (project.label + ".tar.gz")
            archive_sources(project, stage, archive)
            outputs.append(archive)
        else:
            run(["cmake", "--install", folder, "--config", "Release", "--prefix", stage], project.root)
            require(any(p.is_file() for p in stage.rglob("*")), "no files installed by CMake")
        audit_tree(stage)
        # A failed install or scan leaves the previous stage intact.
        for output in outputs:
            dest = base / output.name
            require(not dest.is_symlink() and (not dest.exists() or
                    (dest.is_dir() == output.is_dir())), "unsafe package output")
        for output in outputs:
            destination = base / output.name
            if destination.is_dir():
                destination.rename(Path(tmp) / ".previous")
            output.replace(destination)
            print(f"djinn package: {destination}", flush=True)


def check_selection(project):
    """Check paths before a migration is staged. Packaging also verifies Git blobs."""
    from project_sources import source_name
    for path in project.identity:
        source_name(path.relative_to(project.root).as_posix())
    for text in project.build.get("packageFiles", []):
        path = local(project.root, relative(source_name(text)))
        require(path.is_file() or path.is_dir(), "expected a regular source file or directory")


def standalone(bundle, project, action):
    require(action != "ci", "use check, build and test explicitly for standalone projects")
    audit_tree(project.root)
    if project.unit and action in ("check", "package") and (project.root / ".git").exists():
        # A detached unit can live below an unrelated checkout.
        parent = run(["git", "rev-parse", "--show-superproject-working-tree"],
                     project.root, capture=True).removesuffix(b"\n")
        if parent:
            verify_gitlink(Path(os.fsdecode(parent)), project)
    if not project.unit:
        inspect_tree(bundle, project, action)
    if action == "check":
        check_selection(project)
    elif action == "package":
        require(project.build.get("packageFiles"), "source packages require build.packageFiles")
        package(project)
    elif action in ("build", "test"):
        from project_recipes import run_recipe
        run_recipe(project, action)
    elif action == "prepare":
        from project_python import prepare_python
        require(project.build.get("pythonRequirements"), "prepare requires build.pythonRequirements")
        destination = managed(project.root, "python") / project.label
        prepare_python(project, destination)
        print(f"djinn prepare: {destination}", flush=True)


def execute(bundle, argv):
    action, *args = argv
    if action == "build" and args and args[0] in ("check", "build", "test"):
        action = args.pop(0)
    require(action in ("inspect", "check", "build", "test", "ci", "package", "prepare") and
            (not args or len(args) == 2 and args[0] == "--project"),
            "usage: djinn inspect|check|build|test|ci|package|prepare [--project DIR]")
    audit_arguments(args)
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX"):
        os.environ.pop(key, None)
    project = select(bundle, args[1] if args else None)
    print(f"djinn {action}: {project.name} {project.version}", flush=True)
    if project.standalone:
        return standalone(bundle, project, action)
    require(action != "prepare", "prepare requires a project or project-unit driver")
    if project.unit and action in ("inspect", "package"):
        audit_tree(project.root)
        if action == "package":
            parent = owner(bundle, project)
            if parent:
                verify_gitlink(parent.root, project)
            package(project)
        return
    parent = owner(bundle, project)
    require(parent and not parent.standalone,
            "cmake-unit needs an enclosing cmake project listing its path in build.units")
    audit_tree(parent.root)
    inspect_tree(bundle, parent, action)
    if action != "inspect":
        cmake(parent, project, action)


def main(bundle, argv):
    try:
        execute(bundle, argv)
    except subprocess.CalledProcessError as exc:
        if "__cmake-data" in exc.cmd:
            print("djinn: invalid project NILData", file=sys.stderr)
        else:
            print(f"djinn: {Path(exc.cmd[0]).name} exited {exc.returncode}", file=sys.stderr)
        return exc.returncode if exc.returncode > 0 else 128 - exc.returncode
    except (OSError, RuntimeError) as exc:
        print(f"djinn: cannot access project files or build tools ({type(exc).__name__})", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"djinn: {exc}", file=sys.stderr)
        return 1
    return 0
