#!/bin/bash
# MedSearch — build MedSearch.app and the macOS installer (.dmg).
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
#
# Needs requirements.txt and PyInstaller; PYTHON names the Python (default: python3).
# Writes dist/MedSearch.app and dist/MedSearch-<version>-mac.dmg.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PYTHON:-python3}"
VERSION="$(tr -d '[:space:]' < "$ROOT/VERSION")"
cd "$ROOT"

"$PY" -m PyInstaller --noconfirm --clean --distpath dist --workpath build \
  packaging/MedSearch.spec

# MEDSEARCH_TEAM=<team id> signs for iCloud Keychain; the public build is unsigned.
if [ -n "${MEDSEARCH_TEAM:-}" ]; then
  packaging/sign-mac.sh dist/MedSearch.app
fi

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
ditto dist/MedSearch.app "$STAGE/MedSearch.app"
ln -s /Applications "$STAGE/Applications"

DMG="dist/MedSearch-$VERSION-mac.dmg"
rm -f "$DMG"
hdiutil create -volname "MedSearch" -srcfolder "$STAGE" -format UDZO -ov "$DMG" >/dev/null
echo "Built $DMG"
