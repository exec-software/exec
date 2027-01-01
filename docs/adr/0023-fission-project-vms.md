# ADR 0023 — Provision disposable project guests through Fission

Proposed 2027-01-01.

## Context

Projects need different operating systems, tools and SDKs. Reusing an
operator's VM makes runs depend on past changes and personal accounts.
Fission already manages isolated boots, hardware selection and disposal.
Its current CLI has no generic guest command or file transfer channel.

## Decision

Add named `vm` profiles to the project manifest independently of the
build driver. Home reports declarations from its batched manifest reader.
Only an explicit Djinn VM command can start a guest. Use the installed
Fission CLI for host status, inspection, verification and foreground runs.

Import reviewed binaries by SHA-256 into a private local store. For a
prepared image, copy and verify the selected bytes. For Linux, generate
a BIOS live CD that carries an initramfs, pinned tools and optional audited
Git inputs. A single non-root console account exists in guest RAM. Run
the optional argument vector there before reporting readiness. Keep
root locked and the guest offline. Return lifecycle events and discard
the working copy on completion or failure.

## Tradeoffs

Copying, hashing and assembling media cost time and disk space. The
Linux builder requires host GRUB and ISO tools. Complete Windows or SDK
images need their own provisioning. Guest reports can be wrong. The
generic login is only suitable for offline, disposable development.
Persistent state, network access, remote login and artifact export need
separate designs. Keep the parser, provider and guest tools versioned
independently. No Fission dependency is required for ordinary builds.

## Verification

Run the [VM workflow](../vm.md) against a trusted offline test image and
a Linux recipe. Run `test_vm.py` and `test_vm_linux.py` from the kit's
script directory with Python isolated mode. Set `DJINN_TEST_VM_KERNEL`
and `DJINN_TEST_VM_BUSYBOX` to local regular files for the live test.
It expects a successful check as UID 1000 and a failed check without a
readiness event. Verify that both jobs leave empty scratch directories.

The packaged Fission CLI at
[`7d69dcb`](https://github.com/exec-software/exec-anomalous-reliquary-fission/tree/7d69dcb6ea658c08b4397db21b17744f668019b5)
booted a synthetic write fixture twice with the original disk digest.
An assembled guest ran a pinned Djinn binary against selected source.
The Anomalous guest reported its first frame. The Alpine ISO completed
the lifecycle check. The windowed Linux run accepted pause, resume and
shutdown with clipboard access disabled.
