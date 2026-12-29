"""Three-way merge engine (base / vault / view), manifest, trash lifecycle, and conflict store.

Sync contract (ARCHITECTURE.md — mirrored by Muse Space):
Each note has a lifecycle state in {active, trashed, purged, absent} plus canonical content hash.
- Vault == View -> UNCHANGED (if == base) or CONVERGED (advance base).
- Only one side changed -> apply that side's edit, soft-delete (trash), restore, or purge.
- Both sides changed and differ -> EXPLICIT CONFLICT preserving both versions in
  `.vault-state/conflicts.json`, never silently overwriting or silently discarding:
  - Edit vs Edit -> conflict
  - Soft-delete (trash) vs Edit -> conflict (preserves both versions)
  - Permanent purge (manual or 30-day expiry) vs Edit -> conflict (preserves edited content
    so user explicitly chooses Restore Edited Version or Confirm Permanent Delete)
  - Permanent purge vs Restore -> conflict
  - Brand-new creation (base=None) at a previously purged path -> clean create (clears tombstone)
"""

from __future__ import annotations

import datetime
import difflib
import hashlib
from typing import Any

from .config import VaultConfig
from .indexer import build_index
from .models import MergeAction, MergeConflict, MergeResult, NoteLifecycle
from .parser import parse_note_file
from .storage import (
    hash_file,
    hash_text,
    is_system_file,
    iter_note_paths,
    normalize_newlines,
    read_json_safe,
    resolve_note_path,
    write_json_atomic,
    write_text_atomic,
)
from .trash import (
    clear_purged_tombstone,
    find_trash_by_original_path,
    load_trash_store,
    purge_expired_trash,
    put_in_trash,
    read_trash_content,
    remove_from_trash,
)


MANIFEST_SCHEMA_VERSION = 3


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _infer_state(state: NoteLifecycle | str | None, content_hash: str | None) -> NoteLifecycle:
    if isinstance(state, NoteLifecycle):
        return state
    if isinstance(state, str):
        return NoteLifecycle(state)
    return NoteLifecycle.ACTIVE if content_hash is not None else NoteLifecycle.ABSENT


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


def _conflict_reason(
    base_state: NoteLifecycle,
    vault_state: NoteLifecycle,
    view_state: NoteLifecycle,
) -> str:
    if vault_state == NoteLifecycle.TRASHED and view_state == NoteLifecycle.ACTIVE:
        return "moved to trash in vault, modified in view"
    if view_state == NoteLifecycle.TRASHED and vault_state == NoteLifecycle.ACTIVE:
        return "modified in vault, moved to trash in view"
    if vault_state == NoteLifecycle.PURGED and view_state == NoteLifecycle.ACTIVE:
        if base_state == NoteLifecycle.TRASHED:
            return "permanently deleted in vault, restored in view"
        return "permanently deleted in vault, modified in view"
    if view_state == NoteLifecycle.PURGED and vault_state == NoteLifecycle.ACTIVE:
        if base_state == NoteLifecycle.TRASHED:
            return "restored in vault, permanently deleted in view"
        return "modified in vault, permanently deleted in view"
    if vault_state == NoteLifecycle.PURGED and view_state == NoteLifecycle.TRASHED:
        return "permanently deleted in vault, still trashed in view"
    if view_state == NoteLifecycle.PURGED and vault_state == NoteLifecycle.TRASHED:
        return "still trashed in vault, permanently deleted in view"
    if vault_state == NoteLifecycle.ABSENT and view_state == NoteLifecycle.ACTIVE:
        return "deleted in vault, modified in view"
    if view_state == NoteLifecycle.ABSENT and vault_state == NoteLifecycle.ACTIVE:
        return "modified in vault, deleted in view"
    if base_state == NoteLifecycle.ABSENT:
        return "created independently in both vault and view with differing content"
    return "modified independently in both vault and view"


def three_way_compare(
    *,
    path: str,
    base_hash: str | None,
    vault_hash: str | None,
    view_hash: str | None,
    base_content: str | None = None,
    vault_content: str | None = None,
    view_content: str | None = None,
    base_state: NoteLifecycle | str | None = None,
    vault_state: NoteLifecycle | str | None = None,
    view_state: NoteLifecycle | str | None = None,
) -> MergeResult:
    """Pure, deterministic 4-state three-way merge state machine for a single note."""
    b_state = _infer_state(base_state, base_hash)
    v_state = _infer_state(vault_state, vault_hash)
    w_state = _infer_state(view_state, view_hash)

    b_hash = base_hash if b_state in (NoteLifecycle.ACTIVE, NoteLifecycle.TRASHED) else None
    v_hash = vault_hash if v_state in (NoteLifecycle.ACTIVE, NoteLifecycle.TRASHED) else None
    w_hash = view_hash if w_state in (NoteLifecycle.ACTIVE, NoteLifecycle.TRASHED) else None

    gone = (NoteLifecycle.ABSENT, NoteLifecycle.PURGED)

    # Both sides gone (absent or purged)
    if v_state in gone and w_state in gone:
        if b_state in gone:
            return MergeResult(path=path, action=MergeAction.UNCHANGED)
        return MergeResult(path=path, action=MergeAction.DELETE_BOTH)

    # Brand-new creation at a previously purged path (no prior base!)
    if b_state in gone and b_hash is None:
        if v_state == NoteLifecycle.PURGED and w_state == NoteLifecycle.ACTIVE:
            return MergeResult(
                path=path,
                action=MergeAction.TAKE_VIEW,
                resolved_hash=w_hash,
                resolved_content=view_content,
            )
        if w_state == NoteLifecycle.PURGED and v_state == NoteLifecycle.ACTIVE:
            return MergeResult(
                path=path,
                action=MergeAction.TAKE_VAULT,
                resolved_hash=v_hash,
                resolved_content=vault_content,
            )

    b_sig = (b_state, b_hash)
    v_sig = (v_state, v_hash)
    w_sig = (w_state, w_hash)

    # Both sides match in lifecycle state and hash
    if v_sig == w_sig:
        action = MergeAction.UNCHANGED if v_sig == b_sig else MergeAction.CONVERGED
        return MergeResult(
            path=path,
            action=action,
            resolved_hash=v_hash,
            resolved_content=vault_content if vault_content is not None else view_content,
        )

    vault_changed = v_sig != b_sig
    view_changed = w_sig != b_sig

    # Only view changed (vault still matches base)
    if not vault_changed and view_changed:
        if w_state == NoteLifecycle.TRASHED:
            return MergeResult(
                path=path,
                action=MergeAction.TRASH_VAULT,
                resolved_hash=w_hash or v_hash,
                resolved_content=view_content if view_content is not None else vault_content,
            )
        if w_state == NoteLifecycle.ACTIVE:
            act = MergeAction.RESTORE_VAULT if b_state == NoteLifecycle.TRASHED else MergeAction.TAKE_VIEW
            return MergeResult(
                path=path,
                action=act,
                resolved_hash=w_hash,
                resolved_content=view_content,
            )
        return MergeResult(path=path, action=MergeAction.DELETE_VAULT)

    # Only vault changed (view still matches base)
    if vault_changed and not view_changed:
        if v_state == NoteLifecycle.TRASHED:
            return MergeResult(
                path=path,
                action=MergeAction.TRASH_VIEW,
                resolved_hash=v_hash,
                resolved_content=vault_content,
            )
        if v_state == NoteLifecycle.ACTIVE:
            act = MergeAction.RESTORE_VIEW if b_state == NoteLifecycle.TRASHED else MergeAction.TAKE_VAULT
            return MergeResult(
                path=path,
                action=act,
                resolved_hash=v_hash,
                resolved_content=vault_content,
            )
        return MergeResult(path=path, action=MergeAction.DELETE_VIEW)

    # Both sides changed and differ -> EXPLICIT CONFLICT preserving both versions
    conflict = MergeConflict(
        path=path,
        reason=_conflict_reason(b_state, v_state, w_state),
        base_hash=b_hash,
        vault_hash=v_hash,
        view_hash=w_hash,
        base_content=base_content,
        vault_content=vault_content,
        view_content=view_content,
        detected_at=_utc_now(),
        diff=_unified_diff(vault_content, view_content, path),
        base_state=b_state.value,
        vault_state=v_state.value,
        view_state=w_state.value,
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
    """Read active note entries from .vault-manifest.json returning {rel_path: {title, hash}}."""
    raw = read_json_safe(config.manifest_file, default={})
    if not isinstance(raw, dict):
        return {}
    notes = raw.get("notes")
    if not isinstance(notes, dict):
        return {}
    out: dict[str, dict[str, str]] = {}
    for rel_path, entry in notes.items():
        if is_system_file(config, str(rel_path)):
            continue
        if isinstance(entry, dict) and "hash" in entry:
            out[str(rel_path)] = {
                "title": str(entry.get("title", "")),
                "hash": str(entry["hash"]),
            }
    return out


def _serialize_manifest(
    config: VaultConfig,
    active_notes: dict[str, dict[str, str]],
) -> dict[str, Any]:
    trash_items, purged = load_trash_store(config)
    trash_map = {
        entry.original_path: {
            "id": entry.id,
            "title": entry.title,
            "hash": entry.hash,
            "deleted_at": entry.deleted_at,
            "expires_at": entry.expires_at,
        }
        for entry in sorted(trash_items.values(), key=lambda e: e.original_path)
    }
    purged_map = {k: v.to_dict() for k, v in sorted(purged.items())}
    payload: dict[str, Any] = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "generated_at": _utc_now(),
        "count": len(active_notes),
        "notes": dict(sorted(active_notes.items())),
    }
    if trash_map:
        payload["trash"] = trash_map
    if purged_map:
        payload["purged"] = purged_map
    return payload


def write_manifest(config: VaultConfig, *, save_snapshots: bool = True) -> dict[str, dict[str, str]]:
    """Generate .vault-manifest.json from current canonical vault + trash state."""
    purge_expired_trash(config)
    data: dict[str, dict[str, str]] = {}
    for note_path in iter_note_paths(config):
        rec, _ = parse_note_file(config, note_path)
        data[rec.path] = {"title": rec.title, "hash": rec.hash}
        if save_snapshots:
            text, _, _ = hash_file(note_path)
            save_base_snapshot(config, rec.path, text)

    write_json_atomic(config.manifest_file, _serialize_manifest(config, data), indent=2)
    return data


def update_manifest_entry(
    config: VaultConfig,
    rel_path: str,
    *,
    title: str | None = None,
    content: str | None = None,
) -> None:
    """Update or remove a single note's active base entry in .vault-manifest.json."""
    current = load_manifest(config)
    if content is None:
        current.pop(rel_path, None)
        delete_base_snapshot(config, rel_path)
    else:
        digest = hash_text(content)
        current[rel_path] = {
            "title": title or current.get(rel_path, {}).get("title", ""),
            "hash": digest,
        }
        save_base_snapshot(config, rel_path, content)
    write_json_atomic(config.manifest_file, _serialize_manifest(config, current), indent=2)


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


def _inspect_vault_side(
    config: VaultConfig,
    rel_posix: str,
) -> tuple[NoteLifecycle, str | None, str | None, str | None]:
    """Return (lifecycle, hash, content, trash_id) for `rel_posix` on the vault side."""
    target = config.root / rel_posix
    if target.is_file():
        text, digest, _ = hash_file(target)
        return NoteLifecycle.ACTIVE, digest, text, None

    trashed = find_trash_by_original_path(config, rel_posix)
    if trashed is not None:
        text = read_trash_content(config, trashed.id)
        return NoteLifecycle.TRASHED, trashed.hash, text, trashed.id

    _, purged = load_trash_store(config)
    if rel_posix in purged:
        return NoteLifecycle.PURGED, None, None, None

    return NoteLifecycle.ABSENT, None, None, None


def apply_view_write(
    config: VaultConfig,
    rel_path: str,
    *,
    view_content: str | None,
    base_hash: str | None,
    base_state: NoteLifecycle | str | None = None,
    view_state: NoteLifecycle | str | None = None,
    title_hint: str | None = None,
) -> MergeResult:
    """Execute a three-way-safe write, soft-delete (trash), restore, or purge from a View.

    If the canonical vault side moved away from `(base_state, base_hash)` and differs
    from the view change, the canonical vault is NOT overwritten; an explicit
    MergeConflict preserving both versions is stored and returned.
    """
    purge_expired_trash(config)
    if is_system_file(config, rel_path):
        # System documents (INDEX.md, ARCHITECTURE.md) never participate in user sync;
        # ignore edits/deletions cleanly without creating, deleting, or conflicting.
        return MergeResult(path=rel_path.replace("\\", "/").strip("/"), action=MergeAction.UNCHANGED)
    target = resolve_note_path(config, rel_path, allow_missing=True)
    rel_posix = target.relative_to(config.root).as_posix()

    vault_lifecycle, vault_hash, vault_content, vault_trash_id = _inspect_vault_side(config, rel_posix)

    normalized_view = normalize_newlines(view_content) if view_content is not None else None
    view_hash = hash_text(normalized_view) if normalized_view is not None else None

    resolved_view_state = _infer_state(view_state, view_hash)
    if resolved_view_state == NoteLifecycle.TRASHED and view_hash is None:
        # Soft-delete request without passing full body uses base_hash / vault_hash
        view_hash = base_hash or vault_hash
        normalized_view = vault_content

    resolved_base_state = _infer_state(base_state, base_hash)
    base_content = load_base_snapshot(config, rel_posix)

    result = three_way_compare(
        path=rel_posix,
        base_hash=base_hash,
        vault_hash=vault_hash,
        view_hash=view_hash,
        base_content=base_content,
        vault_content=vault_content,
        view_content=normalized_view,
        base_state=resolved_base_state,
        vault_state=vault_lifecycle,
        view_state=resolved_view_state,
    )

    if result.action == MergeAction.CONFLICT and result.conflict is not None:
        record_conflict(config, result.conflict)
        return result

    if result.action in (MergeAction.TAKE_VIEW, MergeAction.RESTORE_VAULT) and normalized_view is not None:
        if vault_trash_id is not None:
            remove_from_trash(config, vault_trash_id, record_tombstone=False)
        clear_purged_tombstone(config, rel_posix)
        write_text_atomic(target, normalized_view)
        rec, _ = parse_note_file(config, target)
        update_manifest_entry(config, rel_posix, title=title_hint or rec.title, content=normalized_view)
        clear_conflict(config, rel_posix)
        build_index(config, write=True)
        return result

    if result.action == MergeAction.TRASH_VAULT:
        content_to_trash = vault_content if vault_content is not None else normalized_view
        if content_to_trash is not None:
            put_in_trash(config, original_path=rel_posix, content=content_to_trash)
        if target.is_file():
            target.unlink()
        update_manifest_entry(config, rel_posix, content=None)
        clear_conflict(config, rel_posix)
        build_index(config, write=True)
        return result

    if result.action == MergeAction.DELETE_VAULT:
        if vault_trash_id is not None:
            remove_from_trash(config, vault_trash_id, record_tombstone=True, reason="manual")
        elif target.is_file():
            # Direct permanent delete outside trash still leaves a tombstone via temp trash entry
            content_old, _, _ = hash_file(target)
            entry = put_in_trash(config, original_path=rel_posix, content=content_old)
            remove_from_trash(config, entry.id, record_tombstone=True, reason="manual")
            target.unlink()
        update_manifest_entry(config, rel_posix, content=None)
        clear_conflict(config, rel_posix)
        build_index(config, write=True)
        return result

    if result.action in (MergeAction.CONVERGED, MergeAction.UNCHANGED):
        if vault_lifecycle == NoteLifecycle.ACTIVE and vault_content is not None:
            rec, _ = parse_note_file(config, target)
            update_manifest_entry(config, rel_posix, title=rec.title, content=vault_content)
        elif vault_lifecycle == NoteLifecycle.TRASHED:
            update_manifest_entry(config, rel_posix, content=None)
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
    """Reconcile a batch of view states against manifest base & canonical vault + trash.

    `view_notes` maps rel_path -> {
        "content": str | None,
        "base_hash": str | None,
        "base_state": "active" | "trashed" | "purged" | "absent" (optional),
        "state": "active" | "trashed" | "purged" | "absent" (optional),
    }.
    """
    purge_expired_trash(config)
    manifest = load_manifest(config)
    trash_items, purged = load_trash_store(config)
    vault_active = {p.relative_to(config.root).as_posix() for p in iter_note_paths(config)}
    vault_trashed = {e.original_path for e in trash_items.values()}

    all_paths = sorted(
        p
        for p in (set(manifest.keys()) | vault_active | vault_trashed | set(purged.keys()) | set(view_notes.keys()))
        if not is_system_file(config, p)
    )
    ignored_system = sorted(p for p in view_notes.keys() if is_system_file(config, p))
    results: list[MergeResult] = []
    conflicts_found: list[MergeConflict] = []

    for rel_path in all_paths:
        base_entry = manifest.get(rel_path)
        manifest_base_hash = base_entry["hash"] if base_entry else None
        v_entry = view_notes.get(rel_path)

        if v_entry is not None:
            base_hash = v_entry.get("base_hash", manifest_base_hash)
            res = apply_view_write(
                config,
                rel_path,
                view_content=v_entry.get("content"),
                base_hash=base_hash,
                base_state=v_entry.get("base_state"),
                view_state=v_entry.get("state"),
            )
            results.append(res)
            if res.conflict:
                conflicts_found.append(res.conflict)
        else:
            v_lifecycle, v_hash, v_content, _ = _inspect_vault_side(config, rel_path)
            b_state = NoteLifecycle.ACTIVE if manifest_base_hash else NoteLifecycle.ABSENT
            res = three_way_compare(
                path=rel_path,
                base_hash=manifest_base_hash,
                vault_hash=v_hash,
                view_hash=manifest_base_hash,
                base_content=load_base_snapshot(config, rel_path),
                vault_content=v_content,
                view_content=load_base_snapshot(config, rel_path),
                base_state=b_state,
                vault_state=v_lifecycle,
                view_state=b_state,
            )
            results.append(res)

    return {
        "reconciled_at": _utc_now(),
        "total": len(results),
        "conflict_count": len(conflicts_found),
        "ignored_system_files": ignored_system,
        "results": [r.to_dict() for r in results],
    }


def load_sync_status(config: VaultConfig) -> dict[str, Any]:
    """Read last-sync telemetry from .vault-state/sync-status.json."""
    raw = read_json_safe(config.sync_status_file, default={})
    return raw if isinstance(raw, dict) else {}


def sync_now(config: VaultConfig) -> dict[str, Any]:
    """Reconcile canonical vault files + .trash/ against .vault-manifest.json immediately.

    Advances the manifest for every clean (non-conflicted) change while preserving
    active conflicts untouched, returning truthful imported / updated / removed /
    written_back / conflict counts.
    """
    purge_expired_trash(config)
    idx = build_index(config, write=True)
    manifest = load_manifest(config)
    conflicts = load_conflicts(config)

    vault_hashes = {n.path: n.hash for n in idx.notes}
    manifest_hashes = {p: e["hash"] for p, e in manifest.items()}

    added = [p for p in vault_hashes if p not in manifest_hashes and p not in conflicts]
    modified = [
        p
        for p, h in vault_hashes.items()
        if p in manifest_hashes and manifest_hashes[p] != h and p not in conflicts
    ]
    removed = [p for p in manifest_hashes if p not in vault_hashes and p not in conflicts]

    # Advance manifest cleanly for every non-conflicted note
    next_manifest = dict(manifest)
    by_path = {n.path: n for n in idx.notes}
    for p in added + modified:
        rec = by_path[p]
        text, _, _ = hash_file(config.root / p)
        next_manifest[p] = {"title": rec.title, "hash": rec.hash}
        save_base_snapshot(config, p, text)
    for p in removed:
        next_manifest.pop(p, None)
        delete_base_snapshot(config, p)

    write_json_atomic(config.manifest_file, _serialize_manifest(config, next_manifest), indent=2)

    synced_at = _utc_now()
    imported_count = len(added) + len(modified)
    written_back_count = len(removed)
    status_payload = {
        "synced_at": synced_at,
        "imported": imported_count,
        "added": len(added),
        "updated": len(modified),
        "removed": len(removed),
        "written_back": written_back_count,
        "conflicts": len(conflicts),
        "pending": len(conflicts),
    }
    write_json_atomic(config.sync_status_file, status_payload, indent=2)
    return status_payload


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
    existing_trash = find_trash_by_original_path(config, rel_path)

    if strategy == "vault":
        chosen_state = NoteLifecycle(conflict.vault_state)
        chosen_content = conflict.vault_content
    elif strategy == "view":
        chosen_state = NoteLifecycle(conflict.view_state)
        chosen_content = conflict.view_content
    elif strategy == "merged":
        if merged_content is None:
            raise ValueError("merged_content is required when strategy='merged'")
        chosen_state = NoteLifecycle.ACTIVE
        chosen_content = normalize_newlines(merged_content)
    else:
        raise ValueError(f"Invalid conflict resolution strategy: {strategy!r}")

    final_hash: str | None = None
    trashed_entry_id: str | None = None

    if chosen_state == NoteLifecycle.TRASHED:
        content_to_trash = chosen_content or conflict.vault_content or conflict.view_content
        if existing_trash is None and content_to_trash is not None:
            entry = put_in_trash(config, original_path=rel_path, content=content_to_trash)
            trashed_entry_id = entry.id
            final_hash = entry.hash
        elif existing_trash is not None:
            trashed_entry_id = existing_trash.id
            final_hash = existing_trash.hash
        if target.is_file():
            target.unlink()
        update_manifest_entry(config, rel_path, content=None)
    elif chosen_state in (NoteLifecycle.PURGED, NoteLifecycle.ABSENT) or chosen_content is None:
        if existing_trash is not None:
            remove_from_trash(config, existing_trash.id, record_tombstone=True, reason="conflict_resolved")
        elif target.is_file():
            text_old, _, _ = hash_file(target)
            entry = put_in_trash(config, original_path=rel_path, content=text_old)
            remove_from_trash(config, entry.id, record_tombstone=True, reason="conflict_resolved")
            target.unlink()
        update_manifest_entry(config, rel_path, content=None)
    else:
        if existing_trash is not None:
            remove_from_trash(config, existing_trash.id, record_tombstone=False)
        clear_purged_tombstone(config, rel_path)
        write_text_atomic(target, chosen_content)
        rec, _ = parse_note_file(config, target)
        update_manifest_entry(config, rel_path, title=rec.title, content=chosen_content)
        final_hash = rec.hash

    clear_conflict(config, rel_path)
    build_index(config, write=True)
    return {
        "path": rel_path,
        "strategy": strategy,
        "state": chosen_state.value,
        "resolved_hash": final_hash,
        "trash_id": trashed_entry_id,
        "deleted": chosen_state in (NoteLifecycle.PURGED, NoteLifecycle.ABSENT, NoteLifecycle.TRASHED),
    }
