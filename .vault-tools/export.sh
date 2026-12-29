#!/usr/bin/env bash
# One-click verified backup: canonical Markdown vault + Git history + SHA-256 checksum.
#
# Usage:
#   .vault-tools/export.sh
#   .vault-tools/export.sh --out /path/to/backup.tar.gz

set -euo pipefail

OUT_PATH=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --out)
      OUT_PATH="${2:?--out requires a path}"
      shift 2
      ;;
    -h|--help)
      sed -n '2,7p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "error: unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PARENT="$(dirname "$ROOT")"
NAME="$(basename "$ROOT")"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="${OUT_PATH:-$PARENT/${NAME}-export-${STAMP}.tar.gz}"

mkdir -p "$(dirname "$OUT")"

tar -czf "$OUT" \
  --exclude='.vault-index.json' \
  --exclude='.vault-state' \
  --exclude='__pycache__' \
  --exclude='*.pyc' \
  --exclude='.DS_Store' \
  --exclude='dist' \
  -C "$PARENT" "$NAME"

# Verify archive readability
tar -tzf "$OUT" >/dev/null

# Write companion SHA-256 checksum
if command -v shasum >/dev/null 2>&1; then
  shasum -a 256 "$OUT" > "${OUT}.sha256"
elif command -v sha256sum >/dev/null 2>&1; then
  sha256sum "$OUT" > "${OUT}.sha256"
fi

echo "$OUT"
