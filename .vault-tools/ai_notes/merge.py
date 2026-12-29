"""Three-way merge engine (base / vault / view), manifest, and conflict store.

Sync contract (ARCHITECTURE.md):
- Compare three versions per note: base (last sync), vault (canonical file), view (UI).
- Only one side changed -> accept that side, advance base.
- Both sides changed identically -> converged, advance base.
- Both sides changed and differ -> explicit conflict keeping both versions; never
  silently overwrite or silently diverge.
- One side deleted, other changed -> explicit conflict.
- Both deleted -> delete cleanly.
"""

from __future__ import annotations

import datetime
import difflib
import hashlib
from typing import Any

from .config import VaultConfig
from .indexer import build_index
from .models import MergeAction, MergeConflict, MergeResult
from .parser import parse_note_file
from .storage import (
    hash_file,
    hash_text,
    iter_note_paths,
    normalize_newlines,
    read_json_safe,
    resolve_note_path,
    write_json_atomic,
    write_text_atomic,
)


MANIFEST_SCHEMA_VERSION = 2


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _unified_diff(vault_content: str | None, view_content: str | None, path: str) -> str:
    a = (vault_content or "").splitlines(keepends=True)
    b = (view_content or "").splitlines(keepends=True)
    return "".join(
        difflib.unified_diff(
            a,
            b,
            fromfile=f"vault/{path}",
            tofile=f"view/{path}",
            n=3,
        )
    )


def three_way_compare(
    *,
    path: str,
    base_hash: str | None,
    vault_hash: str | None,
    view_hash: str | None,
    base_content: str | None = None,
    vault_content: str | None = None,
    view_content: str | None = None,
) -> MergeResult:
    """Pure, deterministic three-way merge state machine for a single note."""
    # Both sides absent
    if vault_hash is None and view_hash is None:
        if base_hash is None:
            return MergeResult(path=path, action=MergeAction.UNCHANGED)
        return MergeResult(path=path, action=MergeAction.DELETE_BOTH)

    # Both sides present and identical
    if vault_hash == view_hash:
        action = MergeAction.UNCHANGED if vault_hash == base_hash else MergeAction.CONVERGED
        return MergeResult(
            path=path,
            action=action,
            resolved_hash=vault_hash,
            resolved_content=vault_content if vault_content is not None else view_content,
        )

    vault_changed = vault_hash != base_hash
    view_changed = view_hash != base_hash

    # Only view changed (vault matches base)
    if not vault_changed and view_changed:
        if view_hash is None:
            return MergeResult(path=path, action=MergeAction.DELETE_VAULT)
        return MergeResult(
            path=path,
            action=MergeAction.TAKE_VIEW,
            resolved_hash=view_hash,
            resolved_content=view_content,
        )

    # Only vault changed (view matches base)
    if vault_changed and not view_changed:
        if vault_hash is None:
            return MergeResult(path=path, action=MergeAction.DELETE_VIEW)
        return MergeResult(
            path=path,
            action=MergeAction.TAKE_VAULT,
            resolved_hash=vault_hash,
            resolved_content=vault_content,
        )

    # Both sides changed and differ (includes create-create, edit-edit, edit-delete)
    if vault_hash is None and view_hash is not None:
        reason = "deleted in vault, modified in view"
    elif view_hash is None and vault_hash is not None:
        reason = "modified in vault, deleted in view"
    elif base_hash is None:
        reason = "created independently in both vault and view with differing content"
    else:
        reason = "modified independently in both vault and view"

    conflict = MergeConflict(
        path=path,
        reason=reason,
        base_hash=base_hash,
        vault_hash=vault_hash,
        view_hash=view_hash,
        base_content=base_content,
        vault_content=vault_content,
        view_content=view_content,
        detected_at=_utc_now(),
        diff=_unified_diff(vault_content, view_content, path),
    )
    return MergeResult(path=path, action=MergeAction.CONFLICT, conflict=conflict)


def _base_snapshot_file(config: VaultConfig, rel_path: str):
    key = hashlib.sha256(rel_path.encode("utf-8")).hexdigest()[:24]
    return config.bases_dir / f"{key}.md"


def save_base_snapshot(config: VaultConfig, rel_path: str, content: str) -> None:
    """Persist last-synced base content so conflicts can show full 3-way ancestry."""
    write_text_atomic(_base_snapshot_file(config, rel_path), content)


def load_base_snapshot(config: VaultConfig, rel_path: str) -> str | None:
    snap = _base_snapshot_file(config, rel_path)
    if not snap.is_file():
        return None
    try:
        return normalize_newlines(snap.read_text(encoding="utf-8"))
    except OSError:
        return None


def delete_base_snapshot(config: VaultConfig, rel_path: str) -> None:
    snap = _base_snapshot_file(config, rel_path)
    try:
        snap.unlink(missing_ok=True)
    except OSError:
        pass


def load_manifest(config: VaultConfig) -> dict[str, dict[str, str]]:
    """Read .vault-manifest.json returning {rel_path: {title, hash}}."""
    raw = read_json_safe(config.manifest_file, default={})
    if not isinstance(raw, dict):
        return {}
    notes = raw.get("notes")
    if not isinstance(notes, dict):
        return {}
    out: dict[str, dict[str, str]] = {}
    for rel_path, entry in notes.items():
        if isinstance(entry, dict) and "hash" in entry:
            out[str(rel_path)] = {
                "title": str(entry.get("title", "")),
                "hash": str(entry["hash"]),
            }
    return out


def write_manifest(config: VaultConfig, *, save_snapshots: bool = True) -> dict[str, dict[str, str]]:
    """Generate .vault-manifest.json from current canonical vault files."""
    data: dict[str, dict[str, str]] = {}
    for note_path in iter_note_paths(config):
        rec, _ = parse_note_file(config, note_path)
        data[rec.path] = {"title": rec.title, "hash": rec.hash}
        if save_snapshots:
            text, _, _ = hash_file(note_path)
            save_base_snapshot(config, rec.path, text)

    payload = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "generated_at": _utc_now(),
        "count": len(data),
        "notes": data,
    }
    write_json_atomic(config.manifest_file, payload, indent=2)
    return data


def update_manifest_entry(
    config: VaultConfig,
    rel_path: str,
    *,
    title: str | None = None,
    content: str | None = None,
) -> None:
    """Update or remove a single note's base entry in .vault-manifest.json."""
    current = load_manifest(config)
    if content is None:
        current.pop(rel_path, None)
        delete_base_snapshot(config, rel_path)
    else:
        digest = hash_text(content)
        current[rel_path] = {"title": title or current.get(rel_path, {}).get("title", ""), "hash": digest}
        save_base_snapshot(config, rel_path, content)
    payload = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "generated_at": _utc_now(),
        "count": len(current),
        "notes": dict(sorted(current.items())),
    }
    write_json_atomic(config.manifest_file, payload, indent=2)


def load_conflicts(config: VaultConfig) -> dict[str, MergeConflict]:
    """Load persisted unresolved conflicts from .vault-state/conflicts.json."""
    raw = read_json_safe(config.conflicts_file, default={})
    if not isinstance(raw, dict):
        return {}
    entries = raw.get("conflicts", {})
    if not isinstance(entries, dict):
        return {}
    out: dict[str, MergeConflict] = {}
    for rel_path, data in entries.items():
        if isinstance(data, dict):
            try:
                out[str(rel_path)] = MergeConflict.from_dict(data)
            except (KeyError, TypeError):
                continue
    return out


def save_conflicts(config: VaultConfig, conflicts: dict[str, MergeConflict]) -> None:
    """Persist unresolved conflicts atomically."""
    payload = {
        "updated_at": _utc_now(),
        "count": len(conflicts),
        "conflicts": {k: v.to_dict() for k, v in sorted(conflicts.items())},
    }
    write_json_atomic(config.conflicts_file, payload, indent=2)


def record_conflict(config: VaultConfig, conflict: MergeConflict) -> None:
    conflicts = load_conflicts(config)
    conflicts[conflict.path] = conflict
    save_conflicts(config, conflicts)


def clear_conflict(config: VaultConfig, rel_path: str) -> bool:
    conflicts = load_conflicts(config)
    if rel_path in conflicts:
        del conflicts[rel_path]
        save_conflicts(config, conflicts)
        return True
    return False


def apply_view_write(
    config: VaultConfig,
    rel_path: str,
    *,
    view_content: str | None,
    base_hash: str | None,
    title_hint: str | None = None,
) -> MergeResult:
    """Execute a three-way-safe write (or delete when view_content is None) from a View.

    If the canonical file on disk moved away from `base_hash` and differs from `view_content`,
    the canonical file is NOT overwritten; an explicit MergeConflict is stored and returned.
    """
    target = resolve_note_path(config, rel_path, allow_missing=True)
    rel_posix = target.relative_to(config.root).as_posix()

    vault_content: str | None = None
    vault_hash: str | None = None
    if target.is_file():
        vault_content, vault_hash, _ = hash_file(target)

    normalized_view = normalize_newlines(view_content) if view_content is not None else None
    view_hash = hash_text(normalized_view) if normalized_view is not None else None
    base_content = load_base_snapshot(config, rel_posix)

    result = three_way_compare(
        path=rel_posix,
        base_hash=base_hash,
        vault_hash=vault_hash,
        view_hash=view_hash,
        base_content=base_content,
        vault_content=vault_content,
        view_content=normalized_view,
    )

    if result.action == MergeAction.CONFLICT and result.conflict is not None:
        record_conflict(config, result.conflict)
        return result

    if result.action == MergeAction.TAKE_VIEW and normalized_view is not None:
        write_text_atomic(target, normalized_view)
        rec, _ = parse_note_file(config, target)
        update_manifest_entry(config, rel_posix, title=title_hint or rec.title, content=normalized_view)
        clear_conflict(config, rel_posix)
        build_index(config, write=True)
        return result

    if result.action == MergeAction.DELETE_VAULT:
        if target.is_file():
            target.unlink()
        update_manifest_entry(config, rel_posix, content=None)
        clear_conflict(config, rel_posix)
        build_index(config, write=True)
        return result

    if result.action in (MergeAction.CONVERGED, MergeAction.UNCHANGED):
        if vault_content is not None:
            rec, _ = parse_note_file(config, target)
            update_manifest_entry(config, rel_posix, title=rec.title, content=vault_content)
        clear_conflict(config, rel_posix)
        return result

    if result.action == MergeAction.DELETE_BOTH:
        update_manifest_entry(config, rel_posix, content=None)
        clear_conflict(config, rel_posix)
        return result

    return result


def reconcile_vault_with_view(
    config: VaultConfig,
    view_notes: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Reconcile a batch of view states against manifest base & canonical vault files.

    `view_notes` maps rel_path -> {"content": str | None, "base_hash": str | None}.
    Returns a structured sync summary with applied changes and conflicts.
    """
    manifest = load_manifest(config)
    vault_files: dict[str, tuple[str, str]] = {}
    for note_path in iter_note_paths(config):
        rel = note_path.relative_to(config.root).as_posix()
        text, digest, _ = hash_file(note_path)
        vault_files[rel] = (text, digest)

    all_paths = sorted(set(manifest.keys()) | set(vault_files.keys()) | set(view_notes.keys()))
    results: list[MergeResult] = []
    conflicts_found: list[MergeConflict] = []

    for rel_path in all_paths:
        base_entry = manifest.get(rel_path)
        manifest_base_hash = base_entry["hash"] if base_entry else None
        v_entry = view_notes.get(rel_path)

        if v_entry is not None:
            base_hash = v_entry.get("base_hash", manifest_base_hash)
            view_content = v_entry.get("content")
            res = apply_view_write(
                config,
                rel_path,
                view_content=view_content,
                base_hash=base_hash,
            )
            results.append(res)
            if res.conflict:
                conflicts_found.append(res.conflict)
        else:
            # Note not touched by view payload; check vault vs manifest base
            vault_pair = vault_files.get(rel_path)
            vault_hash = vault_pair[1] if vault_pair else None
            vault_content = vault_pair[0] if vault_pair else None
            res = three_way_compare(
                path=rel_path,
                base_hash=manifest_base_hash,
                vault_hash=vault_hash,
                view_hash=manifest_base_hash,
                base_content=load_base_snapshot(config, rel_path),
                vault_content=vault_content,
                view_content=load_base_snapshot(config, rel_path),
            )
            results.append(res)

    return {
        "reconciled_at": _utc_now(),
        "total": len(results),
        "conflict_count": len(conflicts_found),
        "results": [r.to_dict() for r in results],
    }


def resolve_conflict(
    config: VaultConfig,
    rel_path: str,
    *,
    strategy: str,
    merged_content: str | None = None,
) -> dict[str, Any]:
    """Resolve an explicit conflict using strategy: 'vault' | 'view' | 'merged'."""
    conflicts = load_conflicts(config)
    conflict = conflicts.get(rel_path)
    if conflict is None:
        raise KeyError(f"No active conflict for {rel_path}")

    target = resolve_note_path(config, rel_path, allow_missing=True)

    if strategy == "vault":
        chosen = conflict.vault_content
    elif strategy == "view":
        chosen = conflict.view_content
    elif strategy == "merged":
        if merged_content is None:
            raise ValueError("merged_content is required when strategy='merged'")
        chosen = normalize_newlines(merged_content)
    else:
        raise ValueError(f"Invalid conflict resolution strategy: {strategy!r}")

    if chosen is None:
        if target.is_file():
            target.unlink()
        update_manifest_entry(config, rel_path, content=None)
        final_hash = None
    else:
        write_text_atomic(target, chosen)
        rec, _ = parse_note_file(config, target)
        update_manifest_entry(config, rel_path, title=rec.title, content=chosen)
        final_hash = rec.hash

    clear_conflict(config, rel_path)
    build_index(config, write=True)
    return {
        "path": rel_path,
        "strategy": strategy,
        "resolved_hash": final_hash,
        "deleted": chosen is None,
    }
