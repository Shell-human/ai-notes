"""Tests for title rename wikilink propagation, concurrency conflicts, and image attachments."""

from __future__ import annotations

import base64
import pathlib
import sys
import tempfile
import unittest

TOOLS_DIR = pathlib.Path(__file__).resolve().parent.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from ai_notes.attachments import (
    export_attachments_data_urls,
    load_attachment_bytes,
    save_image_attachment,
    save_image_base64,
)
from ai_notes.config import VaultConfig
from ai_notes.manager import create_note, rename_note_title, save_note_with_links
from ai_notes.merge import load_conflicts, write_manifest
from ai_notes.parser import rewrite_wikilinks
from ai_notes.storage import PathSafetyError, hash_file
from ai_notes.validator import validate_vault


# Valid 1x1 transparent PNG
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)
# Minimal valid GIF89a header (>=12 bytes)
TINY_GIF = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"


class TestRenameAndAttachments(unittest.TestCase):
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

    def test_rewrite_wikilinks_preserves_anchors_aliases_and_code_blocks(self) -> None:
        src = (
            "---\n"
            "title: Old Title\n"
            "tags: [Old Title]\n"
            "---\n\n"
            "Plain [[Old Title]], anchor [[Old Title#Details]], alias [[Old Title|Custom]], "
            "both [[Old Title#Sec|Disp]], embed ![[Old Title]], escaped \\[[Old Title]], "
            "inline `[[Old Title]]`, comment <!-- [[Old Title]] -->.\n\n"
            "```markdown\n"
            "[[Old Title]]\n"
            "```\n"
        )
        updated, count = rewrite_wikilinks(src, "Old Title", "New Title")
        self.assertEqual(count, 4)
        self.assertIn("title: Old Title", updated)  # frontmatter untouched
        self.assertIn("Plain [[New Title]]", updated)
        self.assertIn("anchor [[New Title#Details]]", updated)
        self.assertIn("alias [[New Title|Custom]]", updated)
        self.assertIn("both [[New Title#Sec|Disp]]", updated)
        self.assertIn("embed ![[Old Title]]", updated)
        self.assertIn("escaped \\[[Old Title]]", updated)
        self.assertIn("inline `[[Old Title]]`", updated)
        self.assertIn("comment <!-- [[Old Title]] -->", updated)
        self.assertIn("```markdown\n[[Old Title]]\n```", updated)

    def test_rename_propagates_links_atomically_and_handles_cjk(self) -> None:
        anchor = create_note(self.cfg, title="知识总览", folder="10-notes", body="总览。")
        target = create_note(self.cfg, title="旧方案", folder="10-notes", body="核心设计。")
        ref1 = create_note(
            self.cfg,
            title="主笔记",
            folder="10-notes",
            body=f"参考 [[旧方案]] 与 [[旧方案#细节|别名]]，以及 [[{anchor.title}]]。",
        )
        write_manifest(self.cfg)

        res = rename_note_title(self.cfg, target.path, new_title="新架构方案", base_hash=target.hash, rename_file=True)
        self.assertEqual(res["status"], "renamed")
        self.assertEqual(res["new_title"], "新架构方案")
        self.assertEqual(res["path"], "10-notes/新架构方案.md")
        self.assertFalse((self.root / target.path).exists())
        self.assertTrue((self.root / res["path"]).is_file())
        self.assertEqual(len(res["updated_references"]), 1)
        self.assertEqual(res["conflicted_references"], [])

        ref_text = (self.root / ref1.path).read_text(encoding="utf-8")
        self.assertIn("[[新架构方案]]", ref_text)
        self.assertIn("[[新架构方案#细节|别名]]", ref_text)
        self.assertNotIn("[[旧方案", ref_text)

        report, _ = validate_vault(self.cfg, strict=True)
        self.assertTrue(report.ok, report.issues)

    def test_rename_conflict_on_target_and_on_concurrently_edited_reference(self) -> None:
        target = create_note(self.cfg, title="Alpha", folder="10-notes", body="Base alpha.")
        ref = create_note(self.cfg, title="Referrer", folder="10-notes", body="Points to [[Alpha]].")
        base_target_hash = target.hash
        base_ref_hash = ref.hash

        # 1) Concurrent edit on target -> 409 conflict, zero files mutated
        target_file = self.root / target.path
        target_file.write_text(target_file.read_text(encoding="utf-8").replace("Base alpha.", "Disk edit."), encoding="utf-8")
        res_target_conflict = rename_note_title(
            self.cfg, target.path, new_title="Alpha Renamed", base_hash=base_target_hash
        )
        self.assertEqual(res_target_conflict["status"], "conflict")
        self.assertIn("[[Alpha]]", (self.root / ref.path).read_text(encoding="utf-8"))

        # 2) Target hash current, but referencing note was edited concurrently vs expected_hashes
        _, fresh_target_hash, _ = hash_file(target_file)
        ref_file = self.root / ref.path
        concurrent_ref_text = ref_file.read_text(encoding="utf-8").replace("Points to", "Edited on disk; points to")
        ref_file.write_text(concurrent_ref_text, encoding="utf-8")

        res_ref_conflict = rename_note_title(
            self.cfg,
            target.path,
            new_title="Alpha Renamed",
            base_hash=fresh_target_hash,
            expected_hashes={ref.path: base_ref_hash},
        )
        self.assertEqual(res_ref_conflict["status"], "renamed")
        self.assertEqual(len(res_ref_conflict["conflicted_references"]), 1)
        # Referrer on disk must NOT be silently overwritten; conflict stored with both versions
        self.assertEqual(ref_file.read_text(encoding="utf-8"), concurrent_ref_text)
        conflicts = load_conflicts(self.cfg)
        self.assertIn(ref.path, conflicts)
        self.assertIn("[[Alpha Renamed]]", conflicts[ref.path].view_content)
        self.assertIn("[[Alpha]]", conflicts[ref.path].vault_content)

    def test_save_note_with_links_auto_propagates_frontmatter_title_change(self) -> None:
        target = create_note(self.cfg, title="Original Title", folder="10-notes", body="Content.")
        ref = create_note(self.cfg, title="Consumer", folder="10-notes", body="Uses [[Original Title]].")
        raw = (self.root / target.path).read_text(encoding="utf-8")
        edited = raw.replace("title: Original Title", "title: Updated Title")

        res, link_info = save_note_with_links(
            self.cfg, target.path, content=edited, base_hash=target.hash, touch_updated=False
        )
        self.assertEqual(res.action.value, "take_view")
        self.assertTrue(link_info["renamed"])
        self.assertEqual(len(link_info["updated_references"]), 1)
        self.assertIn("[[Updated Title]]", (self.root / ref.path).read_text(encoding="utf-8"))

    def test_image_attachment_validation_auto_suffix_and_security(self) -> None:
        # Save PNG via raw bytes and duplicate via base64 data URL -> auto-suffix
        m1 = save_image_attachment(self.cfg, filename="diagram.png", data=TINY_PNG, declared_mime="image/png")
        self.assertEqual(m1["filename"], "diagram.png")
        self.assertEqual(m1["wikilink"], "![[diagram.png]]")

        data_url = "data:image/png;base64," + base64.b64encode(TINY_PNG).decode("ascii")
        m2 = save_image_base64(self.cfg, filename="diagram.png", data_base64=data_url)
        self.assertEqual(m2["filename"], "diagram-2.png")
        self.assertTrue((self.cfg.attachments_dir / "diagram-2.png").is_file())

        # GIF accepted
        m3 = save_image_attachment(self.cfg, filename="anim.gif", data=TINY_GIF, declared_mime="image/gif")
        self.assertEqual(m3["content_type"], "image/gif")

        # Load & static data URL export
        raw_loaded, mime_loaded = load_attachment_bytes(self.cfg, "diagram.png")
        self.assertEqual(raw_loaded, TINY_PNG)
        self.assertEqual(mime_loaded, "image/png")
        exported = export_attachments_data_urls(self.cfg)
        self.assertIn("diagram.png", exported)
        self.assertTrue(exported["diagram.png"].startswith("data:image/png;base64,"))

        # Reject SVG (XSS risk), spoofed magic bytes, oversized image, path traversal
        with self.assertRaises(ValueError):
            save_image_attachment(self.cfg, filename="bad.svg", data=b"<svg><script>alert(1)</script></svg>", declared_mime="image/svg+xml")
        with self.assertRaises(ValueError):
            save_image_attachment(self.cfg, filename="fake.png", data=b"not a real png file at all", declared_mime="image/png")
        small_cfg = VaultConfig.from_root(self.root)
        object.__setattr__(small_cfg, "max_attachment_bytes", 16)
        with self.assertRaises(ValueError):
            save_image_attachment(small_cfg, filename="big.png", data=TINY_PNG)
        with self.assertRaises(PathSafetyError):
            load_attachment_bytes(self.cfg, "../INDEX.md")


if __name__ == "__main__":
    unittest.main()
