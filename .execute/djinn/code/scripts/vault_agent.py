# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
"""One local, operator-approved use of an encrypted record. No value-returning API."""

import argparse
from contextlib import contextmanager
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import signal
import socket
import stat
import struct
import sys
import warnings


class Refused(Exception):
    """Messages must be fixed text. Never format an input or an exception into them."""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "djinn vault agent: invalid arguments. See --help.\n")


def arguments():
    parser = Parser(prog="djinn vault agent", description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="operation", required=True)
    for name, help_text in (
            ("init", "create an encrypted catalogue and a separate passphrase-protected key"),
            ("put", "store a private record using hidden terminal input or an anonymous pipe"),
            ("inventory", "review private tags on the operator terminal"),
            ("remove", "remove one record after confirmation"),
            ("verify", "unlock and authenticate the complete catalogue"),
            ("serve", "offer one operation from an attended terminal for up to five minutes"),
            ("list", "discover the offered operation for this project"),
            ("use", "request one use of an offered operation")):
        cmd = commands.add_parser(name, help=help_text, allow_abbrev=False)
        if name not in ("list", "use"):
            cmd.add_argument("--vault", type=Path, required=True, metavar="DIR")
            cmd.add_argument("--key", type=Path, metavar="FILE",
                             default=Path.home() / ".config/djinn/keys/agent.key")
        if name == "put":
            cmd.add_argument("--stdin", action="store_true", help="read exact bytes from a pipe")
            cmd.add_argument("--replace", action="store_true", help="rotate an existing record")
        if name in ("serve", "list", "use"):
            cmd.add_argument("--project", type=Path, default=Path.cwd(), metavar="DIR")
        if name in ("serve", "use"):
            cmd.add_argument("action", metavar="ACTION", help="public operation name")
        if name == "serve":
            cmd.add_argument("--consumer", type=Path, required=True, metavar="EXECUTABLE")
            cmd.add_argument("--seconds", type=int, default=300, metavar="N")
    if sys.argv[1:2] != ["agent"]:
        raise Refused("use the installed Djinn launcher")
    args = parser.parse_args(sys.argv[2:])
    if not valid_action(getattr(args, "action", "default")):
        raise Refused("choose a short lowercase operation name")
    if not 1 <= getattr(args, "seconds", 300) <= 300:
        raise Refused("use a lease from 1 to 300 seconds")
    return args


def valid_action(value):
    return re.fullmatch(r"[a-z][a-z0-9-]{0,39}", value) is not None


def hidden(console, prompt):
    # getpass otherwise falls back to echoed input on a non-interactive host.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(prompt, stream=console)


def unlock(console, creating=False):
    text = hidden(console, "Vault passphrase: ")
    if len(text) < 12 or len(text.encode()) > 1024 or any(c in text for c in "\0\r\n"):
        raise Refused("use at least 12 characters and at most 1024 UTF-8 bytes")
    if creating and text != hidden(console, "Confirm passphrase: "):
        raise Refused("passphrases did not match")
    return text.encode()


def private_tag(console):
    from vault_storage import valid_tag
    tag = hidden(console, "Private record tag: ")
    if not valid_tag(tag):
        raise Refused("use a lowercase tag of 1 to 40 letters, digits, underscores or hyphens")
    return tag


def read_record(console, piped):
    from vault_storage import MAX_VALUE
    if not piped:
        return hidden(console, "Record value: ").encode()
    fd = sys.stdin.fileno()
    if (not stat.S_ISFIFO(os.fstat(fd).st_mode)
            or not os.readlink(f"/proc/self/fd/{fd}").startswith("pipe:[")):
        raise Refused("supply the record over an anonymous pipe")
    return sys.stdin.buffer.read(MAX_VALUE + 1)


def manage(args, console):
    from vault_storage import initialize, opened
    name = args.operation
    if name == "init":
        initialize(args.vault, args.key, unlock(console, creating=True))
        return
    changing = name in ("put", "remove")
    tag = private_tag(console) if changing else None
    phrase = unlock(console)
    if name == "remove" and hidden(console, "Type remove to confirm: ") != "remove":
        raise Refused("removal cancelled")
    value = read_record(console, args.stdin) if name == "put" else None
    with opened(args.vault, args.key, phrase, write=changing) as records:
        if name == "put":
            if args.replace != (tag in records):
                raise Refused("use --replace only when rotating an existing record")
            records[tag] = value
        elif name == "remove":
            if tag not in records:
                raise Refused("no matching record")
            del records[tag]
        elif name == "inventory":
            print("Private record tags", *sorted(records), sep="\n", file=console, flush=True)


def identity(project):
    # Resolve independently at each end. The socket contains neither a path nor a tag.
    root = project.resolve(strict=True)
    info = root.stat()
    if not stat.S_ISDIR(info.st_mode):
        raise Refused("choose an existing project directory")
    name = os.fsencode(root) + f":{info.st_dev}:{info.st_ino}".encode()
    return root, f"\0djinn-agent-{os.geteuid()}-{hashlib.sha256(name).hexdigest()}"


def same_user(connection):
    cred = struct.Struct("3i")
    peer = connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, cred.size)
    return cred.unpack(peer)[1] == os.geteuid()


def request(args):
    _, address = identity(args.project)
    listing = args.operation == "list"
    message = b"list" if listing else b"use " + args.action.encode()
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as client:
            client.settimeout(335)
            client.connect(address)
            if not same_user(client):
                raise Refused("different operator account")
            client.sendall(message)
            reply = client.recv(80)
    except OSError:
        raise Refused("no active operator for this project") from None
    if listing:
        action = reply.decode("ascii")
        if not valid_action(action):
            raise Refused("invalid offer")
        print(json.dumps({"actions": [action]}))
    elif reply == b"ok":
        print('{"status":"completed"}')
    else:
        raise Refused("operation denied or unsuccessful")


@contextmanager
def deadline(seconds):
    def expired(signum, frame):
        raise Refused("offer expired")

    previous = signal.signal(signal.SIGALRM, expired)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def accept_one(listener, action):
    while True:
        connection, _ = listener.accept()
        try:
            if same_user(connection):
                connection.settimeout(2)
                message = connection.recv(80)
                if message == b"use " + action.encode():
                    return connection
                if message == b"list":
                    connection.sendall(action.encode())
        except OSError:
            pass
        connection.close()


def serve(args, console):
    import select
    from vault_consumer import invoke, prepare
    from vault_storage import opened

    project, address = identity(args.project)
    pin = prepare(args.consumer, project)
    with deadline(args.seconds):
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
            listener.bind(address)
            listener.listen(4)
            print(f"Offering {args.action} for {ascii(str(project))} for {args.seconds} seconds.",
                  file=console, flush=True)
            caller = accept_one(listener, args.action)
        # No further requests can queue behind the pending approval.
        with caller:
            print(f"One request for {args.action} in {ascii(str(project))}.\n"
                  f"Consumer {ascii(str(args.consumer))}\nSHA-256 {pin}\n"
                  "This program will receive one private record on standard input.",
                  file=console, flush=True)
            if hidden(console, "Type the operation name to approve once: ") != args.action:
                raise Refused("operation denied")
            tag = private_tag(console)
            with opened(args.vault, args.key, unlock(console)) as records:
                if tag not in records or identity(args.project) != (project, address):
                    raise Refused("request is no longer available")
                if select.select([caller], [], [], 0)[0]:
                    raise Refused("requester disconnected or sent additional input")
                signal.alarm(0)
                if not invoke(args.consumer, project, pin, records[tag], 30):
                    raise Refused("consumer did not complete")
            caller.sendall(b"ok")


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    args = arguments()
    if args.operation in ("list", "use"):
        request(args)
        return
    if not args.vault.is_absolute() or not args.key.is_absolute():
        raise Refused("use absolute vault and key paths")
    with open("/dev/tty", "w", encoding="utf-8") as console:
        if not console.isatty():
            raise Refused("an operator terminal is required")
        if args.operation == "serve":
            serve(args, console)
        else:
            manage(args, console)
        print("Completed.", file=console, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Refused as error:
        sys.exit(f"djinn vault agent: {error}")
    except KeyboardInterrupt:
        raise SystemExit(130)
    except (OSError, ValueError, EOFError, getpass.GetPassWarning, RuntimeError, ImportError):
        sys.exit("djinn vault agent: unavailable. Check the terminal, private paths and key.")
