#!/bin/bash
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
# Builds the native app.   build.sh          a trial for this Mac, with its own data: ~/Downloads/MedSearch Trial.app
#                          build.sh --app    MedSearch itself, with the user's data and keys: dist/native/MedSearch.app
#                                            and dist/MedSearch-<version>-mac26.dmg
#                          build.sh --iphone a trial, signed and installed on the connected iPhone
#                          build.sh --iphone-app TEAM BUNDLE_ID DEVICE   MedSearch itself for one iPhone or iPad,
#                                            signed by TEAM: ios/build-for-my-iphone.sh runs it
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
B="${MEDSEARCH_NATIVE_BUILD:-$HOME/Library/Caches/medsearch-native-trial}"   # no spaces: Xcode's scripts need that
PY_URL="https://github.com/beeware/Python-Apple-support/releases/download/3.14-b12"
MAC_SHA=c64f6431e336f3f7a830194a2a1aad1129077da51688d9d8807bfb3b52d73138
IOS_SHA=157a6b956f47a12f005ad1e23e3e264536ef06dd35e1366acb48edbaa128e0a3
command -v xcodegen >/dev/null || { echo "xcodegen is needed: brew install xcodegen"; exit 1; }
PY="${PYTHON:-$ROOT/.venv/bin/python3}"; [ -x "$PY" ] || PY=python3
VERSION="$(tr -d '[:space:]' < "$ROOT/VERSION")"
rm -rf "$B/Sources" "$B/Support/app" "$B/Support/Icons.xcassets"; mkdir -p "$B/Support/app" "$B/Support/mac" "$B/Support/ios"
cp -R "$ROOT/native/Sources" "$ROOT/native/project.yml" "$B/"
# In the project too, for a build without these settings, such as a renewal's.
sed -i '' -e "s/CURRENT_PROJECT_VERSION: \"0.0\"/CURRENT_PROJECT_VERSION: \"$VERSION\"/" \
  -e "s/MARKETING_VERSION: \"0.0\"/MARKETING_VERSION: \"$VERSION\"/" "$B/project.yml"
cp "$ROOT/icon.icns" "$ROOT/menubar_icon.png" "$B/Support/"
ICONS="$B/Support/Icons.xcassets"; mkdir -p "$ICONS/AppIcon.appiconset"
echo '{"info":{"author":"xcode","version":1}}' > "$ICONS/Contents.json"
cp "$ROOT/ios/icons/medsearch-1024.png" "$ICONS/AppIcon.appiconset/"
echo '{"images":[{"filename":"medsearch-1024.png","idiom":"universal","platform":"ios","size":"1024x1024"}],"info":{"author":"xcode","version":1}}' \
  > "$ICONS/AppIcon.appiconset/Contents.json"
cp "$ROOT"/{app,cli,runner,llm_inapp,secrets_store,secitem,signins,article_windows,wincred}.py "$ROOT/VERSION" "$ROOT/native/engine/native_engine.py" "$B/Support/app/"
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
# Intel-only launchers the app never runs; the app is for Apple silicon.
find "$B/Support/mac/Python.xcframework" -name "python3*-intel64" -delete
# rubicon-objc: the Keychain, without PyObjC.
[ -d "$B/Support/mac/packages/pypdf" ] || { rm -rf "$B/Support/mac/packages"; "$PY" -m pip install -q --target "$B/Support/mac/packages" --only-binary=:all: \
  --python-version 3.14 --platform macosx_11_0_arm64 "flask>=3.0" certifi rubicon-objc "pypdf>=5"; }
# The iPhone's Python and packages. A Mac build needs them only named in the project.
case "${1:-}" in
  --iphone|--iphone-app)
    if [ ! -d "$B/Support/ios/Python.xcframework/ios-arm64" ]; then
      rm -rf "$B/Support/ios/Python.xcframework"
      curl -fsSL -o "$B/ios.tar.gz" "$PY_URL/Python-3.14-iOS-support.b12.tar.gz"
      echo "$IOS_SHA  $B/ios.tar.gz" | shasum -a 256 -c - >/dev/null || { echo "The Python download doesn't match its checksum."; exit 1; }
      tar xzf "$B/ios.tar.gz" -C "$B/Support/ios"
    fi
    [ -d "$B/Support/ios/packages/rubicon" ] || { rm -rf "$B/Support/ios/packages"; "$PY" -m pip install -q --target "$B/Support/ios/packages" --only-binary=:all: \
      --python-version 3.14 --platform ios_13_0_arm64_iphoneos "flask>=3.0" certifi rubicon-objc; }
    # The built-in model: iOS starts no programs, so it runs inside the app.
    command -v cmake >/dev/null || { echo "cmake is needed: brew install cmake"; exit 1; }
    "$ROOT/native/llm/build.sh" ios "$B/llm" >/dev/null
    rm -rf "$B/Support/ios/MedSearchLLM.framework"; cp -R "$B/llm/MedSearchLLM.framework" "$B/Support/ios/" ;;
  *) mkdir -p "$B/Support/ios/Python.xcframework" "$B/Support/ios/MedSearchLLM.framework" ;;
esac
cd "$B"; xcodegen generate --quiet
TRIAL=(PRODUCT_NAME="MedSearch Trial" MEDSEARCH_DATA_HOME=MedSearchNativeTrial)
build() { xcodebuild -project MedSearch.xcodeproj -configuration Release -derivedDataPath "$B/dd" \
    MARKETING_VERSION="$VERSION" CURRENT_PROJECT_VERSION="$VERSION" "$@" build > "$B/build.log" 2>&1 \
  || { grep -E "error:" "$B/build.log" | sort -u | head; echo "The build failed. Log: $B/build.log"; exit 1; }; }
if [ "${1:-}" = "--iphone" ]; then
  TEAM="$(defaults export com.apple.dt.Xcode - | /usr/bin/python3 -I -c '
import plistlib,sys
d=plistlib.loads(sys.stdin.buffer.read()); t=[x["teamID"] for v in (d.get("IDEProvisioningTeamByIdentifier") or d.get("IDEProvisioningTeams") or {}).values() for x in v]
print(t[0] if t else "")')"
  [ -n "$TEAM" ] || { echo "Sign in to Xcode with your Apple ID first (Xcode > Settings > Accounts)."; exit 1; }
  build -scheme MedSearch-iOS -destination generic/platform=iOS -allowProvisioningUpdates DEVELOPMENT_TEAM="$TEAM" "${TRIAL[@]}" \
    PRODUCT_BUNDLE_IDENTIFIER="com.halbarad.medsearch.trial.$(printf '%s' "$TEAM" | tr '[:upper:]' '[:lower:]')"
  xcrun devicectl list devices --json-output "$B/devices.json" >/dev/null
  DEVICE="$(/usr/bin/python3 -I -c 'import json,sys
for d in json.load(open(sys.argv[1]))["result"]["devices"]:
    if d.get("hardwareProperties",{}).get("platform")=="iOS" and d.get("connectionProperties",{}).get("pairingState")=="paired": print(d["identifier"]); break' "$B/devices.json")"
  [ -n "$DEVICE" ] || { echo "No paired iPhone found. Connect it, unlock it and try again."; exit 1; }
  xcrun devicectl device install app --device "$DEVICE" "$B/dd/Build/Products/Release-iphoneos/MedSearch Trial.app" >/dev/null
  echo "Installed MedSearch Trial on the iPhone."
elif [ "${1:-}" = "--iphone-app" ]; then
  TEAM="${2:?team}"; BUNDLE="${3:?bundle id}"; DEVICE="${4:?device}"
  rm -rf "$B/dd/Build/Products/Release-iphoneos/MedSearch.app"
  build -scheme MedSearch-iOS -destination "id=$DEVICE" -allowProvisioningUpdates -allowProvisioningDeviceRegistration \
    DEVELOPMENT_TEAM="$TEAM" CODE_SIGN_STYLE=Automatic PRODUCT_BUNDLE_IDENTIFIER="$BUNDLE"
  echo "Built: $B/dd/Build/Products/Release-iphoneos/MedSearch.app"
elif [ "${1:-}" = "--app" ]; then
  build -scheme MedSearch-macOS
  rm -rf "$ROOT/dist/native"; mkdir -p "$ROOT/dist/native"
  ditto "$B/dd/Build/Products/Release/MedSearch.app" "$ROOT/dist/native/MedSearch.app"
  # MEDSEARCH_TEAM=<team id> signs it for the keys in iCloud Keychain, as packaging/build-mac.sh does.
  [ -z "${MEDSEARCH_TEAM:-}" ] || "$ROOT/packaging/sign-mac.sh" "$ROOT/dist/native/MedSearch.app"
  # Beside the web-page app's MedSearch-<version>-mac.dmg in a Release.
  STAGE="$(mktemp -d)"; trap 'rm -rf "$STAGE"' EXIT
  ditto "$ROOT/dist/native/MedSearch.app" "$STAGE/MedSearch.app"
  ln -s /Applications "$STAGE/Applications"
  DMG="$ROOT/dist/MedSearch-$VERSION-mac26.dmg"; rm -f "$DMG"
  hdiutil create -volname "MedSearch" -srcfolder "$STAGE" -format UDZO -ov "$DMG" >/dev/null
  echo "Built: $ROOT/dist/native/MedSearch.app and $DMG"
else
  build -scheme MedSearch-macOS "${TRIAL[@]}" PRODUCT_BUNDLE_IDENTIFIER=com.halbarad.medsearch.trial.mac
  rm -rf "$HOME/Downloads/MedSearch Trial.app"
  ditto "$B/dd/Build/Products/Release/MedSearch Trial.app" "$HOME/Downloads/MedSearch Trial.app"
  echo "Built: $HOME/Downloads/MedSearch Trial.app"
fi
