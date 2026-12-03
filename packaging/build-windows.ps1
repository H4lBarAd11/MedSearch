# MedSearch — build MedSearch.exe and the Windows installer (Setup).
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
#
#   powershell -ExecutionPolicy Bypass -File packaging\build-windows.ps1
#
# Needs requirements.txt, PyInstaller and Inno Setup 6; -Python names the Python (default: python).
# Writes dist\MedSearch and dist\MedSearch-<version>-Setup.exe, or -Setup-arm64.exe with ARM64 Python.
param([string]$Python = "python")
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

& $Python -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\MedSearch.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed ($LASTEXITCODE)" }

$Iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
foreach ($Candidate in @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
                         "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
                         "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe")) {
  if (-not $Iscc -and (Test-Path $Candidate)) { $Iscc = $Candidate }
}
if (-not $Iscc) { throw "Inno Setup 6 (ISCC.exe) was not found" }

# The installer follows the Python's architecture.
$Arch = (& $Python -c "import platform; print('arm64' if platform.machine().upper() in ('ARM64', 'AARCH64') else 'x64')").Trim()
& $Iscc /Q "/DArch=$Arch" packaging\MedSearch.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed ($LASTEXITCODE)" }

$Version = (Get-Content VERSION -Raw).Trim()
$Suffix = if ($Arch -eq "arm64") { "-arm64" } else { "" }
Write-Host "Built dist\MedSearch-$Version-Setup$Suffix.exe ($Arch)"
