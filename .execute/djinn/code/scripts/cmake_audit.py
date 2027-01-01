# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Read-only credential preflight for Djinn project and source package inputs."""

from contextlib import contextmanager
import os
from pathlib import Path
import re
import stat
from typing import Iterable


# Each rule has a bounded span. Re-check an overlap so an input block boundary
# cannot split a credential. Neither source lines nor command values are logged.
_BLOCK = 128 * 1024
_OVERLAP = 4096
_MAX_TEXT = 64 * 1024 * 1024
_MAX_DEPTH = 128
LOCAL_VAULT_HEADERS = (b"DJINNK01", b"DJINNBK1", b"DJINNBR1")
_BINARY = (
    b"\x7fELF", b"!<arch>\n", b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff",
    b"GIF87a", b"GIF89a", b"PK\x03\x04", b"\x1f\x8b\x08", b"\xfd7zXZ\0",
    b"\x28\xb5\x2f\xfd", b"OggS", b"fLaC", b"wOFF", b"wOF2",
    b"\0asm", b"glTF", b"\x00\x01\x00\x00", b"%PDF-", b"7z\xbc\xaf\x27\x1c",
)
_PROVIDER = re.compile(
    rb"gh[pousr]_[A-Za-z0-9]{20}|github_pat_[A-Za-z0-9_]{22}"
    rb"|(?:AKIA|ASIA)[A-Z0-9]{16}|AIza[A-Za-z0-9_-]{35}"
    rb"|xox[baprs]-[a-zA-Z0-9-]{12}|(?:sk|rk)_(?:live|test)_[a-zA-Z0-9]{16}"
    rb"|glpat-[A-Za-z0-9_-]{20}|npm_[A-Za-z0-9]{32}"
    rb"|(?<![a-zA-Z0-9])sk-[a-zA-Z0-9_-]{24}"
)
_BEARER = re.compile(rb"(?i)\bbearer[ \t]{1,16}[a-z0-9._~+/-]{16,1024}")
_TOKEN = re.compile(
    rb"""(?i)\b(?:token|secret)['"]?\s{0,32}[:=]\s{0,32}['"]([a-z0-9._~+/-]{16,1024})['"]"""
)
_RUST_REDACTION_TEST = re.compile(
    rb"#\[test\]\s{1,32}fn\s{1,8}\w{0,96}redact\w{0,64}\(\)\s{0,16}\{\s{1,32}let \Z"
)
_PEM = re.compile(rb"-----BEGIN (?:[A-Z0-9]{1,40} ){0,4}PRIVATE KEY(?: BLOCK)?-----")
_URL = re.compile(
    rb"://(?P<user>[^/\s:@?#]{0,256}):(?P<password>[^/\s@?#]{1,1024})@"
    rb"(?P<host>[A-Za-z0-9_.-]{1,255})"
)
_KEY = (
    rb"(?:[a-z0-9]{1,32}[_-]){0,6}"
    rb"(?:password|passwd|passphrase|pwd|api[_-]?key|(?:client|access)[_-]?secret"
    rb"|(?:access|refresh|auth)[_-]?token|secret[_-]?(?:access[_-]?)?key)"
)
_ASSIGN = re.compile(
    rb"(?i)(?<![a-z0-9])(?:"
    rb"""(?:-D|--)?['"]?""" + _KEY + rb"""['"]?(?::STRING)?\s{0,32}[:=]\s{0,32}"""
    rb"|set\s{0,16}\(\s{0,16}" + _KEY + rb"\s{1,32}"
    rb"|--" + _KEY + rb"\s{1,32})"
    rb"""(?:"([^"\r\n]{1,1024})"|'([^'\r\n]{1,1024})'|([a-z0-9./_+!@%&*-]{1,1024})(?![a-z0-9./_+!@%&*(\-]))"""
)
_PLACEHOLDERS = {b"none", b"null", b"true", b"false", b"changeme", b"placeholder",
                 b"redacted", b"example", b"dummy", b"your_password", b"your-password"}

_SCRIPT = {".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs"}
_MEMBER = re.compile(rb"[a-zA-Z_$][a-zA-Z0-9_$]*(?:\.[a-zA-Z_$][a-zA-Z0-9_$]*)+")
_TERNARY = re.compile(rb"""\?\s{0,16}(?:'[^'\r\n]{1,128}'|"[^"\r\n]{1,128}")\s{0,16}:\s{0,16}\Z""")
_LABEL_PAIR = re.compile(
    rb"""['"]([\w.-]{1,48})\.username['"]\s{0,8}:\s{0,8}(?:'[^'\r\n]{1,96}'|"[^"\r\n]{1,96}")"""
    rb"""\s{0,8},\s{0,24}['"]\1\.\Z"""
)
_PASSWORD_CAPTIONS = {label.encode() for label in
                      ("Password", "Passwort", "Parolă", "Пароль", "Mot de passe", "Contraseña")}


def _source_expression(data, match, suffix):
    """Classify syntax at a candidate, without skipping nearby text or provider rules."""
    quoted, single, bare = match.groups()
    before = data[max(0, match.start() - 320):match.start()]
    if suffix == ".matrix":
        # This form decoding example represents the three-byte text a&b.
        return (bare == b"a%26b" and match[0].startswith(b"password=")
                and before.endswith((b'plus "name=ada+lovelace&', b'expected being "name=ada+lovelace&'))
                and data[match.end():match.end() + 1] == b'"')
    if suffix not in _SCRIPT:
        return False
    if bare:
        if not _MEMBER.fullmatch(bare):
            return False
        # Limit references to object fields, type members and variable declarations.
        lhs = match[0][:-len(bare)].rstrip()
        return ((lhs.endswith(b":") and before.rstrip().endswith((b"{", b",", b";")))
                or (lhs.endswith(b"=") and re.search(rb"\b(?:let|var|const)\s{1,16}\Z", before)))
    # In a conditional expression the colon separates the two display alternatives.
    end = match.start(1 if quoted else 2) - 1
    if _TERNARY.search(data[max(0, end - 192):end]):
        return True
    return ((quoted or single) in _PASSWORD_CAPTIONS and match[0].startswith((b"password'", b'password"'))
            and _LABEL_PAIR.search(before))


def _literal(value: bytes) -> bool:
    value = value.strip()
    return (len(value) >= 4 and value.lower() not in _PLACEHOLDERS
            and not value.startswith((b"$", b"<", b"{", b"%", b"env.", b"process.env."))
            and bool(value.strip(b"*")))


def _finding(data: bytes, *, config=False, suffix="", previous=0, final=True):
    for rule, kind in ((_PROVIDER, "provider token"), (_PEM, "private key"),
                       (_BEARER, "bearer token")):
        for match in rule.finditer(data):
            # Reconsider split matches, but never reinterpret the start of the
            # overlapping window as a new word boundary in already checked text.
            if match.end() > previous:
                return kind, match.start()
    for match in _TOKEN.finditer(data):
        if match.end() <= previous:
            continue
        # A known display sentinel is the first binding of a Rust redaction
        # test. Keep scanning the rest of the line, including other bindings.
        if (suffix == ".rs" and match[1] == b"private-display-value"
                and match[0].startswith(b'secret = "')
                and _RUST_REDACTION_TEST.search(data[max(0, match.start() - 320):match.start()])):
            continue
        return "credential assignment", match.start()
    for match in _URL.finditer(data):
        if not match["password"].startswith((b"$", b"{", b"<")):
            return "credential in URL", match.start()
    for match in _ASSIGN.finditer(data):
        # A bare expression may continue in the next read. Wait for its
        # delimiter before deciding whether this is a reference or a literal.
        if not final and match.end() == len(data) and match[3]:
            continue
        if match.end() <= previous or _source_expression(data, match, suffix):
            continue
        quoted, single, bare = match.groups()
        value = quoted or single or bare
        # A bare identifier in source is usually a variable, not a password.
        if (bare and not config and re.fullmatch(rb"[A-Za-z_]+", bare)
                and not match[0].lower().startswith((b"set", b"-d", b"--"))
                and b"=" + bare not in match[0]):
            continue
        if _literal(value):
            return "credential assignment", match.start()
    return None


def audit_arguments(args: Iterable[str]) -> None:
    """Check both single arguments and separate option/value pairs."""
    previous = b""
    for argument in args:
        current = os.fsencode(argument)
        if len(current) > _BLOCK or b"\0" in current:
            raise ValueError("CMake audit: invalid or oversized argument")
        result = _finding(previous + current, config=True)
        if result:
            raise ValueError(f"CMake audit: possible {result[0]} in command arguments")
        previous = current + b" " if current.startswith(b"--") else b""


def _same(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _scan(fd: int, path: Path) -> None:
    label = _label(path)
    before = os.fstat(fd)
    if not stat.S_ISREG(before.st_mode):
        raise ValueError("CMake audit: expected a regular file")
    head = os.read(fd, 8192)
    if path.name.lower() == "records.djn" or head.startswith(LOCAL_VAULT_HEADERS):
        raise ValueError("CMake audit: local key or vault data cannot enter a project")
    if head.startswith(_BINARY) or (head.startswith(b"RIFF") and head[8:12] in (b"WAVE", b"WEBP", b"AVI ")):
        return
    if before.st_size > _MAX_TEXT:
        raise ValueError(f"CMake audit: input exceeds the text size limit in {label}")
    config = (path.name.startswith(".env") or path.name == "CMakeLists.txt"
              or path.suffix.lower() in (".cmake", ".ini", ".conf", ".yaml", ".yml", ".toml", ".properties"))
    part, tail, line, total = head, b"", 1, 0
    while part:
        total += len(part)
        if total > before.st_size:
            raise ValueError("CMake audit: input changed during scan")
        # Common UTF-16 project files have NULs between their ASCII code units.
        block = tail + part.replace(b"\0", b"")
        result = _finding(block, config=config, suffix=path.suffix.lower(),
                          previous=max(0, len(tail) - 1), final=total == before.st_size)
        if result:
            kind, offset = result
            number = line + block.count(b"\n", 0, offset)
            raise ValueError(f"CMake audit: possible {kind} in {label} at line {number}")
        split = max(0, len(block) - _OVERLAP)
        line += block.count(b"\n", 0, split)
        tail = block[split:]
        part = os.read(fd, _BLOCK)
    if total != before.st_size or _same(before) != _same(os.fstat(fd)):
        raise ValueError("CMake audit: input changed during scan")


def _label(path: Path) -> str:
    encoded = os.fsencode(path)
    if _finding(encoded):
        raise ValueError("CMake audit: possible credential in an input name")
    return ascii(str(path))[:240]


def _open(parent, name, *, directory=False):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    if directory:
        flags |= os.O_DIRECTORY
    return os.open(name, flags, dir_fd=parent)


@contextmanager
def _directory(path):
    if os.name == "nt":
        from windows_files import directory
        with directory(path) as parent:
            yield parent
        return
    if os.open not in os.supports_dir_fd or os.scandir not in os.supports_fd:
        raise ValueError("CMake audit: platform lacks safe directory traversal")
    fd = _open(None, path.anchor or ".", directory=True)
    try:
        parts = path.parts[1:] if path.anchor else path.parts
        for name in parts:
            child = _open(fd, name, directory=True)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _file(parent, name, relative):
    if os.name == "nt":
        from windows_files import child
        with child(parent, name) as fd:
            _scan(fd, relative)
        return
    info = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("CMake audit: unsupported file or link")
    fd = _open(parent, name)
    try:
        if _same(os.fstat(fd)) != _same(info):
            raise ValueError("CMake audit: input changed during open")
        _scan(fd, relative)
    finally:
        os.close(fd)


def _file_link(root_fd, parent_fd, relative):
    # Resolve one relative file link within the selected root. Open every
    # component from pinned parent descriptors, refusing further links.
    target = Path(os.readlink(relative.name, dir_fd=parent_fd))
    parts = list(relative.parent.parts)
    if target.is_absolute():
        raise ValueError("CMake audit: absolute source link")
    descended = False
    for part in target.parts:
        if part == "..":
            if descended or not parts:
                raise ValueError("CMake audit: source link outside project")
            parts.pop()
        else:
            descended = True
            parts.append(part)
    if not parts:
        raise ValueError("CMake audit: invalid source link")
    fd = os.dup(root_fd)
    try:
        for name in parts[:-1]:
            child = _open(fd, name, directory=True)
            os.close(fd)
            fd = child
        _file(fd, parts[-1], relative)
    finally:
        os.close(fd)


def _generated(relative):
    parts = relative.parts
    return (parts[-2:] == (".execute", "djinn-void")
            or (parts[-3:-1] == (".execute", "djinn-runtime")
                and relative.name in ("audits", "logs", "nil-sdk")))


@contextmanager
def _subdirectory(parent, name):
    if os.name == "nt":
        from windows_files import child
        with child(parent, name, folder=True) as path:
            yield path
        return
    fd = _open(parent, name, directory=True)
    try:
        yield fd
    finally:
        os.close(fd)


def _configured_build(parent):
    try:
        if os.name == "nt":
            from windows_files import child
            with child(parent, "CMakeCache.txt"):
                return True
        return stat.S_ISREG(os.stat("CMakeCache.txt", dir_fd=parent, follow_symlinks=False).st_mode)
    except FileNotFoundError:
        return False


def _walk(root_fd, fd, folder):
    if len(folder.parts) > _MAX_DEPTH:
        raise ValueError("CMake audit: source tree too deep")
    with os.scandir(fd) as entries:
        for entry in entries:
            name = entry.name
            if os.name == "nt":
                # Also refuse junctions or links in otherwise excluded locations.
                attrs = entry.stat(follow_symlinks=False).st_file_attributes
                if attrs & (stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_DEVICE):
                    raise ValueError("CMake audit: unsupported Windows source entry")
            if name == ".git":
                if not (entry.is_dir(follow_symlinks=False) or entry.is_file(follow_symlinks=False)):
                    raise ValueError("CMake audit: invalid repository metadata entry")
                continue
            relative = folder / name
            if entry.is_symlink():
                _file_link(root_fd, fd, relative)
            elif entry.is_dir(follow_symlinks=False):
                if _generated(relative):
                    continue
                with _subdirectory(fd, name) as child:
                    if relative.parts == ("build",) and _configured_build(child):
                        continue
                    _walk(root_fd, child, relative)
            else:
                _file(fd, name, relative)


def audit_file(path: Path) -> None:
    """Validate a separately selected regular input, without following links."""
    try:
        with _directory(path.parent) as parent:
            _file(parent, path.name, Path(path.name))
    except OSError:
        raise ValueError("CMake audit: cannot read selected file safely") from None


def audit_tree(root: Path) -> None:
    """Check a complete source tree before starting any build process."""
    try:
        with _directory(root) as fd:
            _walk(fd, fd, Path())
    except OSError:
        raise ValueError("CMake audit: cannot read complete source tree safely") from None
