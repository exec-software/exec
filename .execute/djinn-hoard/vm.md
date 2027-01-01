# Disposable project VMs

Use `djinn vm` to boot an offline development machine through
[Fission](https://github.com/exec-software/exec-anomalous-reliquary-fission).
A project selects a prepared image or assembles a Linux live CD from
pinned files. Every session starts fresh. Disk and RAM changes disappear
when the session ends. Only the imported inputs stay in the local store.

## Prepare the host

Use Linux x86-64 with Python 3.10+, QEMU system x86-64 with seccomp and
a trusted Fission installation. The packaged Fission CLI works without a
host NIL SDK. Keep its installation together. Put its `bin` directory on
PATH or select the executable by absolute path in your local environment.
For a Fission source checkout, follow its SDK setup first.

```sh
export DJINN_FISSION=/opt/Fission/bin/fission
./djinn vm status
```

The host needs QEMU and either a working native planner or the source
SDK. KVM accelerates compatible guests. TCG works without it. UEFI
requires OVMF. On Windows, use `.\djinn.ps1 vm list --project DIR`
to read profiles. Launches require a Linux host with those capabilities.
The [WSL route](windows.md) forwards Linux paths.

## Assemble a Linux development guest

Start with a trusted x86-64 kernel that can boot an initramfs, a static
BusyBox with the usual login, shell and mount applets, BIOS GRUB modules
under `/usr/lib/grub/i386-pc`, `grub-mkimage` and `genisoimage`.
Use a readable copy of the kernel. Run the following once per machine.

```sh
./djinn vm import /path/to/vmlinuz
./djinn vm import /path/to/busybox
```

Each command prints a SHA-256 digest and byte count. Match the digest
against a trusted copy. Imports require regular files without links.
Djinn keeps private copies in `$XDG_DATA_HOME/djinn/vm` or
`~/.local/share/djinn/vm`, outside Git. No file is downloaded. To retire
a pin, remove its local digest file once no project needs it.

Add a top-level `vm` object to the existing `djinn.<name>.nildata`.
Replace the two digest placeholders with the 64 lowercase hex digits
from the imports. The example expects a Git-tracked `src` directory.
Omit `sources` and `check` for an empty interactive workspace.

```text
  vm is an object
    linux is an object
      os is "linux"
      arch is "x86_64"
      kernel is "KERNEL_SHA256"
      busybox is "BUSYBOX_SHA256"
      memoryMiB is 1024
      cpus is 2
      sources is an array
        item is "src"
      end array
      check is an array
        item is "/bin/test"
        item is "-d"
        item is "/work/src"
      end array
    end object
  end object
```

Stage the manifest and selected source files before using `sources`.
Djinn checks their bytes against the Git index, audits the copies and
places only selected files under `/work`. Directories select their tracked
contents. Hidden paths, links, submodules, known private files and
generated package inputs are refused. Untracked neighbors stay on the host.
The manifest itself travels only if explicitly selected.

For extra tools, add a `tools` object in the profile. Each key is a guest
executable name and each value is the digest from importing that file.
For instance, mapping `uname` to the BusyBox digest installs the applet at
`/opt/bin/uname`. Use `libraries` for runtime files under `/lib64`, including
the executable's loader. Quote keys such as `"libc.so.6"`. The user session
searches `/opt/bin` before `/bin` and sets `LD_LIBRARY_PATH=/lib64`.
Pin every dependency or use an image with a complete SDK installed.

The check is a guest executable and its exact arguments. It runs as
the unprivileged `execute` user in `/work`. Select a guest test that
exercises the required tools. A nonzero result stops the boot before
`djinn.ready`. Only the guest initializes the disposable console login.
The password matches the user name. Root login stays locked. Use this
convenience only for isolated development data.

## Use a prepared system

Import a trusted standalone BIOS raw disk, flattened qcow2 disk or
bootable ISO. Use a second profile inside the same `vm` object. The example
expects the image to emit the indicated serial event after its own checks.

```text
    workstation is an object
      os is "linux"
      arch is "x86_64"
      image is "IMAGE_SHA256"
      media is "qcow2"
      firmware is "bios"
      memoryMiB is 4096
      cpus is 4
      accel is "auto"
      sdk is "nil-v1"
      readyEvent is "djinn.ready"
      timeout is 90
    end object
```

The digest pins the entire system. Account setup, SDK, source snapshot
and tools belong to that image. Djinn leaves existing accounts unchanged.
`os` and optional `sdk` are declarations. To check them at boot, have the
guest validate them and then write one newline-terminated JSON record
such as `{"schema":1,"event":"djinn.ready"}` to COM1. Without `readyEvent`,
verification covers only the VM lifecycle. The serial event is a guest
report, never a release qualification.

## Inspect, verify and run

```sh
./djinn vm list --project /work/sample
./djinn vm inspect linux --project /work/sample
./djinn vm verify linux --project /work/sample
./djinn vm run linux --project /work/sample --window
```

Omit `--project` for the current directory. Listing reads declarations only.
Inspection prepares private media and checks Fission's plan without booting.
Verification starts the VM, waits for any required event, pauses, resumes
and shuts down. Check the exit status and JSON lines. A pass with a required
event includes `serial` with the matching `observed` value and `shutdown`
with state `stopped`.

For `run`, keep the terminal open. Type `status`, `pause`, `resume` or
`shutdown` on separate lines. Closing stdin also discards the machine.
Use `--window` for the local guest console. The terminal controls Fission.
The session limit is 240 minutes by default. Set `--minutes` from 1 to 1440.

| Setting | Contract |
| --- | --- |
| Profile names | Start with a lowercase letter, then lowercase letters, digits or hyphens. Max 48 characters. Quote hyphenated keys. |
| Guest | Declare `os` and `arch`. Only `x86_64` is supported. Assembled guests use Linux BIOS. |
| Resources | 1–8 CPUs and 64–16384 MiB, at least 512 MiB for assembled guests. Defaults are 2 CPUs and 1024 MiB. |
| Boot | `accel` accepts `auto`, `kvm` or `tcg`. Prepared images accept `auto`, `bios` or `uefi` firmware. Both default to `auto` for prepared images. |
| Readiness | `timeout` is 1–300 seconds, default 90. |
| Pinned image | Optional `media` and `bytes` constrain the detected type and exact file size. Max input size is 64 GiB. |
| Live CD | Up to 64 tools, 64 libraries, 256 selections and 4096 files. Kernel, BusyBox, tools, libraries and sources share a 512 MiB input budget. Allow enough RAM to unpack them. |

## Isolation and limits

Use reviewed local images, programs and checkouts. Keep credentials,
private notebooks and production data out of all guest inputs. There is
no guest network, clipboard, shared folder, host command recipe or saved
machine. Fission uses a temporary overlay for disk writes, capped at 2 GiB.
Allow space for a private working copy and for assembled media. Never
point at a live system disk. Djinn compares the launch plan against
inspection, checks the private media digest again afterward and removes
its job directory. Only status and readiness return to the host. Save
artifacts through a separately reviewed process.
