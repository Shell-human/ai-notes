#!/bin/bash
# Engineering commit pipeline (git hooks don't run in this environment):
# validate -> rebuild index -> manifest -> git commit
set -e
cd "$(dirname "$0")/.."
python3 .vault-tools/vault.py validate
python3 .vault-tools/vault.py manifest
git add -A
git commit -m "${1:-vault update $(date +%Y-%m-%d)}"
