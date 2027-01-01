# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
#Requires -Version 7.3

# Runs on PowerShell for Linux or Windows, without a distribution or network.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Assert-DjinnWords($Actual, $Expected) {
    if ($Actual.Count -ne $Expected.Count) { throw 'Argument count changed.' }
    for ($i = 0; $i -lt $Actual.Count; $i++) {
        if (-not [string]::Equals($Actual[$i], $Expected[$i], [StringComparison]::Ordinal)) {
            throw "Argument $i changed."
        }
    }
}

$words = @('home', '--workspace', '/work/One Two', '--json', '', 'Ω', 'a"b', 'a & b', '$(exit 7)', 'end\')
$expected = @('--distribution', 'Dev Box', '--cd', '/home/me/Work Ω',
              '--exec', '/home/me/Kit A/djinn') + $words
if ($args.Count -gt 0 -and $args[0] -ceq '--fixture-argv') {
    # Inspect raw OS arguments before the child's PowerShell option binding.
    $raw = [Environment]::GetCommandLineArgs()
    $offset = [Array]::IndexOf($raw, '--fixture-argv') + 1
    Assert-DjinnWords $raw[$offset..($raw.Count - 1)] $expected
    exit 23
}

. "$PSScriptRoot/wsl.ps1"
$kit = '\\wsl.localhost\Dev Box\home\me\Kit A'
$cwd = '\\wsl$\Dev Box\home\me\Work Ω\'
$start = New-DjinnWslStartInfo $kit $cwd $words
Assert-DjinnWords $start.ArgumentList $expected
if ($start.UseShellExecute -or $start.RedirectStandardInput -or
    $start.RedirectStandardOutput -or $start.RedirectStandardError) {
    throw 'Expected direct execution with inherited streams.'
}
if ($IsWindows -and $start.FileName -cne ([Environment]::SystemDirectory + '\wsl.exe')) {
    throw 'Expected the system WSL executable.'
}

# Launch a real child in place of wsl.exe. Keep the complete constructed argv.
$start.FileName = Join-Path $PSHOME $(if ($IsWindows) { 'pwsh.exe' } else { 'pwsh' })
$start.WorkingDirectory = $PSScriptRoot
$prefix = @('-NoLogo', '-NoProfile', '-NonInteractive', '-File', $PSCommandPath, '--fixture-argv')
for ($i = 0; $i -lt $prefix.Count; $i++) {
    $start.ArgumentList.Insert($i, $prefix[$i])
}
if ((Invoke-DjinnWslProcess $start) -ne 23) { throw 'The child process failed or its exit code changed.' }

$setup = New-DjinnWslStartInfo $kit '\\wsl.localhost\Dev Box' @('setup', '--without-forge')
Assert-DjinnWords $setup.ArgumentList @('--distribution', 'Dev Box', '--cd', '/',
                                        '--exec', '/home/me/Kit A/setup.sh', '--without-forge')
$bare = New-DjinnWslStartInfo $kit $cwd @()
Assert-DjinnWords $bare.ArgumentList $expected[0..5]

foreach ($bad in @('C:\work', '/work', '\\server\share\path', '\\wsl$\Other\work',
                    '\\wsl$\Dev Box\..\work', '\\wsl$\Dev Box\path\\file', '\\wsl$\-D\work')) {
    $refused = $false
    try { $null = New-DjinnWslStartInfo $kit $bad @('inspect') } catch { $refused = $true }
    if (-not $refused) { throw 'Accepted an invalid or cross-distribution directory.' }
}
$refused = $false
try { $null = New-DjinnWslStartInfo $kit $cwd @("bad$([char]0)word") } catch { $refused = $true }
if (-not $refused) { throw 'An argument with NUL was accepted.' }
Write-Output 'WSL launcher checks passed, including literal child argv and exit status.'
