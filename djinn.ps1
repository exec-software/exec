# Copyright (C) MMVIII - MMXXVII Execute Software.  All rights reserved.
#Requires -Version 7.3
# Use the kit containing this launcher, retaining the caller's checkout and argv.
$ErrorActionPreference = 'Stop'
if ($args.Count -gt 0 -and $args[0] -ceq '--wsl') {
    $forward = @($args | Select-Object -Skip 1)
    & (Join-Path $PSScriptRoot '.execute/djinn/code/scripts/wsl.ps1') @forward
    exit $LASTEXITCODE
}
if (-not $IsWindows -or -not [Environment]::Is64BitProcess) {
    [Console]::Error.WriteLine('djinn: use x64 PowerShell on Windows or ./djinn on Linux.')
    exit 2
}
$python = Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue |
    Where-Object { $_.Source -notmatch '\\WindowsApps\\' } | Select-Object -First 1
if (-not $python) {
    [Console]::Error.WriteLine('djinn: install 64-bit Python 3.10 or newer on PATH.')
    exit 2
}
$PSNativeCommandArgumentPassing = 'Standard'
$PSNativeCommandUseErrorActionPreference = $false
& $python.Source -I -S -B -X utf8 (Join-Path $PSScriptRoot '.execute/djinn/code/scripts/windows.py') @args
exit $LASTEXITCODE
