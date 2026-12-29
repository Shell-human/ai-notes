#!/usr/bin/env bash
# Engineering commit pipeline:
#   validate -> check conflicts -> rebuild index -> update manifest -> git commit
#
# Usage:
#   .vault-tools/commit.sh "my change"
#   .vault-tools/commit.sh --strict --push "my change"
#   .vault-tools/commit.sh --dry-run "preview"

set -euo pipefail

STRICT_FLAG=""
DRY_RUN=0
DO_PUSH=0
MESSAGE=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --strict)
      STRICT_FLAG="--strict"
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --push)
      DO_PUSH=1
      shift
      ;;
    -h|--help)
      sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      if [[ -z "$MESSAGE" ]]; then
        MESSAGE="$1"
      else
        MESSAGE="$MESSAGE $1"
      fi
      shift
      ;;
  esac
done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "==> Validating vault..."
# shellcheck disable=SC2086
python3 .vault-tools/vault.py validate $STRICT_FLAG

echo "==> Checking unresolved three-way merge conflicts..."
if ! python3 .vault-tools/vault.py conflicts; then
  echo "error: resolve active conflicts before committing (see: vault.py conflicts)" >&2
  exit 1
fi

echo "==> Refreshing three-way merge manifest..."
python3 .vault-tools/vault.py manifest

COMMIT_MSG="${MESSAGE:-vault update $(date +%Y-%m-%d)}"

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "==> Dry run complete. Would commit with message: $COMMIT_MSG"
  git status -sb
  exit 0
fi

git add -A
if git diff --cached --quiet; then
  echo "==> Working tree clean; nothing to commit."
  exit 0
fi

git commit -m "$COMMIT_MSG"

if [[ "$DO_PUSH" -eq 1 ]]; then
  echo "==> Pushing to origin..."
  git push
fi
