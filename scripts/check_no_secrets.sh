#!/bin/sh
# Fails if the event's test card, the sample store password, or an xAI key prefix
# appears anywhere in the tracked files. Secrets belong in 1Password only.
cd "$(dirname "$0")/.." || exit 1
pattern='4242|m38rmF|xai-'
if git ls-files -z | xargs -0 grep -nE "$pattern" -- 2>/dev/null | grep -v '^scripts/check_no_secrets.sh:'; then
  echo "Secret-looking values found above. Move them into 1Password." >&2
  exit 1
fi
echo "No secret values in the repository."
