#!/usr/bin/env python3
"""Full test runner + backward-compatible CLI smoke tests for AI Notes."""

from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest


TESTS_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parents[1]


class TestCLISmoke(unittest.TestCase):
    """End-to-end CLI smoke tests against an isolated temp copy of the vault."""

    def _run(self, cmd: list[str], cwd: pathlib.Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)

    def test_cli_validate_manifest_and_workflows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = pathlib.Path(tmp_str)
            shutil.copytree(
                REPO_ROOT,
                tmp,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns(".git", ".vault-index.json", ".vault-state", "__pycache__", "dist"),
            )

            # Default vault passes strict validation
            r = self._run([sys.executable, ".vault-tools/vault.py", "validate", "--strict"], tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("validate OK", r.stdout)

            # Broken link fails validation
            broken = tmp / "10-notes" / "broken-link.md"
            broken.write_text("---\ntitle: broken-link\ntags: [test]\n---\n[[missing-note]]\n", encoding="utf-8")
            r = self._run([sys.executable, ".vault-tools/vault.py", "validate"], tmp)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("broken link", r.stdout)
            broken.unlink()

            # Duplicate title fails validation
            dup1 = tmp / "10-notes" / "dup-one.md"
            dup2 = tmp / "10-notes" / "dup-two.md"
            dup1.write_text("---\ntitle: Shared Title\ntags: []\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\nfirst\n", encoding="utf-8")
            dup2.write_text("---\ntitle: Shared Title\ntags: []\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\nsecond\n", encoding="utf-8")
            r = self._run([sys.executable, ".vault-tools/vault.py", "validate"], tmp)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("duplicate", r.stdout)
            dup1.unlink()
            dup2.unlink()

            # Manifest command creates .vault-manifest.json and excludes system docs
            r = self._run([sys.executable, ".vault-tools/vault.py", "manifest"], tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            manifest_text = (tmp / ".vault-manifest.json").read_text(encoding="utf-8")
            self.assertNotIn("INDEX.md", manifest_text)
            self.assertNotIn("ARCHITECTURE.md", manifest_text)

            # Create + archive + stats + search + graph + sync + build-web CLI commands
            r = self._run(
                [sys.executable, ".vault-tools/vault.py", "new", "Design System", "--tags", "hig,design", "--body", "Core principles."],
                tmp,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

            r = self._run(
                [sys.executable, ".vault-tools/vault.py", "archive", "00-inbox/Design-System.md", "--to", "10-notes"],
                tmp,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue((tmp / "10-notes" / "Design-System.md").is_file())

            # Sync CLI command returns JSON summary
            r = self._run([sys.executable, ".vault-tools/vault.py", "--json", "sync"], tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('"conflicts": 0', r.stdout)

            r = self._run([sys.executable, ".vault-tools/vault.py", "--json", "search", "Design System"], tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("Design System", r.stdout)

            # Rename CLI propagates wikilinks across vault
            r = self._run(
                [sys.executable, ".vault-tools/vault.py", "new", "Referencing Note", "--folder", "10-notes", "--body", "See [[Design System]]."],
                tmp,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r = self._run(
                [sys.executable, ".vault-tools/vault.py", "--json", "rename", "10-notes/Design-System.md", "Apple Design System"],
                tmp,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("[[Apple Design System]]", (tmp / "10-notes" / "Referencing-Note.md").read_text(encoding="utf-8"))

            # Trash CLI workflow: soft-delete -> list --json -> restore -> soft-delete -> purge --all
            r = self._run([sys.executable, ".vault-tools/vault.py", "--json", "trash", "delete", "10-notes/Design-System.md"], tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertFalse((tmp / "10-notes" / "Design-System.md").exists())

            r = self._run([sys.executable, ".vault-tools/vault.py", "--json", "trash", "list"], tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("Apple Design System", r.stdout)

            r = self._run([sys.executable, ".vault-tools/vault.py", "--json", "trash", "restore", "10-notes/Design-System.md"], tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue((tmp / "10-notes" / "Design-System.md").is_file())

            r = self._run([sys.executable, ".vault-tools/vault.py", "trash", "delete", "10-notes/Design-System.md"], tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r = self._run([sys.executable, ".vault-tools/vault.py", "--json", "trash", "purge", "--all"], tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

            r = self._run([sys.executable, ".vault-tools/vault.py", "build-web", "--out", "dist/index.html"], tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue((tmp / "dist" / "index.html").is_file())

            # Shell pipeline syntax verification
            if shutil.which("bash"):
                r = self._run(["bash", "-n", ".vault-tools/commit.sh", ".vault-tools/export.sh"], tmp)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


def main() -> int:
    loader = unittest.TestLoader()
    suite = loader.discover(start_dir=str(TESTS_DIR), pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
