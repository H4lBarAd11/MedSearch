#!/bin/bash
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
# Builds the native trial.   build.sh          this Mac: ~/Downloads/MedSearch Trial.app
#                            build.sh --iphone  builds, signs and installs on the connected iPhone
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
B="$HOME/Library/Caches/medsearch-native-trial"          # no spaces: Xcode's scripts need that
PY_URL="https://github.com/beeware/Python-Apple-support/releases/download/3.14-b12"
MAC_SHA=c64f6431e336f3f7a830194a2a1aad1129077da51688d9d8807bfb3b52d73138
XC="$ROOT/ios/build/medsearch/ios/xcode"
command -v xcodegen >/dev/null || { echo "xcodegen is needed: brew install xcodegen"; exit 1; }
PY="$ROOT/.venv/bin/python3"; [ -x "$PY" ] || PY=python3
rm -rf "$B/Sources" "$B/Support/app"; mkdir -p "$B/Support/app" "$B/Support/mac" "$B/Support/ios"
cp -R "$ROOT/native/Sources" "$ROOT/native/project.yml" "$B/"
cp "$ROOT"/{app,runner,secrets_store,secitem,signins,article_windows,wincred}.py "$ROOT/VERSION" "$ROOT/native/engine/native_engine.py" "$B/Support/app/"
cp -R "$ROOT/static" "$ROOT/templates" "$B/Support/app/"
# The model runner, Mac only: packaging/build-llama.sh makes it.
rm -rf "$B/Support/llama"; mkdir -p "$B/Support/llama"
[ -x "$ROOT/build/llama/llama-server" ] && cp "$ROOT/build/llama/llama-server" "$ROOT/build/llama/LICENSE" "$B/Support/llama/" \
  || echo "No model runner: the built-in model won't be offered. Run packaging/build-llama.sh to make it."
if [ ! -d "$B/Support/mac/Python.xcframework" ]; then
  curl -fsSL -o "$B/mac.tar.gz" "$PY_URL/Python-3.14-macOS-support.b12.tar.gz"
  echo "$MAC_SHA  $B/mac.tar.gz" | shasum -a 256 -c - >/dev/null || { echo "The Python download doesn't match its checksum."; exit 1; }
  tar xzf "$B/mac.tar.gz" -C "$B/Support/mac"
fi
[ -d "$B/Support/mac/packages" ] || "$PY" -m pip install -q --target "$B/Support/mac/packages" --only-binary=:all: \
  --python-version 3.14 --platform macosx_11_0_arm64 "flask>=3.0" certifi
# The project names both platforms' Python, so the iPhone's must be there for a Mac build too.
[ -d "$XC/Support/Python.xcframework" ] || { echo "Build the current iPhone app once first (ios/build-for-my-iphone.sh): the trial reuses its Python."; exit 1; }
rm -rf "$B/Support/ios"; mkdir -p "$B/Support/ios/packages"; cp -R "$XC/Support/Python.xcframework" "$B/Support/ios/"
for p in blinker certifi click flask itsdangerous jinja2 markupsafe werkzeug; do cp -R "$XC/MedSearch/app_packages.iphoneos/$p" "$B/Support/ios/packages/"; done
cd "$B"; xcodegen generate --quiet
build() { xcodebuild -project MedSearchTrial.xcodeproj -configuration Release -derivedDataPath "$B/dd" "$@" build > "$B/build.log" 2>&1 \
  || { grep -E "error:" "$B/build.log" | sort -u | head; echo "The build failed. Log: $B/build.log"; exit 1; }; }
if [ "${1:-}" = "--iphone" ]; then
  TEAM="$(defaults export com.apple.dt.Xcode - | /usr/bin/python3 -I -c '
import plistlib,sys
d=plistlib.loads(sys.stdin.buffer.read()); t=[x["teamID"] for v in (d.get("IDEProvisioningTeamByIdentifier") or d.get("IDEProvisioningTeams") or {}).values() for x in v]
print(t[0] if t else "")')"
  [ -n "$TEAM" ] || { echo "Sign in to Xcode with your Apple ID first (Xcode > Settings > Accounts)."; exit 1; }
  build -scheme MedSearchTrial-iOS -destination generic/platform=iOS -allowProvisioningUpdates DEVELOPMENT_TEAM="$TEAM" \
    PRODUCT_BUNDLE_IDENTIFIER="com.halbarad.medsearch.trial.$(printf '%s' "$TEAM" | tr '[:upper:]' '[:lower:]')"
  xcrun devicectl list devices --json-output "$B/devices.json" >/dev/null
  DEVICE="$(/usr/bin/python3 -I -c 'import json,sys
for d in json.load(open(sys.argv[1]))["result"]["devices"]:
    if d.get("hardwareProperties",{}).get("platform")=="iOS" and d.get("connectionProperties",{}).get("pairingState")=="paired": print(d["identifier"]); break' "$B/devices.json")"
  [ -n "$DEVICE" ] || { echo "No paired iPhone found. Connect it, unlock it and try again."; exit 1; }
  xcrun devicectl device install app --device "$DEVICE" "$B/dd/Build/Products/Release-iphoneos/MedSearch Trial.app" >/dev/null
  echo "Installed MedSearch Trial on the iPhone."
else
  build -scheme MedSearchTrial-macOS
  rm -rf "$HOME/Downloads/MedSearch Trial.app"
  ditto "$B/dd/Build/Products/Release/MedSearch Trial.app" "$HOME/Downloads/MedSearch Trial.app"
  echo "Built: $HOME/Downloads/MedSearch Trial.app"
fi
