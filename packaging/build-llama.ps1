# MedSearch — build the model runner (llama.cpp's server) for the Windows app.
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
#
#   powershell -ExecutionPolicy Bypass -File packaging\build-llama.ps1 -Arch x64
#
# Needs git, cmake and Visual Studio's C++ tools (with Clang for -Arch arm64). Writes
# build\llama\llama-server.exe and its licence, built without any way to download,
# reach a website or use tools.
param([ValidateSet("x64", "arm64")][string]$Arch = "x64")
$ErrorActionPreference = "Stop"

$Tag = "v1.1.0"
$Commit = "171527522610996f5f0acf12334e185156ca8f44"
$Root = Split-Path -Parent $PSScriptRoot
$Src = Join-Path $Root "build\llama-src"
$Out = Join-Path $Root "build\llama"

if (-not (Test-Path "$Src\.git") -or (git -C $Src rev-parse HEAD) -ne $Commit) {
  if (Test-Path $Src) { Remove-Item -Recurse -Force $Src }
  git clone --quiet --depth 1 --branch $Tag https://github.com/ggml-org/llama.cpp.git $Src
  if ($LASTEXITCODE -ne 0) { throw "git clone failed" }
}
if ((git -C $Src rev-parse HEAD) -ne $Commit) { throw "llama.cpp $Tag is not the commit expected" }

$Platform = if ($Arch -eq "arm64") { @("-A", "ARM64", "-T", "ClangCL") } else { @("-A", "x64") }
cmake -S $Src -B "$Src\build" @Platform `
  -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF -DLLAMA_OPENSSL=OFF -DLLAMA_SUBPROCESS=OFF `
  -DLLAMA_CONNECT=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF `
  -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF `
  -DLLAMA_BUILD_TOOLS=ON -DLLAMA_BUILD_SERVER=ON
if ($LASTEXITCODE -ne 0) { throw "cmake could not set up the build ($LASTEXITCODE)" }
cmake --build "$Src\build" --config Release --target llama-server -j $env:NUMBER_OF_PROCESSORS
if ($LASTEXITCODE -ne 0) { throw "The model runner did not build ($LASTEXITCODE)" }

New-Item -ItemType Directory -Force $Out | Out-Null
Copy-Item "$Src\build\bin\Release\llama-server.exe" "$Out\llama-server.exe"
Copy-Item "$Src\LICENSE" "$Out\LICENSE"
Write-Host "Built $Out\llama-server.exe"
