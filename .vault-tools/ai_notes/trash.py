"""Recently Deleted (.trash/) storage with 30-day retention and purge tombstones.

Design contract (mirrored by Muse Space):
- Canonical soft-deleted Markdown lives in `.trash/<id>.md` (Obsidian-compatible;
  excluded from normal note index, search, graph, and validation).
- Metadata registry `.trash/.trash-index.json` tracks active trashed items (with
  `deleted_at` / `expires_at` = +30 days) and `purged` tombstones so three-way merge
  can distinguish a fresh creation from a stale edit against a permanently purged note.
- Expired items are automatically purged when `now >= expires_at`, writing a tombstone
  with `reason = "expired"`.
"""

from __future__ import annotations

import datetime
import math
import pathlib
import re
import uuid
from typing import Any

from .config import VaultConfig
from .models import PurgedTombstone, TrashEntry
from .parser import parse_note_text
from .storage import (
    PathSafetyError,
    hash_file,
    hash_text,
    normalize_newlines,
    read_json_safe,
    write_json_atomic,
    write_text_atomic,
)


TRASH_SCHEMA_VERSION = 1
TOMBSTONE_RETENTION_DAYS = 90
TRASH_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _utc_now(now: datetime.datetime | None = None) -> datetime.datetime:
    if now is None:
        return datetime.datetime.now(datetime.timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=datetime.timezone.utc)
    return now.astimezone(datetime.timezone.utc)


def _fmt_iso(dt: datetime.datetime) -> str:
    return dt.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value: str) -> datetime.datetime:
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def days_remaining_for(expires_at: str, *, now: datetime.datetime | None = None) -> int:
    """Compute whole remaining days (ceil, clamped >= 0) before automatic purge."""
    cur = _utc_now(now)
    try:
        exp = _parse_iso(expires_at)
    except ValueError:
        return 0
    delta_seconds = (exp - cur).total_seconds()
    if delta_seconds <= 0:
        return 0
    return int(math.ceil(delta_seconds / 86400.0))


def _trash_file(config: VaultConfig, trash_id: str) -> pathlib.Path:
    if not trash_id or not TRASH_ID_RE.match(trash_id) or ".." in trash_id:
        raise PathSafetyError(f"Invalid trash id: {trash_id!r}")
    target = (config.trash_dir / f"{trash_id}.md").resolve()
    try:
        target.relative_to(config.trash_dir.resolve())
    except ValueError as exc:
        raise PathSafetyError(f"Trash id escapes .trash directory: {trash_id!r}") from exc
    return target


def load_trash_store(
    config: VaultConfig,
) -> tuple[dict[str, TrashEntry], dict[str, PurgedTombstone]]:
    """Load active trash entries and purge tombstones from .trash/.trash-index.json."""
    raw = read_json_safe(config.trash_index_file, default={})
    if not isinstance(raw, dict):
        return {}, {}

    items: dict[str, TrashEntry] = {}
    raw_items = raw.get("items", {})
    if isinstance(raw_items, dict):
        for tid, data in raw_items.items():
            if isinstance(data, dict):
                try:
                    entry = TrashEntry.from_dict({"id": tid, **data})
                    if _trash_file(config, entry.id).is_file():
                        items[entry.id] = entry
                except (KeyError, TypeError, ValueError, PathSafetyError):
                    continue

    # Also reconcile any manually-dropped Obsidian .trash/*.md files not in index
    if config.trash_dir.is_dir():
        known_ids = set(items.keys())
        now_dt = _utc_now()
        exp_dt = now_dt + datetime.timedelta(days=config.trash_retention_days)
        for md_file in sorted(config.trash_dir.glob("*.md")):
            tid = md_file.stem
            if tid in known_ids or not TRASH_ID_RE.match(tid):
                continue
            try:
                text, digest, _ = hash_file(md_file)
                rec = parse_note_text(f"10-notes/{md_file.name}", text, content_hash=digest)
                items[tid] = TrashEntry(
                    id=tid,
                    original_path=f"10-notes/{md_file.name}",
                    title=rec.title,
                    folder="10-notes",
                    tags=rec.tags,
                    hash=digest,
                    deleted_at=_fmt_iso(now_dt),
                    expires_at=_fmt_iso(exp_dt),
                    excerpt=rec.excerpt,
                    words=rec.words,
                )
            except OSError:
                continue

    purged: dict[str, PurgedTombstone] = {}
    raw_purged = raw.get("purged", {})
    if isinstance(raw_purged, dict):
        for orig_path, data in raw_purged.items():
            if isinstance(data, dict):
                try:
                    purged[str(orig_path)] = PurgedTombstone.from_dict(
                        {"original_path": orig_path, **data}
                    )
                except (KeyError, TypeError):
                    continue

    return items, purged


def save_trash_store(
    config: VaultConfig,
    items: dict[str, TrashEntry],
    purged: dict[str, PurgedTombstone],
) -> None:
    """Persist .trash/.trash-index.json atomically (creates .trash/ only if non-empty)."""
    if not items and not purged and not config.trash_dir.exists():
        return
    config.trash_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": TRASH_SCHEMA_VERSION,
        "retention_days": config.trash_retention_days,
        "items": {k: v.to_dict() for k, v in sorted(items.items())},
        "purged": {k: v.to_dict() for k, v in sorted(purged.items())},
    }
    write_json_atomic(config.trash_index_file, payload, indent=2)


def find_trash_by_original_path(
    config: VaultConfig,
    original_path: str,
) -> TrashEntry | None:
    """Return the most recently trashed entry matching `original_path`, if any."""
    items, _ = load_trash_store(config)
    matches = [e for e in items.values() if e.original_path == original_path]
    if not matches:
        return None
    matches.sort(key=lambda e: e.deleted_at, reverse=True)
    return matches[0]


def read_trash_content(config: VaultConfig, trash_id: str) -> str:
    """Read raw Markdown content of a trashed note."""
    path = _trash_file(config, trash_id)
    if not path.is_file():
        raise FileNotFoundError(f"Trashed note not found: {trash_id}")
    text, _, _ = hash_file(path)
    return text


def put_in_trash(
    config: VaultConfig,
    *,
    original_path: str,
    content: str,
    now: datetime.datetime | None = None,
) -> TrashEntry:
    """Store a soft-deleted note inside .trash/ and register its 30-day retention window."""
    cur = _utc_now(now)
    expires = cur + datetime.timedelta(days=config.trash_retention_days)
    normalized = normalize_newlines(content)
    digest = hash_text(normalized)
    rec = parse_note_text(original_path, normalized, content_hash=digest)

    stamp = cur.strftime("%Y%m%dT%H%M%SZ")
    unique = uuid.uuid4().hex[:6]
    trash_id = f"{stamp}-{digest[:8]}-{unique}"

    config.trash_dir.mkdir(parents=True, exist_ok=True)
    write_text_atomic(_trash_file(config, trash_id), normalized)

    items, purged = load_trash_store(config)
    # Moving to trash supersedes any older purged tombstone for the same path
    purged.pop(original_path, None)
    entry = TrashEntry(
        id=trash_id,
        original_path=original_path,
        title=rec.title,
        folder=rec.folder,
        tags=rec.tags,
        hash=digest,
        deleted_at=_fmt_iso(cur),
        expires_at=_fmt_iso(expires),
        excerpt=rec.excerpt,
        words=rec.words,
    )
    items[trash_id] = entry
    save_trash_store(config, items, purged)
    return entry


def remove_from_trash(
    config: VaultConfig,
    trash_id: str,
    *,
    record_tombstone: bool,
    reason: str = "manual",
    now: datetime.datetime | None = None,
) -> TrashEntry:
    """Delete a note file from .trash/. Records a purge tombstone when permanently purged."""
    items, purged = load_trash_store(config)
    entry = items.pop(trash_id, None)
    if entry is None:
        raise FileNotFoundError(f"Trashed note not found: {trash_id}")

    tfile = _trash_file(config, trash_id)
    tfile.unlink(missing_ok=True)

    if record_tombstone:
        cur = _utc_now(now)
        purged[entry.original_path] = PurgedTombstone(
            original_path=entry.original_path,
            last_hash=entry.hash,
            purged_at=_fmt_iso(cur),
            reason=reason,
        )
    else:
        purged.pop(entry.original_path, None)

    save_trash_store(config, items, purged)
    return entry


def clear_purged_tombstone(config: VaultConfig, original_path: str) -> bool:
    """Clear a purge tombstone when a note is intentionally recreated or conflict-resolved."""
    items, purged = load_trash_store(config)
    if original_path in purged:
        del purged[original_path]
        save_trash_store(config, items, purged)
        return True
    return False


def purge_expired_trash(
    config: VaultConfig,
    *,
    now: datetime.datetime | None = None,
) -> list[TrashEntry]:
    """Permanently delete all trashed items whose retention window has elapsed."""
    cur = _utc_now(now)
    items, purged = load_trash_store(config)
    expired: list[TrashEntry] = []
    changed = False

    for tid, entry in list(items.items()):
        try:
            exp_dt = _parse_iso(entry.expires_at)
        except ValueError:
            exp_dt = cur
        if cur >= exp_dt:
            del items[tid]
            _trash_file(config, tid).unlink(missing_ok=True)
            purged[entry.original_path] = PurgedTombstone(
                original_path=entry.original_path,
                last_hash=entry.hash,
                purged_at=_fmt_iso(cur),
                reason="expired",
            )
            expired.append(entry)
            changed = True

    # Prune very old tombstones (> 90 days) so .trash-index.json stays bounded
    cutoff = cur - datetime.timedelta(days=TOMBSTONE_RETENTION_DAYS)
    for orig_path, tomb in list(purged.items()):
        try:
            if _parse_iso(tomb.purged_at) < cutoff:
                del purged[orig_path]
                changed = True
        except ValueError:
            continue

    if changed:
        save_trash_store(config, items, purged)
    return expired


def list_trash_items(
    config: VaultConfig,
    *,
    auto_purge: bool = True,
    now: datetime.datetime | None = None,
) -> dict[str, Any]:
    """Return all active trashed notes with computed days_remaining, newest first."""
    purged_now: list[TrashEntry] = []
    if auto_purge:
        purged_now = purge_expired_trash(config, now=now)
    items, purged = load_trash_store(config)
    ordered = sorted(items.values(), key=lambda e: e.deleted_at, reverse=True)
    return {
        "retention_days": config.trash_retention_days,
        "count": len(ordered),
        "auto_purged_count": len(purged_now),
        "tombstone_count": len(purged),
        "items": [e.to_dict(days_remaining=days_remaining_for(e.expires_at, now=now)) for e in ordered],
    }


def resolve_trash_identifier(config: VaultConfig, identifier: str) -> TrashEntry:
    """Resolve a trash entry by exact id, id prefix, or original_path."""
    items, _ = load_trash_store(config)
    if identifier in items:
        return items[identifier]
    by_path = [e for e in items.values() if e.original_path == identifier]
    if by_path:
        by_path.sort(key=lambda e: e.deleted_at, reverse=True)
        return by_path[0]
    prefix_matches = [e for tid, e in items.items() if tid.startswith(identifier)]
    if len(prefix_matches) == 1:
        return prefix_matches[0]
    if len(prefix_matches) > 1:
        raise ValueError(f"Ambiguous trash id prefix: {identifier!r}")
    raise FileNotFoundError(f"No trashed note matching: {identifier!r}")
