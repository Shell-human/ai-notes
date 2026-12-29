#!/bin/bash
# One-click full export: vault + git history, for backup/migration
set -e
root="$(cd "$(dirname "$0")/.." && pwd)"
out="$(dirname "$root")/$(basename "$root")-export-$(date +%Y%m%d).tar.gz"
tar -czf "$out" --exclude=.vault-index.json -C "$(dirname "$root")" "$(basename "$root")"
echo "$out"
