"""Comprehensive tests for Recently Deleted (.trash/), 30-day expiry, and 4-state three-way merge."""

from __future__ import annotations

import datetime
import pathlib
import sys
import tempfile
import unittest

TOOLS_DIR = pathlib.Path(__file__).resolve().parent.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from ai_notes.config import VaultConfig
from ai_notes.graph import build_neighbor_graph
from ai_notes.indexer import build_index
from ai_notes.manager import (
    create_note,
    empty_trash,
    purge_trash_item,
    restore_from_trash,
    save_note,
    trash_note,
)
from ai_notes.merge import (
    apply_view_write,
    load_conflicts,
    resolve_conflict,
    three_way_compare,
    write_manifest,
)
from ai_notes.models import MergeAction, NoteLifecycle
from ai_notes.search import search_vault
from ai_notes.storage import hash_text
from ai_notes.trash import list_trash_items, load_trash_store, purge_expired_trash, put_in_trash
from ai_notes.validator import validate_vault


class TestTrashAndLifecycleSync(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        for folder in ("00-inbox", "10-notes", "20-projects", "30-people"):
            (self.root / folder).mkdir(parents=True)
        (self.root / "INDEX.md").write_text(
            "---\ntitle: Index\ntags: [index]\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\n\n# Index\n",
            encoding="utf-8",
        )
        self.cfg = VaultConfig.from_root(self.root)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_soft_delete_isolation_and_restore(self) -> None:
        rec = create_note(
            self.cfg,
            title="Transient Thought",
            folder="10-notes",
            tags=["draft"],
            body="Links [[Index]].",
        )
        write_manifest(self.cfg)

        # Soft-delete moves file into .trash/ and excludes from index, search, graph, validate
        res, entry = trash_note(self.cfg, rec.path, base_hash=rec.hash)
        self.assertEqual(res.action, MergeAction.TRASH_VAULT)
        self.assertIsNotNone(entry)
        self.assertFalse((self.root / rec.path).exists())
        self.assertTrue((self.cfg.trash_dir / f"{entry.id}.md").is_file())

        idx = build_index(self.cfg, write=True)
        self.assertNotIn(rec.path, {n.path for n in idx.notes})
        self.assertEqual(search_vault(self.cfg, idx, "Transient Thought"), [])
        graph = build_neighbor_graph(idx, center="Index", depth=2, limit=40)
        self.assertNotIn("Transient Thought", {n["id"] for n in graph["nodes"]})
        report, _ = validate_vault(self.cfg, strict=True)
        self.assertTrue(report.ok, report.issues)

        # Trash listing reports 30 days remaining
        listing = list_trash_items(self.cfg)
        self.assertEqual(listing["count"], 1)
        self.assertEqual(listing["items"][0]["days_remaining"], 30)

        # Restore returns note cleanly to original path and removes from .trash/
        restored = restore_from_trash(self.cfg, entry.id)
        self.assertEqual(restored.path, rec.path)
        self.assertEqual(restored.title, "Transient Thought")
        self.assertTrue((self.root / rec.path).is_file())
        self.assertEqual(list_trash_items(self.cfg)["count"], 0)

    def test_restore_avoids_overwriting_existing_path_and_title(self) -> None:
        rec = create_note(self.cfg, title="Shared Name", folder="10-notes", body="Original v1")
        _, entry = trash_note(self.cfg, rec.path, base_hash=rec.hash)
        self.assertIsNotNone(entry)

        # Create a brand new note reusing the same title/path while old one is in trash
        newer = create_note(self.cfg, title="Shared Name", folder="10-notes", body="Brand new v2")
        self.assertEqual(newer.path, rec.path)

        # Restoring old note must NOT overwrite newer note or create duplicate title
        restored = restore_from_trash(self.cfg, entry.id)
        self.assertNotEqual(restored.path, newer.path)
        self.assertEqual(restored.title, "Shared Name (2)")
        self.assertIn("Brand new v2", (self.root / newer.path).read_text(encoding="utf-8"))
        self.assertIn("Original v1", (self.root / restored.path).read_text(encoding="utf-8"))
        report, _ = validate_vault(self.cfg, strict=True)
        self.assertTrue(report.ok, report.issues)

    def test_30_day_auto_expiry_and_tombstone(self) -> None:
        t0 = datetime.datetime(2026, 1, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)
        content = "---\ntitle: Old Note\ntags: [old]\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\n\nOld body.\n"
        entry = put_in_trash(self.cfg, original_path="10-notes/old.md", content=content, now=t0)

        # Day 29: still present with 1 day left
        day29 = t0 + datetime.timedelta(days=29, hours=1)
        listing_29 = list_trash_items(self.cfg, auto_purge=True, now=day29)
        self.assertEqual(listing_29["count"], 1)
        self.assertEqual(listing_29["items"][0]["days_remaining"], 1)

        # Day 30+: automatically purged and recorded as expired tombstone
        day31 = t0 + datetime.timedelta(days=30, seconds=1)
        purged = purge_expired_trash(self.cfg, now=day31)
        self.assertEqual([e.id for e in purged], [entry.id])
        self.assertFalse((self.cfg.trash_dir / f"{entry.id}.md").exists())
        items, tombstones = load_trash_store(self.cfg)
        self.assertEqual(len(items), 0)
        self.assertIn("10-notes/old.md", tombstones)
        self.assertEqual(tombstones["10-notes/old.md"].reason, "expired")

    def test_conflict_soft_delete_vs_edit_both_directions(self) -> None:
        # Direction A: Vault modified on disk, View soft-deletes with stale base_hash -> CONFLICT
        rec = create_note(self.cfg, title="Concurrent Note", folder="10-notes", body="Base text.")
        base_h = rec.hash
        note_file = self.root / rec.path
        vault_edit = note_file.read_text(encoding="utf-8").replace("Base text.", "Vault agent edit.")
        note_file.write_text(vault_edit, encoding="utf-8")

        res, entry = trash_note(self.cfg, rec.path, base_hash=base_h)
        self.assertEqual(res.action, MergeAction.CONFLICT)
        self.assertIsNone(entry)
        self.assertTrue(note_file.is_file())
        self.assertEqual(note_file.read_text(encoding="utf-8"), vault_edit)
        self.assertIn(rec.path, load_conflicts(self.cfg))
        self.assertEqual(load_conflicts(self.cfg)[rec.path].view_state, "trashed")

        # Resolving with strategy='view' honors soft-delete into .trash/
        resolved = resolve_conflict(self.cfg, rec.path, strategy="view")
        self.assertEqual(resolved["state"], "trashed")
        self.assertFalse(note_file.exists())
        self.assertEqual(list_trash_items(self.cfg)["count"], 1)

        # Direction B: Vault soft-deleted to .trash/, View saves edit from stale base_hash -> CONFLICT
        rec2 = create_note(self.cfg, title="Vault Trashed Note", folder="10-notes", body="Original.")
        base_h2 = rec2.hash
        raw2 = (self.root / rec2.path).read_text(encoding="utf-8")
        res_t, _ = trash_note(self.cfg, rec2.path, base_hash=base_h2)
        self.assertEqual(res_t.action, MergeAction.TRASH_VAULT)

        res_save = save_note(
            self.cfg,
            rec2.path,
            content=raw2.replace("Original.", "Edited in browser while vault trashed it."),
            base_hash=base_h2,
            touch_updated=False,
        )
        self.assertEqual(res_save.action, MergeAction.CONFLICT)
        self.assertIsNotNone(res_save.conflict)
        self.assertEqual(res_save.conflict.vault_state, "trashed")
        self.assertEqual(res_save.conflict.view_state, "active")

        # Resolving with strategy='view' restores the edited note cleanly and removes trash copy
        res_keep_edit = resolve_conflict(self.cfg, rec2.path, strategy="view")
        self.assertEqual(res_keep_edit["state"], "active")
        self.assertTrue((self.root / rec2.path).is_file())
        self.assertIn("Edited in browser", (self.root / rec2.path).read_text(encoding="utf-8"))

    def test_permanent_purge_vs_stale_edit_is_conflict_and_fresh_create_succeeds(self) -> None:
        rec = create_note(self.cfg, title="Purged Target", folder="10-notes", body="Before purge.")
        base_h = rec.hash
        raw = (self.root / rec.path).read_text(encoding="utf-8")

        # Soft-delete then permanently purge -> creates purged tombstone
        _, entry = trash_note(self.cfg, rec.path, base_hash=base_h)
        self.assertIsNotNone(entry)
        purge_trash_item(self.cfg, entry.id)

        # Case 1: View offline-edited from stale base_hash -> EXPLICIT CONFLICT (never silent drop!)
        stale_edit = raw.replace("Before purge.", "Offline edit after purge.")
        res_conflict = save_note(self.cfg, rec.path, content=stale_edit, base_hash=base_h, touch_updated=False)
        self.assertEqual(res_conflict.action, MergeAction.CONFLICT)
        self.assertIsNotNone(res_conflict.conflict)
        self.assertEqual(res_conflict.conflict.vault_state, "purged")
        self.assertIn("permanently deleted in vault", res_conflict.conflict.reason)
        self.assertFalse((self.root / rec.path).exists())

        # User can explicitly choose strategy='vault' (confirm permanent delete)
        res_confirm = resolve_conflict(self.cfg, rec.path, strategy="vault")
        self.assertEqual(res_confirm["state"], "purged")
        self.assertFalse((self.root / rec.path).exists())

        # Case 2: Re-trigger conflict, user chooses strategy='view' (resurrect edited content)
        res_conflict2 = save_note(self.cfg, rec.path, content=stale_edit, base_hash=base_h, touch_updated=False)
        self.assertEqual(res_conflict2.action, MergeAction.CONFLICT)
        res_restore = resolve_conflict(self.cfg, rec.path, strategy="view")
        self.assertEqual(res_restore["state"], "active")
        self.assertTrue((self.root / rec.path).is_file())
        self.assertIn("Offline edit after purge.", (self.root / rec.path).read_text(encoding="utf-8"))

        # Case 3: Purge again, then intentional brand-new creation (base_hash=None) -> clean TAKE_VIEW
        _, entry2 = trash_note(self.cfg, rec.path)
        empty_trash(self.cfg)
        fresh = "---\ntitle: Purged Target\ntags: [fresh]\ncreated: 2026-12-29\nupdated: 2026-12-29\n---\n\nBrand new note.\n"
        res_fresh = apply_view_write(
            self.cfg,
            rec.path,
            view_content=fresh,
            base_hash=None,
            base_state=NoteLifecycle.ABSENT,
            view_state=NoteLifecycle.ACTIVE,
        )
        self.assertEqual(res_fresh.action, MergeAction.TAKE_VIEW)
        self.assertTrue((self.root / rec.path).is_file())

    def test_pure_three_way_purge_vs_restore_conflict(self) -> None:
        r = three_way_compare(
            path="10-notes/a.md",
            base_hash="h0",
            vault_hash=None,
            view_hash="h0",
            base_state=NoteLifecycle.TRASHED,
            vault_state=NoteLifecycle.PURGED,
            view_state=NoteLifecycle.ACTIVE,
            view_content="restored",
        )
        self.assertEqual(r.action, MergeAction.CONFLICT)
        self.assertEqual(r.conflict.reason, "permanently deleted in vault, restored in view")

        # Pure one-sided restore from trash succeeds cleanly
        r2 = three_way_compare(
            path="10-notes/a.md",
            base_hash="h0",
            vault_hash="h0",
            view_hash="h0",
            base_state=NoteLifecycle.TRASHED,
            vault_state=NoteLifecycle.TRASHED,
            view_state=NoteLifecycle.ACTIVE,
            view_content="restored",
        )
        self.assertEqual(r2.action, MergeAction.RESTORE_VAULT)


if __name__ == "__main__":
    unittest.main()
