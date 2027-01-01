# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""The Git implementation of the agent interface. No shell or porcelain display parsing."""

from contextlib import contextmanager
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import subprocess
import tempfile
from urllib.parse import urlsplit

TRANSPORT = Path(__file__).with_name("vcs-git.sh")
WINDOWS = os.name == "nt"
LIMIT = 16 * 1024 * 1024
OID = re.compile(rb"(?:[0-9a-f]{40}|[0-9a-f]{64})")
STATE = {"A": "added", "D": "deleted", "M": "modified", "T": "type-changed",
         "R": "renamed", "C": "copied", "?": "untracked", "U": "conflicted"}


class Refused(Exception):
    """Only fixed diagnostics may reach the CLI. Git errors can contain URLs or values."""


def require(ok, reason):
    if not ok:
        raise Refused(reason)


def _git_installations():
    """Only machine-wide installation roots. Never search the project or PATH."""
    import winreg
    for subkey, value, child in (
        (r"SOFTWARE\GitForWindows", "InstallPath", ""),
        (r"SOFTWARE\Microsoft\Windows\CurrentVersion", "ProgramFilesDir", "Git"),
    ):
        try:
            access = winreg.KEY_READ | winreg.KEY_WOW64_64KEY
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, subkey, 0, access) as key:
                location, kind = winreg.QueryValueEx(key, value)
            if kind == winreg.REG_SZ and re.match(r"^[A-Za-z]:[\\/]", location):
                yield Path(location) / child
        except OSError:
            continue


def windows_git():
    """Use the Git for Windows command-line launcher from a local installation."""
    for directory in _git_installations():
        tool = directory / "cmd" / "git.exe"
        try:
            if tool.is_absolute() and tool.is_file() and tool.resolve(strict=True) == tool:
                return tool
        except (OSError, RuntimeError):
            pass
    raise Refused("install Git for Windows for all users before using native Git")


def git_env():
    # A selected project always uses its own Git metadata. The dedicated
    # pre-commit gate, in contrast, inherits Git's temporary index directly.
    env = os.environ.copy()
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
                 "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX",
                 "GIT_NAMESPACE", "GIT_QUARANTINE_PATH", "GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS"):
        env.pop(name, None)
    env.update(GIT_LITERAL_PATHSPECS="1", GIT_TERMINAL_PROMPT="0", GIT_MERGE_AUTOEDIT="no",
               GIT_ALLOW_PROTOCOL=":".join(x for x in ("https", "ssh", "file")
                                         if x in env.get("GIT_ALLOW_PROTOCOL", "https:ssh:file").split(":")),
               LC_ALL="C")
    if WINDOWS:
        env.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0", GIT_ALLOW_PROTOCOL="",
                   GIT_PAGER="cat")
    return env


def run(command, root, env, *, data=b"", timeout=120, ok=(0,), reason="operation failed"):
    result = subprocess.run(command, cwd=root, env=env, input=data, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, timeout=timeout)
    require(result.returncode in ok, reason)
    require(len(result.stdout) < LIMIT, "result exceeds 16 MiB")
    return result


def audited_text(tool, data):
    if data:
        run([tool, "audit", "--stdin"], Path(tool).parent if WINDOWS else "/", git_env(), data=data,
            reason="credential or incomplete input scan, text withheld")


def records(raw):
    if not raw:
        return []
    require(raw.endswith(b"\0"), "incomplete Git response")
    return raw[:-1].split(b"\0")


def component(value):
    require(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", value), "invalid remote or unit name")
    return value


def branch_name(name):
    require(name and not name.startswith(("-", "@{")) and name != "HEAD"
            and ":" not in name and ".." not in name and "@{" not in name
            and not any(ord(c) < 32 for c in name), "invalid local branch name")
    return name


def checked_url(value, root):
    # Credentials belong to Git's credential helper or SSH agent.
    parsed = urlsplit(value)
    if re.fullmatch(r"[\w.-]+@[\w.-]+:[^\s]+", value):
        return value
    if parsed.scheme in {"ssh", "https"}:
        require(parsed.hostname and not parsed.password and not parsed.query and not parsed.fragment
                and (parsed.scheme == "ssh" or parsed.username is None), "use a credential-free remote")
        return value
    if parsed.scheme == "file":
        require(not parsed.netloc and not parsed.query and not parsed.fragment, "invalid file URL")
        return value
    source = root / value
    require(value and not parsed.scheme and not value.startswith("-") and source.is_dir(),
            "use a local mirror or a credential-free HTTPS or SSH remote")
    return str(source.resolve())


def local_path(value, *, all_files=False):
    path = PureWindowsPath(value) if WINDOWS else Path(value)
    if WINDOWS:
        require(not path.anchor and not any(p.lower() == ".git" or ":" in p for p in path.parts),
                "expected an explicit repository-relative path")
    require(value and not path.is_absolute() and ".." not in path.parts and ".git" not in path.parts
            and (all_files or path.parts), "expected an explicit repository-relative path")
    return path.as_posix() if WINDOWS else str(path)


class Git:
    def __init__(self, directory, tool, *, discover=True):
        self.root = directory.resolve(strict=True)
        self.tool = tool
        self.env = git_env()
        self.transport = ([windows_git(), "--no-replace-objects", "-c", "core.fsmonitor=false"]
                          if WINDOWS else [TRANSPORT])
        if discover:
            raw = self.output("rev-parse", "--show-toplevel")
            require(raw.endswith(b"\n"), "no Git worktree")
            path = raw[:-1]
            self.root = Path(os.fsdecode(path.removesuffix(b"\r") if WINDOWS else path))
            marker = self.root / ".git"
            require(marker.exists() and not marker.is_symlink(), "invalid worktree metadata")
            if WINDOWS:
                attributes = getattr(marker.lstat(), "st_file_attributes", 0)
                require(not attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT, "invalid worktree metadata")

    def command(self, *args, **opts):
        opts.setdefault("reason", f"git {args[0]} failed")
        return run([*self.transport, "-C", self.root, *args], self.root, self.env, **opts)

    def output(self, *args, **opts):
        return self.command(*args, **opts).stdout

    def revision(self):
        head = self.command("rev-parse", "-q", "--verify", "HEAD^{commit}", ok=(0, 1))
        return head.stdout.strip().decode("ascii") if head.returncode == 0 else None

    def branch(self):
        name = self.command("symbolic-ref", "--quiet", "--short", "HEAD", ok=(0, 1))
        if name.returncode:
            return None
        return os.fsdecode(name.stdout.rstrip(b"\r\n" if WINDOWS else b"\n"))

    def identify(self):
        return {"root": str(self.root), "branch": self.branch(), "revision": self.revision(),
                "forge": (self.root / ".exec/refs/HEAD").is_file()}

    def release_tag(self, version, revision):
        """Compare the exact local tag, peeling annotated tags down to a commit."""
        if self.revision() != revision:
            return None
        ref = "refs/tags/" + version
        if self.command("show-ref", "--verify", "--quiet", ref, ok=(0, 1)).returncode:
            return False
        tip = self.command("rev-parse", "--verify", "--quiet", ref + "^{commit}", ok=(0, 1))
        return tip.returncode == 0 and tip.stdout.strip() == revision.encode("ascii")

    def origin_status(self, branch, revision):
        """Compare with the last locally available same-name branch, without fetching."""
        if b"origin" not in self.output("remote").splitlines():
            return {"origin": False, "ahead": None, "behind": None}
        unknown = {"origin": True, "ahead": None, "behind": None}
        if not branch or not revision:
            return unknown
        ref = "refs/remotes/origin/" + branch
        tip = self.command("rev-parse", "--verify", "--quiet", ref + "^{commit}", ok=(0, 1))
        if tip.returncode:
            return unknown
        other = tip.stdout.strip()
        require(OID.fullmatch(other), "invalid tracking revision")
        ahead, behind = self.output("rev-list", "--left-right", "--count",
                                    revision + "..." + other.decode("ascii"), "--").split()
        return {"origin": True, "ahead": int(ahead), "behind": int(behind)}

    def status(self):
        rows = iter(records(self.output("status", "--porcelain=v1", "--untracked-files=all", "-z")))
        changes = []
        for row in rows:
            require(len(row) > 3 and row[2] == 32, "invalid Git status record")
            code = row[:2].decode("ascii")
            name = os.fsdecode(row[3:])
            old = os.fsdecode(next(rows)) if "R" in code or "C" in code else None
            if code in ("DD", "AU", "UD", "UA", "DU", "AA", "UU"):
                changes.append(dict(path=name, state="conflicted", staged=False, status=code))
                continue
            for i, change in enumerate(code):
                if change == " " or (i == 0 and change == "?"):
                    continue
                record = dict(path=name, state=STATE[change], staged=i == 0)
                if old is not None and change in "RC":
                    record["from"] = old
                changes.append(record)
        return {**self.identify(), "changes": changes,
                "conflictCount": sum(c["state"] == "conflicted" for c in changes)}

    def history(self, path, limit):
        if self.revision() is None:
            return {"commits": []}
        args = ["log", "--no-show-signature", "-z", f"--max-count={limit}",
                "--format=%H%x00%P%x00%at%x00%an%x00%s", "--"]
        if path:
            args.append(local_path(path))
        fields = records(self.output(*args))
        require(len(fields) % 5 == 0, "invalid Git history record")
        commits = []
        for i in range(0, len(fields), 5):
            rev, parents, timestamp, author, subject = fields[i:i + 5]
            commits.append(dict(revision=rev.decode(), parents=parents.decode().split(),
                                timestamp=int(timestamp), author=os.fsdecode(author),
                                subject=os.fsdecode(subject)))
        return {"commits": commits}

    def diff(self, staged, paths):
        options = ["--cached"] if staged else []
        fields = iter(records(self.output("diff", "--no-ext-diff", "--no-textconv", "--name-status",
                                         "-z", *options, "--", *map(local_path, paths))))
        changes = []
        for code in fields:
            kind = chr(code[0])
            item = dict(state=STATE[kind], staged=staged)
            if kind in "RC":
                item["from"] = os.fsdecode(next(fields))
            item["path"] = os.fsdecode(next(fields))
            changes.append(item)
        return {"changes": changes}

    def gate(self):
        run([self.tool, "audit", "--staged"], self.root, self.env, timeout=900,
            reason="index refused, run djinn audit --staged for redacted findings")

    @contextmanager
    def pending_index(self, before_publish=None):
        """Serialize staging with Git's lock and publish only a fully checked index."""
        raw = self.output("rev-parse", "--path-format=absolute", "--git-path", "index")
        index = Path(os.fsdecode(raw[:-1]))
        lock = index.with_name(index.name + ".lock")
        require(not index.is_symlink(), "unsafe Git index")
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise Refused("Git index is busy") from None
        published = False
        try:
            with os.fdopen(fd, "wb") as output, tempfile.TemporaryDirectory(dir=index.parent) as work:
                staged = Path(work) / "index"
                if index.exists():
                    # Git checks same-size edits against the index mtime. A
                    # fresh timestamp on either copy can hide a rapid rewrite.
                    shutil.copy2(index, staged)
                self.env["GIT_INDEX_FILE"] = str(staged)
                yield
                self.gate()
                with staged.open("rb") as source:
                    shutil.copyfileobj(source, output)
                    stamp = os.fstat(source.fileno()).st_mtime_ns
                output.flush()
                os.utime(output.fileno(), ns=(stamp, stamp))
                os.fsync(output.fileno())
            if before_publish:
                before_publish()
            os.replace(lock, index)
            published = True
        finally:
            self.env.pop("GIT_INDEX_FILE", None)
            if not published:
                lock.unlink(missing_ok=True)

    def staged_files(self):
        items = {}
        for row in records(self.output("ls-files", "--stage", "-z")):
            header, path = row.split(b"\t", 1)
            mode, oid, stage = header.split()
            require(stage == b"0" and mode in (b"100644", b"100755") and OID.fullmatch(oid),
                    "expected regular, resolved Git entries")
            items[os.fsdecode(path)] = (mode.decode(), oid.decode())
        return items

    def blob(self, oid):
        require(OID.fullmatch(oid.encode()), "invalid blob id")
        return self.output("cat-file", "blob", oid)

    def branches(self, args):
        if args.op == "list":
            names = self.output("for-each-ref", "--format=%(refname:strip=2)", "refs/heads")
            return {"branches": [os.fsdecode(n) for n in names.splitlines()], "branch": self.branch()}
        name = branch_name(args.name)
        audited_text(self.tool, os.fsencode(name))
        if args.op == "create":
            self.output("branch", "--", name)
        elif args.op == "switch":
            self.output("switch", "--no-guess", "--", name)
        elif args.op == "rename":
            audited_text(self.tool, os.fsencode(args.new))
            self.output("branch", "-m", "--", name, branch_name(args.new))
        else:
            self.output("branch", "-d", "--", name)
        return self.identify()

    def check_publication(self, remote, revision):
        """Scan each outgoing commit, even if a later commit removed its secrets."""
        # Use current server advertisements, not possibly stale remote-tracking
        # refs. One destination keeps the audited range tied to the actual push.
        url = self.output("remote", "get-url", "--all", remote)
        require(len(url.splitlines()) == 1 and url == self.output("remote", "get-url", "--push",
                                                                  "--all", remote),
                "publication requires one matching fetch and push URL")
        require(self.output("rev-parse", "--is-shallow-repository") == b"false\n",
                "publication requires complete local ancestry")
        tips = set()
        for line in self.output("ls-remote", "--refs", "--heads", "--", remote, timeout=600).splitlines():
            oid, ref = line.split(b"\t", 1)
            require(OID.fullmatch(oid) and ref.startswith(b"refs/heads/"), "invalid remote response")
            tips.add(oid)
        # Unfetched refs can only cause more history to be checked. Never
        # fetch objects or update refs as a side effect of the audit.
        revisions = [revision.encode()]
        if tips:
            answers = self.output("cat-file", "--batch-check", data=b"\n".join(tips) + b"\n")
            for row in answers.splitlines():
                oid, kind, *_ = row.split()
                if oid in tips and kind == b"commit":
                    revisions.append(b"^" + oid)
        outgoing = self.output("rev-list", "--stdin", data=b"\n".join(revisions) + b"\n").splitlines()
        with tempfile.TemporaryDirectory() as tmp:
            self.env["GIT_INDEX_FILE"] = str(Path(tmp) / "candidate")
            try:
                for oid in outgoing or [revision.encode()]:
                    require(OID.fullmatch(oid), "invalid outgoing revision")
                    try:
                        audited_text(self.tool, self.output("cat-file", "commit", oid))
                        self.output("read-tree", oid)
                        self.gate()
                    except Refused:
                        raise Refused(f"outgoing commit {oid.decode()} failed its audit") from None
            finally:
                del self.env["GIT_INDEX_FILE"]

    def remote_action(self, action, remote):
        remote = component(remote)
        head = self.branch()
        require(action == "fetch" or head, "a local branch is required")
        if action == "publish":
            # Publish exactly the audited revision. Never use a push default,
            # wildcard refspec, force, or the caller's unstaged file bytes.
            revision = self.revision()
            require(revision, "no revision to publish")
            audited_text(self.tool, os.fsencode(head))
            self.check_publication(remote, revision)
            self.output("push", "--no-follow-tags", "--porcelain", "--", remote,
                        f"{revision}:refs/heads/{head}", timeout=600)
        elif action == "fetch":
            self.output("fetch", "--no-recurse-submodules", "--", remote, timeout=600)
        else:
            require(not self.status()["changes"], "sync requires a clean worktree")
            self.output("fetch", "--no-recurse-submodules", "--", remote, f"refs/heads/{head}",
                        timeout=600)
            self.output("merge", "--ff-only", "--no-edit", "FETCH_HEAD",
                        reason="cannot fast-forward, review divergence")
        return {**self.identify(), "remote": remote}

    def unit(self, args):
        base = self.root / ".execute/djinn-void/units"
        require((self.root / ".execute").is_dir() and base.resolve() == base,
                "unit operations require a managed checkout without linked directories")
        if args.op == "add":
            audited_text(self.tool, os.fsencode(args.name + "\n" + args.url))
            dest = base / component(args.name)
            require(not os.path.lexists(dest), "unit already exists")
            # check-ignore has no literal pathspec mode. This path is a
            # fixed prefix plus a validated, single-component unit name.
            check_env = dict(self.env, GIT_LITERAL_PATHSPECS="0")
            ignored = run([TRANSPORT, "check-ignore", "-q", "--", str(dest.relative_to(self.root))],
                          self.root, check_env, ok=(0, 1))
            require(not ignored.returncode, "unit storage must be ignored by Git")
            base.mkdir(parents=True, exist_ok=True)
            self.output("clone", "--no-local", "--", checked_url(args.url, self.root), dest, timeout=600)
        units = []
        for child in sorted(base.iterdir()) if base.exists() else []:
            if child.is_dir() and not child.is_symlink() and (child / ".git").exists():
                units.append({"name": child.name, **Git(child, self.tool).identify()})
        return {"units": units}

    def execute(self, args):
        action = args.action
        if action == "identify":
            return self.identify()
        if action == "status":
            return self.status()
        if action == "history":
            return self.history(args.path, args.limit)
        if action == "diff":
            return self.diff(args.staged, args.paths)
        if action == "stage":
            with self.pending_index():
                self.output("add", "--", *(local_path(p, all_files=True) for p in args.paths))
        elif action == "unstage":
            paths = list(map(local_path, args.paths))
            if self.revision() is None:
                self.output("rm", "-r", "--cached", "--", *paths)
            else:
                self.output("restore", "--staged", "--", *paths)
        elif action == "remove":
            self.output("rm", *(["--cached"] if args.cached else []), "--", *map(local_path, args.paths))
        elif action == "move":
            src, dest = map(local_path, (args.source, args.destination))
            audited_text(self.tool, os.fsencode(dest))
            self.output("mv", "--", src, dest)
        elif action == "commit":
            require(args.message.strip(), "a nonempty message is required")
            audited_text(self.tool, args.message.encode())
            self.gate()
            self.output("commit", "--quiet", "--file=-", data=args.message.encode(), timeout=900,
                        reason="Git commit failed, check staged changes, identity, signing and hooks")
            return self.identify()
        elif action == "branch":
            return self.branches(args)
        elif action in ("publish", "fetch", "sync"):
            return self.remote_action(action, args.remote)
        elif action == "unit":
            return self.unit(args)
        elif action == "review":
            self.gate()
            head = self.branch()
            require(head, "review requires a local branch")
            audited_text(self.tool, "\n".join([head, args.base, args.title, args.body]).encode())
            result = run(["gh", "pr", "create", "--base", branch_name(args.base), "--head", head,
                          "--title", args.title, "--body-file", "-"], self.root,
                         {**self.env, "GH_PROMPT_DISABLED": "1"}, data=args.body.encode(),
                         reason="GitHub review failed, publish first and verify gh access")
            return {"url": result.stdout.decode().strip()}
        else:
            raise Refused("unsupported Git operation")
        return self.status()
