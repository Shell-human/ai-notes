"""Exhaustive three-way merge state-machine and conflict resolution tests."""

from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

TOOLS_DIR = pathlib.Path(__file__).resolve().parent.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from ai_notes.config import VaultConfig
from ai_notes.merge import (
    apply_view_write,
    load_conflicts,
    load_manifest,
    reconcile_vault_with_view,
    resolve_conflict,
    sync_now,
    three_way_compare,
    write_manifest,
)
from ai_notes.models import MergeAction, NoteLifecycle
from ai_notes.storage import hash_text


class TestThreeWayMerge(unittest.TestCase):
    def test_pure_state_matrix(self) -> None:
        # Both absent
        self.assertEqual(
            three_way_compare(path="a.md", base_hash=None, vault_hash=None, view_hash=None).action,
            MergeAction.UNCHANGED,
        )
        self.assertEqual(
            three_way_compare(path="a.md", base_hash="h0", vault_hash=None, view_hash=None).action,
            MergeAction.DELETE_BOTH,
        )
        # Unchanged & converged
        self.assertEqual(
            three_way_compare(path="a.md", base_hash="h0", vault_hash="h0", view_hash="h0").action,
            MergeAction.UNCHANGED,
        )
        self.assertEqual(
            three_way_compare(path="a.md", base_hash="h0", vault_hash="h1", view_hash="h1").action,
            MergeAction.CONVERGED,
        )
        # One-sided edits
        self.assertEqual(
            three_way_compare(path="a.md", base_hash="h0", vault_hash="h0", view_hash="h2", view_content="v2").action,
            MergeAction.TAKE_VIEW,
        )
        self.assertEqual(
            three_way_compare(path="a.md", base_hash="h0", vault_hash="h1", view_hash="h0", vault_content="v1").action,
            MergeAction.TAKE_VAULT,
        )
        # One-sided deletes (other unchanged)
        self.assertEqual(
            three_way_compare(path="a.md", base_hash="h0", vault_hash="h0", view_hash=None).action,
            MergeAction.DELETE_VAULT,
        )
        self.assertEqual(
            three_way_compare(path="a.md", base_hash="h0", vault_hash=None, view_hash="h0").action,
            MergeAction.DELETE_VIEW,
        )
        # Conflicts: edit-edit, edit-delete, delete-edit, create-create
        r_ee = three_way_compare(
            path="a.md",
            base_hash="h0",
            vault_hash="h1",
            view_hash="h2",
            base_content="base\n",
            vault_content="vault\n",
            view_content="view\n",
        )
        self.assertEqual(r_ee.action, MergeAction.CONFLICT)
        self.assertIsNotNone(r_ee.conflict)
        self.assertIn("-vault", r_ee.conflict.diff)
        self.assertIn("+view", r_ee.conflict.diff)

        self.assertEqual(
            three_way_compare(path="a.md", base_hash="h0", vault_hash=None, view_hash="h2", view_content="v2").action,
            MergeAction.CONFLICT,
        )
        self.assertEqual(
            three_way_compare(path="a.md", base_hash="h0", vault_hash="h1", view_hash=None, vault_content="v1").action,
            MergeAction.CONFLICT,
        )
        self.assertEqual(
            three_way_compare(path="a.md", base_hash=None, vault_hash="h1", view_hash="h2").action,
            MergeAction.CONFLICT,
        )

    def test_disk_conflict_preservation_and_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            note = root / "10-notes" / "sync.md"
            note.parent.mkdir(parents=True)
            v0 = "---\ntitle: Sync\ntags: [test]\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\n\nBase line.\n"
            note.write_text(v0, encoding="utf-8")

            cfg = VaultConfig.from_root(root)
            write_manifest(cfg)
            base_h = hash_text(v0)

            # Simulate external vault edit (e.g. Obsidian or AI agent)
            v_vault = v0.replace("Base line.", "Vault edit from agent.")
            note.write_text(v_vault, encoding="utf-8")

            # Now view tries to write using stale base_h
            v_view = v0.replace("Base line.", "View edit from browser.")
            res = apply_view_write(cfg, "10-notes/sync.md", view_content=v_view, base_hash=base_h)
            self.assertEqual(res.action, MergeAction.CONFLICT)

            # Canonical file MUST NOT be silently overwritten
            self.assertEqual(note.read_text(encoding="utf-8"), v_vault)
            conflicts = load_conflicts(cfg)
            self.assertIn("10-notes/sync.md", conflicts)
            self.assertEqual(conflicts["10-notes/sync.md"].vault_content, v_vault)
            self.assertEqual(conflicts["10-notes/sync.md"].view_content, v_view)

            # Resolve with custom merged version
            merged = v0.replace("Base line.", "Vault edit from agent.\nView edit from browser.")
            resolved = resolve_conflict(cfg, "10-notes/sync.md", strategy="merged", merged_content=merged)
            self.assertEqual(resolved["resolved_hash"], hash_text(merged))
            self.assertEqual(note.read_text(encoding="utf-8"), merged)
            self.assertEqual(len(load_conflicts(cfg)), 0)
            self.assertEqual(load_manifest(cfg)["10-notes/sync.md"]["hash"], hash_text(merged))

    def test_batch_reconcile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            note = root / "10-notes" / "one.md"
            note.parent.mkdir(parents=True)
            v0 = "---\ntitle: One\ntags: []\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\n\nInitial.\n"
            note.write_text(v0, encoding="utf-8")
            cfg = VaultConfig.from_root(root)
            write_manifest(cfg)
            base_h = hash_text(v0)

            v1 = v0.replace("Initial.", "Updated cleanly from view.")
            summary = reconcile_vault_with_view(
                cfg,
                {"10-notes/one.md": {"content": v1, "base_hash": base_h}},
            )
            self.assertEqual(summary["conflict_count"], 0)
            self.assertEqual(note.read_text(encoding="utf-8"), v1)

    def test_system_files_ignored_in_sync_and_sync_now_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            index_file = root / "INDEX.md"
            arch_file = root / "ARCHITECTURE.md"
            index_orig = "---\ntitle: Index\ntags: [index]\n---\nVault map.\n"
            arch_orig = "---\ntitle: Architecture\ntags: [architecture]\n---\nSpec.\n"
            index_file.write_text(index_orig, encoding="utf-8")
            arch_file.write_text(arch_orig, encoding="utf-8")

            note = root / "10-notes" / "user.md"
            note.parent.mkdir(parents=True)
            v0 = "---\ntitle: User\ntags: []\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\n\nInitial.\n"
            note.write_text(v0, encoding="utf-8")

            cfg = VaultConfig.from_root(root)
            manifest = write_manifest(cfg)
            self.assertNotIn("INDEX.md", manifest)
            self.assertNotIn("ARCHITECTURE.md", manifest)

            # Direct apply_view_write delete on system file is ignored and never deletes disk file
            r_del = apply_view_write(cfg, "INDEX.md", view_content=None, base_hash="fake", view_state=NoteLifecycle.PURGED)
            self.assertEqual(r_del.action, MergeAction.UNCHANGED)
            self.assertEqual(index_file.read_text(encoding="utf-8"), index_orig)

            # Reconcile payload carrying system file edits/deletes ignores them without conflict or disk write
            summary = reconcile_vault_with_view(
                cfg,
                {
                    "INDEX.md": {"content": None, "base_hash": "abc", "state": "purged"},
                    "ARCHITECTURE.md": {"content": "hijack", "base_hash": None, "state": "active"},
                    "10-notes/user.md": {"content": v0, "base_hash": hash_text(v0), "state": "active"},
                },
            )
            self.assertEqual(summary["conflict_count"], 0)
            self.assertEqual(summary["ignored_system_files"], ["ARCHITECTURE.md", "INDEX.md"])
            self.assertEqual(index_file.read_text(encoding="utf-8"), index_orig)
            self.assertEqual(arch_file.read_text(encoding="utf-8"), arch_orig)

            # External disk change -> sync_now reports imported=1, conflicts=0, and advances manifest
            note.write_text(v0.replace("Initial.", "Disk update."), encoding="utf-8")
            sync_res = sync_now(cfg)
            self.assertEqual(sync_res["imported"], 1)
            self.assertEqual(sync_res["written_back"], 0)
            self.assertEqual(sync_res["conflicts"], 0)
            self.assertEqual(sync_res["pending"], 0)
            self.assertTrue(cfg.sync_status_file.is_file())

            # Second sync_now with no changes is a clean no-op
            sync_res2 = sync_now(cfg)
            self.assertEqual(sync_res2["imported"], 0)
            self.assertEqual(sync_res2["conflicts"], 0)


if __name__ == "__main__":
    unittest.main()
