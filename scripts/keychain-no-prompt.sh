#!/bin/bash
# MedSearch — stop the Keychain asking for your password on every read.
#
#     bash scripts/keychain-no-prompt.sh
#
# Lets Apple's tools read MedSearch's items, and no others, with no password each time (partition list).
# Run again after entering a new key. The password is read without echo and goes only to /usr/bin/security.
set -u

SERVICE="MedSearch"
ACCOUNTS=(anthropic_api_key openrouter_api_key pubmed_api_key scopus_api_key scopus_insttoken wos_api_key
          ieee_api_key semantic_scholar_api_key openalex_api_key core_api_key google_books_api_key
          zotero_api_key)

if [ "$(uname)" != "Darwin" ]; then
  echo "  This is a macOS script (there is no Keychain elsewhere)."
  exit 1
fi

printf "  Login password for the keychain (not shown): "
read -rs PASSWORD
printf "\n\n"

changed=0 skipped=0 failed=0
for account in "${ACCOUNTS[@]}"; do
  if ! /usr/bin/security find-generic-password -s "$SERVICE" -a "$account" >/dev/null 2>&1; then
    skipped=$((skipped + 1))
    continue
  fi
  if /usr/bin/security set-generic-password-partition-list \
       -S apple-tool:,apple: -s "$SERVICE" -a "$account" -k "$PASSWORD" >/dev/null 2>&1; then
    echo "  ✓ $account"
    changed=$((changed + 1))
  else
    echo "  ✗ $account — not changed (wrong password?)"
    failed=$((failed + 1))
  fi
done
unset PASSWORD

echo ""
echo "  $changed updated, $skipped not stored, $failed failed."
[ "$failed" -eq 0 ] || exit 1
echo "  MedSearch can now read its keys without asking. Run this again after"
echo "  saving a new key in Settings."
