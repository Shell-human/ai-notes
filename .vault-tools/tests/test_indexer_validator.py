"""Unit tests for incremental indexing and strict/default vault validation."""

from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

TOOLS_DIR = pathlib.Path(__file__).resolve().parent.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from ai_notes.config import VaultConfig
from ai_notes.indexer import build_index
from ai_notes.validator import validate_vault


def _write(root: pathlib.Path, rel: str, content: str) -> pathlib.Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


class TestIndexerAndValidator(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        # System docs remain on disk but must NEVER appear in user index/tags/graph
        _write(
            self.root,
            "INDEX.md",
            "---\ntitle: Index\ntags: [system-hidden]\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\n\n# Index\n- [[Alpha]]\n",
        )
        _write(
            self.root,
            "ARCHITECTURE.md",
            "---\ntitle: Architecture\ntags: [system-hidden]\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\n\n# Architecture\n",
        )
        _write(
            self.root,
            "10-notes/home.md",
            "---\ntitle: Home\ntags: [index]\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\n\n# Home\n- [[Alpha]]\n",
        )
        _write(
            self.root,
            "10-notes/alpha.md",
            "---\ntitle: Alpha\naliases: [A1]\ntags: [core]\ncreated: 2026-01-01\nupdated: 2026-01-02\n---\n\n# Alpha\nSee [[Home]].\n",
        )
        self.cfg = VaultConfig.from_root(self.root)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_incremental_index_cache_and_backlinks(self) -> None:
        first = build_index(self.cfg, write=True)
        indexed_paths = {n.path for n in first.notes}
        self.assertNotIn("INDEX.md", indexed_paths)
        self.assertNotIn("ARCHITECTURE.md", indexed_paths)
        self.assertNotIn("system-hidden", first.tags)
        self.assertEqual(first.changed_count, 2)
        self.assertEqual(len(first.edges), 2)
        self.assertEqual(first.backlinks["Alpha"], ("Home",))
        self.assertEqual(first.backlinks["Home"], ("Alpha",))

        second = build_index(self.cfg, write=True)
        self.assertEqual(second.changed_count, 0)

        # Modify one note and verify only 1 note re-parses
        _write(
            self.root,
            "10-notes/beta.md",
            "---\ntitle: Beta\ntags: [extra]\ncreated: 2026-01-03\nupdated: 2026-01-03\n---\n\nLinks via alias [[A1]].\n",
        )
        third = build_index(self.cfg, write=True)
        self.assertEqual(third.changed_count, 1)
        self.assertEqual(len(third.broken_links), 0)
        self.assertIn("Beta", third.backlinks["Alpha"])

    def test_validator_detects_errors_and_strict_warnings(self) -> None:
        report, _ = validate_vault(self.cfg, strict=True)
        self.assertTrue(report.ok, report.issues)
        self.assertEqual(len(report.warnings), 0)

        # Broken link
        p_broken = _write(
            self.root,
            "10-notes/broken.md",
            "---\ntitle: Broken\ntags: [test]\n---\n[[DoesNotExist]]\n",
        )
        rep, _ = validate_vault(self.cfg, strict=False)
        self.assertFalse(rep.ok)
        codes = {i.code for i in rep.errors}
        warn_codes = {i.code for i in rep.warnings}
        self.assertIn("BROKEN_LINK", codes)
        self.assertIn("MISSING_FRONTMATTER_FIELD", warn_codes)

        # Strict promotes missing created/updated to errors
        rep_strict, _ = validate_vault(self.cfg, strict=True)
        self.assertIn("MISSING_FRONTMATTER_FIELD", {i.code for i in rep_strict.errors})
        p_broken.unlink()

        # Duplicate title + invalid date + missing frontmatter
        _write(self.root, "10-notes/dup.md", "---\ntitle: Alpha\ntags: []\ncreated: 2026-99-99\nupdated: 2026-01-01\n---\nBody\n")
        _write(self.root, "10-notes/nofm.md", "# No frontmatter\n")
        rep2, _ = validate_vault(self.cfg, strict=False)
        err_codes = {i.code for i in rep2.errors}
        self.assertIn("DUPLICATE_TITLE", err_codes)
        self.assertIn("INVALID_DATE", err_codes)
        self.assertIn("MISSING_FRONTMATTER", err_codes)


if __name__ == "__main__":
    unittest.main()
