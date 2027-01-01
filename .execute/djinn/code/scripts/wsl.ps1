# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
#Requires -Version 7.3

# Explicit Linux backend. Keep the distribution and Linux path separate, with
# no guessing about Windows drive mounts or translation of user arguments.
function ConvertFrom-DjinnWslPath([string] $Path) {
    if ($Path -notmatch '^\\\\(?:wsl\.localhost|wsl\$)\\([^\\]+)(?:\\(.*))?\z') {
        throw 'Use the WSL UNC path for both the starter and the working directory.'
    }
    $distribution = $Matches[1]
    $tail = ([string] $Matches[2]).TrimEnd('\')
    if ($distribution -match '^(?:-|\s|\.\.?\z)|\s\z' -or
        $Path -match '[\x00-\x1f/:*?"<>|]' -or
        ($tail -and $tail.Split('\').Where({ $_ -in '', '.', '..' }).Count)) {
        throw 'Expected an absolute, normalized WSL path.'
    }
    return [pscustomobject]@{ Distribution = $distribution; LinuxPath = '/' + $tail.Replace('\', '/') }
}

function New-DjinnWslStartInfo([string] $Kit, [string] $Directory, [string[]] $Arguments) {
    $root = ConvertFrom-DjinnWslPath $Kit
    $current = ConvertFrom-DjinnWslPath $Directory
    if ($current.Distribution -ne $root.Distribution) {
        throw 'Use the same WSL distribution for the starter and the working directory.'
    }
    $start = [System.Diagnostics.ProcessStartInfo]::new()
    $start.UseShellExecute = $false
    $start.WorkingDirectory = [Environment]::SystemDirectory
    $start.FileName = [System.IO.Path]::Combine($start.WorkingDirectory, 'wsl.exe')
    $setup = $Arguments.Count -gt 0 -and $Arguments[0] -ceq 'setup'
    $entry = if ($setup) { 'setup.sh' } else { 'djinn' }
    $program = $root.LinuxPath.TrimEnd('/') + '/' + $entry
    foreach ($word in '--distribution', $root.Distribution, '--cd', $current.LinuxPath, '--exec', $program) {
        $start.ArgumentList.Add($word)
    }
    for ($i = [int]$setup; $i -lt $Arguments.Count; $i++) {
        if ($Arguments[$i].Contains([char]0)) { throw 'Arguments cannot contain NUL.' }
        $start.ArgumentList.Add($Arguments[$i])
    }
    return $start
}

function Invoke-DjinnWslProcess([System.Diagnostics.ProcessStartInfo] $StartInfo) {
    $child = [System.Diagnostics.Process]::Start($StartInfo)
    try {
        $child.WaitForExit()
        return $child.ExitCode
    } finally {
        $child.Dispose()
    }
}

if ($MyInvocation.InvocationName -eq '.') { return }
$ErrorActionPreference = 'Stop'
try {
    if (-not $IsWindows -or -not [Environment]::Is64BitProcess) {
        throw 'Use 64-bit PowerShell on Windows with WSL 2.'
    }
    if ($PWD.Provider.Name -ne 'FileSystem') { throw 'Select a WSL filesystem directory first.' }
    $kit = [System.IO.Path]::GetFullPath('..\..\..\..', $PSScriptRoot)
    $start = New-DjinnWslStartInfo $kit $PWD.ProviderPath $args
    if (-not [System.IO.File]::Exists($start.FileName)) { throw 'The Windows WSL launcher is unavailable.' }
    exit (Invoke-DjinnWslProcess $start)
} catch {
    [Console]::Error.WriteLine("djinn wsl: $($_.Exception.Message)")
    exit 1
}
