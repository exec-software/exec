# Djinn on Windows

## Start from PowerShell

Use a trusted local checkout on a drive with ordinary NTFS directories.
Install x64 PowerShell 7.3 or later, x64 Python 3.10 or later and machine-wide
Git for Windows. Put Python and any required project executables on PATH.
Keep Linux and Windows checkouts separate.

For a source build, set `NIL_SDK` to a flat Windows x64 SDK containing
`nilbuild.exe`, `nilcompiler.exe`, `nilinterpreter.exe`, `niltest.exe` and
`nilstd/prelude.ny`. Use a matching SDK built from the [Windows workflow's pinned framework](../.github/workflows/djinn-windows.yml).
The interpreter must include the Windows process fix in NIL-0307. An older
VM can hang when a compiler writes a long diagnostic log. Rebuild embedded
bundles after replacing the interpreter.

```powershell
$env:NIL_SDK = 'C:\Tools\nil-sdk'
.\djinn.ps1 build --windows
.\djinn.ps1 version
.\djinn.ps1 inspect
.\djinn.ps1 ci
```

The first command builds the launcher payload from source. Other commands
also build it if absent. Run `build --windows` again after changing the
sources or SDK. The generated executable lives under
`.execute/djinn-void/windows/`. The kit keeps the Linux executable, host build
output and Windows build separate. The bootstrap invokes the trusted SDK
directly. It does not download software or install hooks.

## Work with projects

```powershell
.\djinn.ps1 check --project 'C:\Work\Client App'
.\djinn.ps1 build --project 'C:\Work\Client App'
.\djinn.ps1 test --project 'C:\Work\Client App'
.\djinn.ps1 package --project 'C:\Work\Client App'
.\djinn.ps1 vcs status --project 'C:\Work\Client App'
.\djinn.ps1 vcs conflicts --children C:\Work
.\djinn.ps1 home --workspace C:\Work --report
.\djinn.ps1 home --workspace C:\Work --checks --json
.\djinn.ps1 home --workspace C:\Work --packages --report
```

List declared [VM profiles](vm.md) with `.\djinn.ps1 vm list --project C:\Work\Client`.
Fission hosts run on Linux x86-64. For a suitable Linux environment, use
the explicit WSL route below with Linux paths and a Linux Fission install.

Use direct executable recipes and slash-separated, project-relative manifest
entries. Windows refuses batch scripts, shell recipes, alternate streams,
reserved names, junctions and other reparse points in source scans. Use
`python3` in a portable recipe to invoke the same Python that started Djinn.
Keep the worktree bytes equal to the Git blobs when packaging. A Windows
checkout that converts line endings can fail that check.

Native support covers NIL SDK discovery, project and CMake drivers, local
package inventory and read-only Git operations. Use `vcs identify`, `status`,
`history`, `diff`, `branch list` and `conflicts`. Report exits retain the
Linux convention, including exit 2 for unresolved paths. The Checks report
shows declarations and local tags. Windows does not record private run
history yet. `summary.checks.historyAvailable` is false. To package one
clean checkout from Home, run `home --project DIR --run package` explicitly.
It can execute project rules and replace an existing local output.

## Cross-build from Linux

Use a trusted Linux SDK and a matching x64 Windows NIL interpreter. The
interpreter supplies the target runtime. A Linux interpreter cannot produce
a Windows program by changing the file extension.

```sh
export NIL_SDK=/opt/nil-sdk
./djinn build --windows --interpreter /opt/windows-sdk/nilinterpreter.exe
```

The Linux launcher audits the starter before compiling. The Windows
executable must stay with its matching kit and providers. If the runtime
uses external DLLs, the target machine also needs those dependencies.
The Windows workflow builds the VM tools from the pinned public framework
and exercises the PowerShell launcher on a Windows runner.

## Explicit Linux route

Use Linux for Git writes, notifications, Forge, the private notebook,
Python dependency preparation, managed Rust projects, live sessions,
shared setup and the Lambda window. WSL 2 can run the Linux kit. The
window also needs WSLg, Lambda, NIL Display and the [Home setup](home.md).
Use Linux Git inside the distribution. In PowerShell, open the Linux kit
over its WSL share and use Linux spelling for arguments.

```powershell
Set-Location '\\wsl.localhost\Ubuntu\home\developer\exec'
.\djinn.ps1 --wsl inspect
.\djinn.ps1 --wsl home --workspace /home/developer/work
```

Both the launcher and current directory must belong to that distribution.
The bridge passes a literal argument vector to the system WSL executable.
It never changes the default distribution or silently retries a native
command. `--wsl setup` invokes the kit's Linux setup script.
