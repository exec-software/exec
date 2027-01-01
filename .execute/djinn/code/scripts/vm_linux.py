# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
"""Assemble a private Linux live CD from pinned local inputs, without mounting it."""

from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess


# Only the guest initializes the console account. No account database from the
# host is copied, and the writable filesystem disappears on power-off.
_INIT = b"""#!/bin/busybox sh
set -eu
export PATH=/bin
/bin/busybox mount -t devtmpfs devtmpfs /dev
/bin/busybox mount -t proc proc /proc
/bin/busybox --install -s /bin
exec </dev/null >/dev/tty1 2>&1
mount -t sysfs sysfs /sys
hostname djinn
user=execute
printf '%s:%s\\n' "$user" "$user" | chpasswd -c sha512 2>/dev/null
test -x /bin/getty
test -x /bin/login
if ! su "$user" /check </dev/null; then
    echo 'Djinn guest check failed.'
    poweroff -f
    exit 1
fi
echo '{"schema":1,"event":"djinn.ready"}' >/dev/ttyS0
while :; do
    getty -L 38400 tty1 linux || sleep 1
done
"""

# Keep project arguments as data. Never render them into shell source or give
# the optional check inherited access to the provider's serial console.
_CHECK = b"""set -eu
cd /work
test "$(id -u)" = 1000
for tool in /opt/bin/*; do
    if test -e "$tool"; then test -x "$tool"; fi
done
export PATH=/opt/bin:/bin LD_LIBRARY_PATH=/lib64
set --
while IFS= read -r -d '' arg; do set -- "$@" "$arg"; done </check.argv
if test "$#" -gt 0; then exec "$@"; fi
"""

_GRUB = """linux /vmlinuz quiet console=tty1 panic=1
initrd /initrd
boot
"""


def _initramfs(output, busybox, tools, sources, check, libraries):
    """Write newc headers directly so a non-root builder can set guest ownership."""
    if any("\0" in arg for arg in check):
        raise ValueError("invalid guest argument")
    names = set()

    def add(name, mode, payload=b"", owner=0):
        path = PurePosixPath(name)
        if (path.is_absolute() or ".." in path.parts or str(path) != name
                or name in names or "\0" in name):
            raise ValueError("invalid or duplicate guest path")
        names.add(name)
        encoded = name.encode() + b"\0"
        size = payload.stat().st_size if isinstance(payload, Path) else len(payload)
        if size > 0xffffffff:
            raise ValueError("guest file exceeds the initramfs limit")
        fields = (len(names), mode, owner, owner, 1, 0, size, 0, 0, 0, 0, len(encoded), 0)
        output.write(b"070701" + "".join(f"{field:08x}" for field in fields).encode())
        output.write(encoded)
        output.write(b"\0" * (-output.tell() % 4))
        if isinstance(payload, Path):
            with payload.open("rb") as source:
                shutil.copyfileobj(source, output)
        else:
            output.write(payload)
        output.write(b"\0" * (-output.tell() % 4))

    for name in ("bin", "dev", "etc", "home", "opt", "opt/bin", "proc", "root", "sys", "var"):
        add(name, stat.S_IFDIR | 0o755)
    add("lib64", stat.S_IFDIR | 0o755)
    for name, source in sorted(libraries.items()):
        add("lib64/" + name, stat.S_IFREG | 0o755, source)
    add("tmp", stat.S_IFDIR | 0o1777)
    add("home/execute", stat.S_IFDIR | 0o700, owner=1000)
    add("work", stat.S_IFDIR | 0o755, owner=1000)
    add("bin/busybox", stat.S_IFREG | 0o755, busybox)
    add("init", stat.S_IFREG | 0o755, _INIT)
    add("check", stat.S_IFREG | 0o644, _CHECK)
    add("check.argv", stat.S_IFREG | 0o644, b"".join(arg.encode() + b"\0" for arg in check))
    add("etc/passwd", stat.S_IFREG | 0o644,
        b"root:x:0:0:root:/root:/bin/false\nexecute:x:1000:1000:execute:/home/execute:/bin/sh\n")
    add("etc/group", stat.S_IFREG | 0o644, b"root:x:0:\nexecute:x:1000:\n")
    add("etc/shadow", stat.S_IFREG | 0o600, b"root:!:::::::\nexecute:!:::::::\n")
    add("etc/profile", stat.S_IFREG | 0o644,
        b"export PATH=/opt/bin:/bin LD_LIBRARY_PATH=/lib64\ncd /work\n")
    for name, source in sorted(tools.items()):
        add("opt/bin/" + name, stat.S_IFREG | 0o755, source)
    for name, source in sorted(sources.items()):
        path = PurePosixPath("work") / name
        if str(path) != "work/" + name:
            raise ValueError("invalid guest source path")
        for parent in reversed(path.parents):
            if str(parent) != "." and str(parent) not in names:
                add(str(parent), stat.S_IFDIR | 0o755, owner=1000)
        mode = 0o755 if source.stat().st_mode & 0o111 else 0o644
        add(str(path), stat.S_IFREG | mode, source, owner=1000)
    add("TRAILER!!!", 0)


def build_iso(work: Path, kernel: Path, busybox: Path, tools: dict[str, Path],
              sources: dict[str, Path], check: list[str], libraries: dict[str, Path]) -> Path:
    """Build BIOS El Torito media. The caller owns and removes the scratch tree."""
    # Do not let a project supply a media builder or its working-directory settings.
    def run(*command):
        env = {"HOME": str(work), "PATH": "/usr/bin:/bin", "LC_ALL": "C"}
        subprocess.run(command, check=True, cwd=work, env=env, stdin=subprocess.DEVNULL)

    work = work.resolve()
    root = work / "cd"
    grub = root / "boot/grub"
    grub.mkdir(parents=True)
    (grub / "grub.cfg").write_text(_GRUB, encoding="ascii")
    shutil.copyfile(kernel, root / "vmlinuz")
    with (root / "initrd").open("xb") as output:
        _initramfs(output, busybox, tools, sources, check, libraries)

    core = work / "core.img"
    modules = Path("/usr/lib/grub/i386-pc")
    run("grub-mkimage", "-d", modules, "-O", "i386-pc", "-p", "/boot/grub",
        "-o", core, "biosdisk", "iso9660", "normal", "linux")
    (grub / "boot.img").write_bytes((modules / "cdboot.img").read_bytes() + core.read_bytes())
    image = work / "guest.iso"
    run("genisoimage", "-quiet", "-R", "-b", "boot/grub/boot.img", "-no-emul-boot",
        "-boot-load-size", "4", "-boot-info-table", "-o", image, root)
    return image
