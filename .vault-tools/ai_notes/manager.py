"""High-level vault operations: create, archive, update, delete, stats."""

from __future__ import annotations

import datetime
import re
from typing import Any

from .config import VaultConfig
from .indexer import IndexBuildResult, build_index
from .merge import (
    apply_view_write,
    clear_conflict,
    load_conflicts,
    load_manifest,
    update_manifest_entry,
)
from .models import MergeAction, MergeResult, NoteRecord
from .parser import format_frontmatter, parse_frontmatter, parse_note_file
from .storage import (
    hash_file,
    normalize_newlines,
    resolve_note_path,
    write_text_atomic,
)


SLUG_INVALID_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
WHITESPACE_RE = re.compile(r"\s+")


def slugify_filename(title: str) -> str:
    """Create a filesystem-safe, Unicode/CJK-friendly filename stem from a note title."""
    cleaned = SLUG_INVALID_RE.sub("", title.strip())
    cleaned = WHITESPACE_RE.sub("-", cleaned).strip("-.")
    return cleaned or "untitled-note"


def today_iso() -> str:
    return datetime.date.today().isoformat()


def create_note(
    config: VaultConfig,
    *,
    title: str,
    folder: str = "00-inbox",
    tags: list[str] | tuple[str, ...] = (),
    body: str = "",
    filename: str | None = None,
) -> NoteRecord:
    """Create a new Markdown note with valid frontmatter and unique title enforcement."""
    clean_title = title.strip()
    if not clean_title:
        raise ValueError("Note title cannot be empty.")

    index = build_index(config, write=False)
    for existing in index.notes:
        if existing.title.casefold() == clean_title.casefold():
            raise ValueError(f"A note titled {existing.title!r} already exists at {existing.path}")

    folder_clean = folder.strip().strip("/")
    stem = slugify_filename(filename or clean_title)
    if stem.lower().endswith(".md"):
        stem = stem[:-3]
    rel_path = f"{folder_clean}/{stem}.md" if folder_clean else f"{stem}.md"
    target = resolve_note_path(config, rel_path, allow_missing=True)

    # Disambiguate filename if needed while keeping title unique
    if target.exists():
        suffix = 2
        while True:
            candidate_rel = f"{folder_clean}/{stem}-{suffix}.md" if folder_clean else f"{stem}-{suffix}.md"
            candidate = resolve_note_path(config, candidate_rel, allow_missing=True)
            if not candidate.exists():
                target = candidate
                rel_path = candidate_rel
                break
            suffix += 1

    today = today_iso()
    fm = format_frontmatter(
        title=clean_title,
        tags=list(tags),
        created=today,
        updated=today,
    )
    body_text = body.strip()
    if not body_text:
        content = f"{fm}\n# {clean_title}\n\n"
    else:
        content = f"{fm}\n{body_text}\n"

    write_text_atomic(target, content)
    rec, _ = parse_note_file(config, target)
    update_manifest_entry(config, rec.path, title=rec.title, content=content)
    build_index(config, write=True)
    return rec


def save_note(
    config: VaultConfig,
    rel_path: str,
    *,
    content: str,
    base_hash: str | None,
    touch_updated: bool = True,
) -> MergeResult:
    """Save edits to an existing note using three-way merge semantics."""
    normalized = normalize_newlines(content)
    if touch_updated:
        fm, body = parse_frontmatter(normalized)
        if fm.present:
            updated_fm = format_frontmatter(
                title=fm.title or rel_path.rsplit("/", 1)[-1].removesuffix(".md"),
                tags=fm.tags,
                aliases=fm.aliases,
                created=fm.created or today_iso(),
                updated=today_iso(),
                extra=fm.extra,
            )
            normalized = f"{updated_fm}{body}"

    return apply_view_write(
        config,
        rel_path,
        view_content=normalized,
        base_hash=base_hash,
    )


def delete_note(
    config: VaultConfig,
    rel_path: str,
    *,
    base_hash: str | None,
) -> MergeResult:
    """Delete a note using three-way merge conflict protection."""
    return apply_view_write(
        config,
        rel_path,
        view_content=None,
        base_hash=base_hash,
    )


def archive_note(
    config: VaultConfig,
    rel_path: str,
    *,
    target_folder: str = "10-notes",
    add_tags: list[str] | tuple[str, ...] = (),
) -> NoteRecord:
    """Move a note (typically from 00-inbox) into a destination folder, preserving links & metadata."""
    source = resolve_note_path(config, rel_path, allow_missing=False)
    old_rel = source.relative_to(config.root).as_posix()

    folder_clean = target_folder.strip().strip("/")
    if not folder_clean:
        raise ValueError("Target folder cannot be empty.")

    dest_rel = f"{folder_clean}/{source.name}"
    dest = resolve_note_path(config, dest_rel, allow_missing=True)
    if dest == source:
        rec, _ = parse_note_file(config, source)
        return rec
    if dest.exists():
        raise FileExistsError(f"Destination already exists: {dest_rel}")

    text, _, _ = hash_file(source)
    fm, body = parse_frontmatter(text)
    if fm.present:
        merged_tags = list(dict.fromkeys([*fm.tags, *(t.strip() for t in add_tags if t.strip())]))
        new_fm = format_frontmatter(
            title=fm.title or source.stem,
            tags=merged_tags,
            aliases=fm.aliases,
            created=fm.created or today_iso(),
            updated=today_iso(),
            extra=fm.extra,
        )
        new_content = f"{new_fm}{body}"
    else:
        new_content = text

    write_text_atomic(dest, new_content)
    source.unlink()

    rec, _ = parse_note_file(config, dest)
    update_manifest_entry(config, old_rel, content=None)
    update_manifest_entry(config, rec.path, title=rec.title, content=new_content)
    clear_conflict(config, old_rel)
    build_index(config, write=True)
    return rec


def vault_summary(config: VaultConfig, index: IndexBuildResult | None = None) -> dict[str, Any]:
    """Compute vault health, folder breakdown, tags, manifest drift, and conflicts."""
    idx = index or build_index(config, write=True)
    manifest = load_manifest(config)
    conflicts = load_conflicts(config)

    vault_hashes = {n.path: n.hash for n in idx.notes}
    manifest_hashes = {p: e["hash"] for p, e in manifest.items()}

    modified_since_manifest = sorted(
        p for p, h in vault_hashes.items() if p in manifest_hashes and manifest_hashes[p] != h
    )
    added_since_manifest = sorted(p for p in vault_hashes if p not in manifest_hashes)
    removed_since_manifest = sorted(p for p in manifest_hashes if p not in vault_hashes)

    folder_items = []
    known_keys = {k for k, _ in config.folders}
    for key, label in config.folders:
        folder_items.append(
            {
                "key": key,
                "label": label,
                "count": idx.folders.get(key, 0),
            }
        )
    root_count = idx.folders.get("", 0)
    if root_count:
        folder_items.append({"key": "", "label": "System", "count": root_count})
    for key, count in sorted(idx.folders.items()):
        if key and key not in known_keys:
            folder_items.append({"key": key, "label": key, "count": count})

    tag_items = [
        {"name": tag, "count": len(paths)}
        for tag, paths in sorted(idx.tags.items(), key=lambda kv: (-len(kv[1]), kv[0].casefold()))
    ]

    return {
        "vault_name": config.root.name,
        "built_at": idx.built_at,
        "note_count": len(idx.notes),
        "edge_count": len(idx.edges),
        "broken_link_count": len(idx.broken_links),
        "orphan_count": len(idx.orphans),
        "conflict_count": len(conflicts),
        "inbox_count": idx.folders.get(config.inbox_folder, 0),
        "total_words": sum(n.words for n in idx.notes),
        "folders": folder_items,
        "tags": tag_items,
        "manifest": {
            "exists": config.manifest_file.is_file(),
            "tracked_count": len(manifest),
            "modified": modified_since_manifest,
            "added": added_since_manifest,
            "removed": removed_since_manifest,
            "in_sync": not (modified_since_manifest or added_since_manifest or removed_since_manifest),
        },
        "conflicts": [c.to_dict() for c in conflicts.values()],
    }
