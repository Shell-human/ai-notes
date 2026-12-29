#!/usr/bin/env python3
"""AI Notes vault CLI entrypoint.

Backward-compatible wrapper invoking the modular ai_notes package:
  python3 .vault-tools/vault.py build
  python3 .vault-tools/vault.py validate
  python3 .vault-tools/vault.py manifest
  python3 .vault-tools/vault.py serve
"""

from __future__ import annotations

import pathlib
import sys

TOOLS_DIR = pathlib.Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from ai_notes.cli import main


if __name__ == "__main__":
    sys.exit(main())
