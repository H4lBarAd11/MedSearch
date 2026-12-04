#!/bin/bash
# MedSearch — the built-in model as a library, from the llama.cpp packaging/build-llama.sh pins.
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
#   build.sh ios OUT   OUT/MedSearchLLM.framework, for iPhone and iPad (iOS 26)
#   build.sh mac OUT   OUT/libmedsearch_llm.dylib, for the tests on this Mac
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
KIND="${1:?ios or mac}"; OUT="${2:?output folder}"
TAG="$(sed -n 's/^TAG=//p' "$ROOT/packaging/build-llama.sh")"
COMMIT="$(sed -n 's/^COMMIT=//p' "$ROOT/packaging/build-llama.sh")"
SRC="$OUT/llama-src"

if [ ! -d "$SRC/.git" ] || [ "$(git -C "$SRC" rev-parse HEAD)" != "$COMMIT" ]; then
  rm -rf "$SRC"
  git -c advice.detachedHead=false clone --quiet --depth 1 --branch "$TAG" https://github.com/ggml-org/llama.cpp.git "$SRC"
fi
[ "$(git -C "$SRC" rev-parse HEAD)" = "$COMMIT" ] || { echo "llama.cpp $TAG is not the commit expected."; exit 1; }

case "$KIND" in
  ios) PLATFORM=(-DCMAKE_SYSTEM_NAME=iOS -DCMAKE_OSX_SYSROOT=iphoneos -DCMAKE_OSX_DEPLOYMENT_TARGET=26.0) ;;
  mac) PLATFORM=(-DCMAKE_OSX_DEPLOYMENT_TARGET=26.0) ;;
  *) echo "ios or mac"; exit 1 ;;
esac
cmake -S "$HERE" -B "$OUT/build-$KIND" -DCMAKE_BUILD_TYPE=Release -DLLAMA_SRC="$SRC" \
  -DCMAKE_OSX_ARCHITECTURES=arm64 "${PLATFORM[@]}" >/dev/null
cmake --build "$OUT/build-$KIND" --config Release -j "$(sysctl -n hw.ncpu)" --target medsearch_llm >/dev/null
LIB="$OUT/build-$KIND/libmedsearch_llm.dylib"

if [ "$KIND" = mac ]; then
  cp "$LIB" "$OUT/libmedsearch_llm.dylib"
  echo "Built $OUT/libmedsearch_llm.dylib"
  exit 0
fi
# A framework: iOS loads code from apps only in one.
FW="$OUT/MedSearchLLM.framework"
rm -rf "$FW"; mkdir -p "$FW"
cp "$LIB" "$FW/MedSearchLLM"
install_name_tool -id @rpath/MedSearchLLM.framework/MedSearchLLM "$FW/MedSearchLLM"
cp "$SRC/LICENSE" "$FW/LICENSE-llama.cpp"
cat > "$FW/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleExecutable</key><string>MedSearchLLM</string>
  <key>CFBundleIdentifier</key><string>com.halbarad.medsearch.llm</string>
  <key>CFBundleName</key><string>MedSearchLLM</string>
  <key>CFBundlePackageType</key><string>FMWK</string>
  <key>CFBundleShortVersionString</key><string>${TAG#v}</string>
  <key>CFBundleVersion</key><string>${TAG#v}</string>
  <key>CFBundleSupportedPlatforms</key><array><string>iPhoneOS</string></array>
  <key>MinimumOSVersion</key><string>26.0</string>
</dict>
</plist>
EOF
echo "Built $FW"
