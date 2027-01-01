# ADR 0021 — Build Djinn for Windows from the same NIL project

Proposed 2027-01-01.

## Context

The starter ships a Linux VM bundle. Its provider lookup, private state
and display depend on Linux facilities. The same projects also need a
Windows entry point. A cross-build using the normal output directory can
replace the host's executable because nilbuild names the VM bundle for
the build host.

## Decision

Use the same Matrix and Ny project and the host SDK's locked VM build.
Supply the target interpreter explicitly and isolate the build directory.
Validate the Windows x64 executable format and replace the managed output
only after success. A native build also runs the new executable first.

PowerShell invokes the kit's isolated Python provider. It delegates project
parsing to the bundled NILData reader and uses the same recipe, source and
CMake drivers. Native scans pin directory handles and reject reparse points.
The Git transport uses a machine installation and retains redaction and
literal argument handling. Normalize the Windows working directory before
comparing it with Git's reported root. Preserve the exact root requirement.

Keep writes through the native Git provider disabled until the index lock,
commit hook and Forge verification paths have Windows coverage. The
operator can explicitly select a Linux checkout through WSL. The native
launcher never switches operating systems after a failure.

## Tradeoffs

The starter needs a compatible SDK for a fresh Windows build. The wrapper
uses Python and PowerShell, and the two hosts have separate generated
outputs. Native history needs private storage with Windows ACLs. Native
Home needs a Windows display provider and DLL loader. WSL users keep
their Linux workspace and SDK inside one distribution.

## Verification

Follow [Windows setup](../windows.md). Run the three Windows Python test
scripts, the PowerShell argument test and Djinn CI. Check both versions of
the launcher against disposable Git projects with spaces and Unicode in
their paths. Exercise a nonzero recipe exit, conflict reports, repeated
source archives, CMake installation, junction refusals and a failed
rebuild with an existing package. Compare the Linux binary before and
after a cross-build. Verify that Windows reads drive-qualified manifests
and reports the selected toolkit.
