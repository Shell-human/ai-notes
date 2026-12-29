"""High-level vault operations: create, archive, update, soft-delete/restore/purge, stats."""

from __future__ import annotations

import datetime
import pathlib
import re
from typing import Any

from .config import VaultConfig
from .indexer import IndexBuildResult, build_index
from .merge import (
    apply_view_write,
    clear_conflict,
    load_base_snapshot,
    load_conflicts,
    load_manifest,
    load_sync_status,
    record_conflict,
    sync_now,
    three_way_compare,
    update_manifest_entry,
)
from .models import MergeAction, MergeConflict, MergeResult, NoteLifecycle, NoteRecord, TrashEntry
from .parser import format_frontmatter, parse_frontmatter, parse_note_file, rewrite_wikilinks
from .storage import (
    hash_file,
    hash_text,
    iter_note_paths,
    normalize_newlines,
    resolve_note_path,
    write_text_atomic,
)
from .trash import (
    clear_purged_tombstone,
    find_trash_by_original_path,
    list_trash_items,
    load_trash_store,
    purge_expired_trash,
    read_trash_content,
    remove_from_trash,
    resolve_trash_identifier,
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
    content = f"{fm}\n# {clean_title}\n\n" if not body_text else f"{fm}\n{body_text}\n"

    clear_purged_tombstone(config, rel_path)
    write_text_atomic(target, content)
    rec, _ = parse_note_file(config, target)
    update_manifest_entry(config, rec.path, title=rec.title, content=content)
    build_index(config, write=True)
    return rec


def _propagate_title_links(
    config: VaultConfig,
    *,
    exclude_path: str,
    old_title: str,
    new_title: str,
    expected_hashes: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Atomically rewrite [[old_title]] -> [[new_title]] across all other active notes.

    Concurrency & conflict safety:
    - Never silently overwrites a referencing note that already has an active conflict.
    - When `expected_hashes` is supplied (e.g. syncing view / Muse Space), any referencing
      note whose canonical disk hash differs from `expected_hashes[path]` is recorded as
      an explicit MergeConflict (preserving vault on disk + rewritten proposal in view)
      instead of being silently overwritten.
    """
    if old_title.strip() == new_title.strip():
        return [], []

    active_conflicts = load_conflicts(config)
    planned: list[tuple[pathlib.Path, str, str, int]] = []
    conflicted_refs: list[dict[str, Any]] = []
    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    for note_path in iter_note_paths(config):
        other_rel = note_path.relative_to(config.root).as_posix()
        if other_rel == exclude_path:
            continue
        other_raw, other_hash, _ = hash_file(note_path)
        rewritten, rep_count = rewrite_wikilinks(other_raw, old_title, new_title)
        if rep_count == 0:
            continue

        expected = expected_hashes.get(other_rel) if expected_hashes is not None else None
        has_concurrent_drift = expected is not None and expected != other_hash
        if other_rel in active_conflicts or has_concurrent_drift:
            conflict = MergeConflict(
                path=other_rel,
                reason=f"modified concurrently while renaming [[{old_title}]] to [[{new_title}]]",
                base_hash=expected,
                vault_hash=other_hash,
                view_hash=hash_text(rewritten),
                base_content=load_base_snapshot(config, other_rel),
                vault_content=other_raw,
                view_content=rewritten,
                detected_at=now_iso,
                base_state="active",
                vault_state="active",
                view_state="active",
            )
            record_conflict(config, conflict)
            conflicted_refs.append({"path": other_rel, "replacements": rep_count, "conflict": conflict.to_dict()})
            continue

        planned.append((note_path, other_rel, rewritten, rep_count))

    updated_refs: list[dict[str, Any]] = []
    for note_path, other_rel, rewritten, rep_count in planned:
        write_text_atomic(note_path, rewritten)
        rec, _ = parse_note_file(config, note_path)
        update_manifest_entry(config, other_rel, title=rec.title, content=rewritten)
        updated_refs.append({"path": other_rel, "title": rec.title, "replacements": rep_count})

    if updated_refs:
        build_index(config, write=True)

    return updated_refs, conflicted_refs


def save_note_with_links(
    config: VaultConfig,
    rel_path: str,
    *,
    content: str,
    base_hash: str | None,
    touch_updated: bool = True,
    expected_hashes: dict[str, str] | None = None,
) -> tuple[MergeResult, dict[str, Any]]:
    """Save edits with three-way merge and auto-propagate [[wikilinks]] if title changed."""
    target = resolve_note_path(config, rel_path, allow_missing=True)
    rel_posix = target.relative_to(config.root).as_posix()
    old_title: str | None = None
    if target.is_file():
        old_raw, _, _ = hash_file(target)
        old_fm, _ = parse_frontmatter(old_raw)
        old_title = old_fm.title or target.stem

    new_fm, _ = parse_frontmatter(normalize_newlines(content))
    new_title = (new_fm.title or target.stem).strip()

    if old_title and new_title and old_title != new_title:
        idx = build_index(config, write=False)
        for existing in idx.notes:
            if existing.path != rel_posix and existing.title.casefold() == new_title.casefold():
                raise ValueError(f"A note titled {existing.title!r} already exists at {existing.path}")

    res = save_note(
        config,
        rel_posix,
        content=content,
        base_hash=base_hash,
        touch_updated=touch_updated,
    )

    link_info: dict[str, Any] = {
        "renamed": False,
        "old_title": old_title,
        "new_title": new_title,
        "updated_references": [],
        "conflicted_references": [],
    }
    if res.action == MergeAction.TAKE_VIEW and old_title and new_title and old_title != new_title:
        updated_refs, conflicted_refs = _propagate_title_links(
            config,
            exclude_path=rel_posix,
            old_title=old_title,
            new_title=new_title,
            expected_hashes=expected_hashes,
        )
        link_info.update(
            {
                "renamed": True,
                "updated_references": updated_refs,
                "conflicted_references": conflicted_refs,
            }
        )
    return res, link_info


def rename_note_title(
    config: VaultConfig,
    rel_path: str,
    *,
    new_title: str,
    base_hash: str | None = None,
    rename_file: bool = False,
    expected_hashes: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Rename a note's canonical title and atomically update all [[old_title]] links vault-wide."""
    clean_new = new_title.strip()
    if not clean_new:
        raise ValueError("New title cannot be empty.")

    source = resolve_note_path(config, rel_path, allow_missing=False)
    rel_posix = source.relative_to(config.root).as_posix()
    raw, current_hash, _ = hash_file(source)
    fm, body = parse_frontmatter(raw)
    old_title = fm.title or source.stem

    if old_title == clean_new:
        return {
            "status": "unchanged",
            "path": rel_posix,
            "old_title": old_title,
            "new_title": clean_new,
            "updated_references": [],
            "conflicted_references": [],
        }

    idx = build_index(config, write=False)
    for existing in idx.notes:
        if existing.path != rel_posix and existing.title.casefold() == clean_new.casefold():
            raise ValueError(f"A note titled {existing.title!r} already exists at {existing.path}")

    # Build proposed target content (update frontmatter title + updated + any self-links)
    new_fm = format_frontmatter(
        title=clean_new,
        tags=fm.tags,
        aliases=fm.aliases,
        created=fm.created or today_iso(),
        updated=today_iso(),
        extra=fm.extra,
    )
    rewritten_body, _ = rewrite_wikilinks(body, old_title, clean_new)
    proposed_content = f"{new_fm}{rewritten_body}"

    # Three-way conflict check on the renamed note itself
    if base_hash is not None and base_hash != current_hash:
        cmp_res = three_way_compare(
            path=rel_posix,
            base_hash=base_hash,
            vault_hash=current_hash,
            view_hash=hash_text(proposed_content),
            base_content=load_base_snapshot(config, rel_posix),
            vault_content=raw,
            view_content=proposed_content,
            base_state=NoteLifecycle.ACTIVE,
            vault_state=NoteLifecycle.ACTIVE,
            view_state=NoteLifecycle.ACTIVE,
        )
        if cmp_res.conflict is not None:
            record_conflict(config, cmp_res.conflict)
            return {
                "status": "conflict",
                "path": rel_posix,
                "old_title": old_title,
                "new_title": clean_new,
                "conflict": cmp_res.conflict.to_dict(),
                "updated_references": [],
                "conflicted_references": [],
            }

    dest = source
    dest_rel = rel_posix
    if rename_file:
        parent = pathlib.PurePosixPath(rel_posix).parent.as_posix()
        stem = slugify_filename(clean_new)
        cand_rel = f"{parent}/{stem}.md" if parent not in ("", ".") else f"{stem}.md"
        cand = resolve_note_path(config, cand_rel, allow_missing=True)
        if cand != source:
            suffix = 2
            while cand.exists():
                cand_rel = f"{parent}/{stem}-{suffix}.md" if parent not in ("", ".") else f"{stem}-{suffix}.md"
                cand = resolve_note_path(config, cand_rel, allow_missing=True)
                suffix += 1
            dest = cand
            dest_rel = cand_rel

    write_text_atomic(dest, proposed_content)
    if dest != source:
        source.unlink()
        update_manifest_entry(config, rel_posix, content=None)
        clear_conflict(config, rel_posix)

    rec, _ = parse_note_file(config, dest)
    update_manifest_entry(config, dest_rel, title=rec.title, content=proposed_content)
    clear_conflict(config, dest_rel)

    updated_refs, conflicted_refs = _propagate_title_links(
        config,
        exclude_path=dest_rel,
        old_title=old_title,
        new_title=clean_new,
        expected_hashes=expected_hashes,
    )
    build_index(config, write=True)

    return {
        "status": "renamed",
        "path": dest_rel,
        "previous_path": rel_posix,
        "old_title": old_title,
        "new_title": clean_new,
        "hash": rec.hash,
        "updated_references": updated_refs,
        "conflicted_references": conflicted_refs,
    }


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
        view_state=NoteLifecycle.ACTIVE,
    )


def trash_note(
    config: VaultConfig,
    rel_path: str,
    *,
    base_hash: str | None = None,
) -> tuple[MergeResult, TrashEntry | None]:
    """Soft-delete a note into .trash/ (30-day retention) with three-way conflict safety."""
    target = resolve_note_path(config, rel_path, allow_missing=False)
    rel_posix = target.relative_to(config.root).as_posix()
    _, current_hash, _ = hash_file(target)
    effective_base = base_hash if base_hash is not None else current_hash

    res = apply_view_write(
        config,
        rel_posix,
        view_content=None,
        base_hash=effective_base,
        base_state=NoteLifecycle.ACTIVE,
        view_state=NoteLifecycle.TRASHED,
    )
    if res.action == MergeAction.CONFLICT:
        return res, None
    entry = find_trash_by_original_path(config, rel_posix)
    return res, entry


def delete_note(
    config: VaultConfig,
    rel_path: str,
    *,
    base_hash: str | None = None,
    permanent: bool = False,
) -> MergeResult:
    """Delete a note (defaults to reversible 30-day soft delete into .trash/)."""
    if permanent:
        return apply_view_write(
            config,
            rel_path,
            view_content=None,
            base_hash=base_hash,
            view_state=NoteLifecycle.PURGED,
        )
    res, _ = trash_note(config, rel_path, base_hash=base_hash)
    return res


def restore_from_trash(
    config: VaultConfig,
    identifier: str,
    *,
    target_folder: str | None = None,
) -> NoteRecord:
    """Restore a soft-deleted note from .trash/ back to active vault storage."""
    purge_expired_trash(config)
    entry = resolve_trash_identifier(config, identifier)
    content = read_trash_content(config, entry.id)

    orig = pathlib.PurePosixPath(entry.original_path)
    if target_folder:
        folder_clean = target_folder.strip().strip("/")
        dest_rel = f"{folder_clean}/{orig.name}" if folder_clean else orig.name
    else:
        dest_rel = entry.original_path

    dest = resolve_note_path(config, dest_rel, allow_missing=True)
    # Never silently overwrite an active note occupying the same path
    if dest.exists():
        stem = orig.stem
        parent = pathlib.PurePosixPath(dest_rel).parent.as_posix()
        suffix = 2
        while True:
            cand_name = f"{stem}-restored-{suffix}.md" if suffix > 2 else f"{stem}-restored.md"
            cand_rel = f"{parent}/{cand_name}" if parent not in ("", ".") else cand_name
            cand = resolve_note_path(config, cand_rel, allow_missing=True)
            if not cand.exists():
                dest = cand
                dest_rel = cand_rel
                break
            suffix += 1

    # Ensure restored title does not collide with an existing active note
    idx = build_index(config, write=False)
    existing_titles = {n.title.casefold() for n in idx.notes}
    fm, body = parse_frontmatter(content)
    restored_title = fm.title or orig.stem
    if restored_title.casefold() in existing_titles:
        n = 2
        while f"{restored_title} ({n})".casefold() in existing_titles:
            n += 1
        restored_title = f"{restored_title} ({n})"
        if fm.present:
            new_fm = format_frontmatter(
                title=restored_title,
                tags=fm.tags,
                aliases=fm.aliases,
                created=fm.created or today_iso(),
                updated=today_iso(),
                extra=fm.extra,
            )
            content = f"{new_fm}{body}"

    write_text_atomic(dest, content)
    remove_from_trash(config, entry.id, record_tombstone=False)
    clear_purged_tombstone(config, dest_rel)
    clear_conflict(config, entry.original_path)

    rec, _ = parse_note_file(config, dest)
    update_manifest_entry(config, rec.path, title=rec.title, content=content)
    build_index(config, write=True)
    return rec


def purge_trash_item(
    config: VaultConfig,
    identifier: str,
    *,
    now: datetime.datetime | None = None,
) -> TrashEntry:
    """Permanently delete a single note from .trash/ and record a purge tombstone."""
    entry = resolve_trash_identifier(config, identifier)
    removed = remove_from_trash(config, entry.id, record_tombstone=True, reason="manual", now=now)
    update_manifest_entry(config, removed.original_path, content=None)
    return removed


def empty_trash(
    config: VaultConfig,
    *,
    expired_only: bool = False,
    now: datetime.datetime | None = None,
) -> list[TrashEntry]:
    """Permanently delete expired items or all items in .trash/."""
    if expired_only:
        purged = purge_expired_trash(config, now=now)
        if purged:
            # Refresh manifest purge tombstones
            manifest = load_manifest(config)
            if manifest:
                first_path = next(iter(manifest))
                update_manifest_entry(
                    config,
                    first_path,
                    title=manifest[first_path]["title"],
                    content=None if not (config.root / first_path).is_file() else (config.root / first_path).read_text(encoding="utf-8"),
                )
        return purged

    items, _ = load_trash_store(config)
    removed: list[TrashEntry] = []
    for tid in sorted(items.keys()):
        entry = remove_from_trash(config, tid, record_tombstone=True, reason="empty_trash", now=now)
        update_manifest_entry(config, entry.original_path, content=None)
        removed.append(entry)
    return removed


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


def batch_move_notes(
    config: VaultConfig,
    paths: list[str],
    *,
    target_folder: str,
) -> dict[str, Any]:
    """Atomically move multiple selected notes to `target_folder`, preserving links & frontmatter."""
    if not paths:
        return {"moved": [], "errors": []}
    folder_clean = target_folder.strip().strip("/")
    if not folder_clean:
        raise ValueError("Target folder cannot be empty.")

    moved: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for rel_path in paths:
        try:
            rec = archive_note(config, rel_path, target_folder=folder_clean)
            moved.append({"from": rel_path, "to": rec.path, "title": rec.title})
        except Exception as exc:
            errors.append({"path": rel_path, "error": str(exc)})
    return {"moved": moved, "errors": errors, "target_folder": folder_clean}


def batch_trash_notes(
    config: VaultConfig,
    paths: list[str],
    *,
    base_hashes: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Soft-delete multiple selected notes into .trash/ with per-note three-way conflict protection."""
    if not paths:
        return {"trashed": [], "conflicts": [], "errors": []}

    trashed: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for rel_path in paths:
        try:
            bh = base_hashes.get(rel_path) if base_hashes else None
            res, entry = trash_note(config, rel_path, base_hash=bh)
            if res.action == MergeAction.CONFLICT and res.conflict is not None:
                conflicts.append(res.conflict.to_dict())
            elif entry is not None:
                trashed.append(entry.to_dict())
        except Exception as exc:
            errors.append({"path": rel_path, "error": str(exc)})
    return {"trashed": trashed, "conflicts": conflicts, "errors": errors}


def batch_restore_trash(
    config: VaultConfig,
    trash_ids: list[str],
) -> dict[str, Any]:
    """Restore multiple soft-deleted notes from .trash/ cleanly (powers multi-select Undo)."""
    restored: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for tid in trash_ids:
        try:
            rec = restore_from_trash(config, tid)
            restored.append(rec.to_dict())
        except Exception as exc:
            errors.append({"id": tid, "error": str(exc)})
    return {"restored": restored, "errors": errors}


def vault_summary(config: VaultConfig, index: IndexBuildResult | None = None) -> dict[str, Any]:
    """Compute vault health, folder breakdown, tags, trash count, manifest drift, and conflicts."""
    trash_info = list_trash_items(config, auto_purge=True)
    idx = index or build_index(config, write=True)
    manifest = load_manifest(config)
    conflicts = load_conflicts(config)
    last_sync = load_sync_status(config)

    vault_hashes = {n.path: n.hash for n in idx.notes}
    manifest_hashes = {p: e["hash"] for p, e in manifest.items()}

    modified_since_manifest = sorted(
        p for p, h in vault_hashes.items() if p in manifest_hashes and manifest_hashes[p] != h
    )
    added_since_manifest = sorted(p for p in vault_hashes if p not in manifest_hashes)
    removed_since_manifest = sorted(p for p in manifest_hashes if p not in vault_hashes)
    pending_count = len(modified_since_manifest) + len(added_since_manifest) + len(removed_since_manifest)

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
        "trash_count": trash_info["count"],
        "trash_retention_days": trash_info["retention_days"],
        "total_words": sum(n.words for n in idx.notes),
        "folders": folder_items,
        "tags": tag_items,
        "sync": {
            "last_sync_at": last_sync.get("synced_at"),
            "pending": pending_count,
            "conflicts": len(conflicts),
            "imported": last_sync.get("imported", 0),
            "written_back": last_sync.get("written_back", 0),
        },
        "manifest": {
            "exists": config.manifest_file.is_file(),
            "tracked_count": len(manifest),
            "modified": modified_since_manifest,
            "added": added_since_manifest,
            "removed": removed_since_manifest,
            "in_sync": pending_count == 0,
        },
        "conflicts": [c.to_dict() for c in conflicts.values()],
    }
