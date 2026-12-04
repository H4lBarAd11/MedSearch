#!/bin/bash
# MedSearch — build the model runner (llama.cpp's server) for the Mac app.
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
#
# Needs git, cmake and Xcode's command-line tools. Writes build/llama/llama-server and its licence:
# one program for Intel and Apple silicon, from macOS 12, built without any way to download,
# reach a website or use tools.
set -euo pipefail

TAG=v1.1.0
COMMIT=171527522610996f5f0acf12334e185156ca8f44
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$ROOT/build/llama-src"
OUT="$ROOT/build/llama"

if [ ! -d "$SRC/.git" ] || [ "$(git -C "$SRC" rev-parse HEAD)" != "$COMMIT" ]; then
  rm -rf "$SRC"
  git clone --quiet --depth 1 --branch "$TAG" https://github.com/ggml-org/llama.cpp.git "$SRC"
fi
[ "$(git -C "$SRC" rev-parse HEAD)" = "$COMMIT" ] || { echo "llama.cpp $TAG is not the commit expected."; exit 1; }

cmake -S "$SRC" -B "$SRC/build" -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_OSX_ARCHITECTURES="arm64;x86_64" -DCMAKE_OSX_DEPLOYMENT_TARGET=12.0 \
  -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF \
  -DLLAMA_OPENSSL=OFF -DLLAMA_SUBPROCESS=OFF -DLLAMA_CONNECT=OFF \
  -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF \
  -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF \
  -DLLAMA_BUILD_TOOLS=ON -DLLAMA_BUILD_SERVER=ON >/dev/null
cmake --build "$SRC/build" --config Release -j "$(sysctl -n hw.ncpu)" --target llama-server >/dev/null

mkdir -p "$OUT"
cp "$SRC/build/bin/llama-server" "$OUT/llama-server"
cp "$SRC/LICENSE" "$OUT/LICENSE"
echo "Built $OUT/llama-server"
