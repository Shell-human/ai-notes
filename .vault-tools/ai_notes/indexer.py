"""Single-pass, stat + hash cached incremental vault indexer."""

from __future__ import annotations

import datetime
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from .config import VaultConfig
from .models import GraphEdge, NoteRecord
from .parser import parse_note_file
from .storage import hash_file, iter_note_paths, read_json_safe, write_json_atomic


INDEX_SCHEMA_VERSION = 2


@dataclass(frozen=True)
class IndexBuildResult:
    """Structured result of an index build."""

    built_at: str
    notes: tuple[NoteRecord, ...]
    edges: tuple[GraphEdge, ...]
    broken_links: tuple[GraphEdge, ...]
    backlinks: dict[str, tuple[str, ...]]
    tags: dict[str, tuple[str, ...]]
    folders: dict[str, int]
    orphans: tuple[str, ...]
    changed_count: int
    elapsed_ms: float

    def to_index_json(self) -> dict[str, Any]:
        return {
            "schema_version": INDEX_SCHEMA_VERSION,
            "built_at": self.built_at,
            "count": len(self.notes),
            "notes": [n.to_dict() for n in self.notes],
            "edges": [e.to_dict() for e in self.edges],
            "broken_links": [b.to_dict() for b in self.broken_links],
            "backlinks": {k: list(v) for k, v in self.backlinks.items()},
            "tags": {k: list(v) for k, v in self.tags.items()},
            "folders": dict(self.folders),
            "orphans": list(self.orphans),
        }


def build_title_lookup(records: list[NoteRecord] | tuple[NoteRecord, ...]) -> dict[str, str]:
    """Map every canonical title and alias to its canonical title."""
    lookup: dict[str, str] = {}
    for note in records:
        lookup[note.title] = note.title
    for note in records:
        for alias in note.aliases:
            if alias not in lookup:
                lookup[alias] = note.title
    return lookup


def build_index(
    config: VaultConfig,
    *,
    write: bool = True,
    verify_hashes: bool = False,
) -> IndexBuildResult:
    """Build or incrementally refresh .vault-index.json."""
    t0 = time.perf_counter()
    old_by_path: dict[str, NoteRecord] = {}
    cached = read_json_safe(config.index_file)
    if isinstance(cached, dict) and cached.get("schema_version") == INDEX_SCHEMA_VERSION:
        for item in cached.get("notes", []):
            try:
                rec = NoteRecord.from_dict(item)
                old_by_path[rec.path] = rec
            except (KeyError, TypeError, ValueError):
                continue

    records: list[NoteRecord] = []
    changed = 0

    for note_path in iter_note_paths(config):
        rel_posix = note_path.relative_to(config.root).as_posix()
        stat = note_path.stat()
        prev = old_by_path.get(rel_posix)

        if (
            prev is not None
            and not verify_hashes
            and prev.mtime_ns == stat.st_mtime_ns
            and prev.size == stat.st_size
        ):
            records.append(prev)
            continue

        if prev is not None:
            _, current_hash, _ = hash_file(note_path)
            if current_hash == prev.hash:
                # Content unchanged (e.g. touch/checkout); refresh stat fields only
                refreshed = NoteRecord(
                    **{**prev.__dict__, "mtime_ns": stat.st_mtime_ns, "size": stat.st_size}
                )
                records.append(refreshed)
                continue

        rec, _ = parse_note_file(config, note_path)
        records.append(rec)
        changed += 1

    lookup = build_title_lookup(records)
    edges: list[GraphEdge] = []
    broken: list[GraphEdge] = []
    backlinks_map: dict[str, list[str]] = defaultdict(list)
    tags_map: dict[str, list[str]] = defaultdict(list)
    folder_counts: dict[str, int] = defaultdict(int)
    outgoing_count: dict[str, int] = defaultdict(int)

    for note in records:
        folder_counts[note.folder] += 1
        for tag in note.tags:
            tags_map[tag].append(note.path)
        seen_targets: set[str] = set()
        for link_target in note.links:
            resolved_title = lookup.get(link_target)
            if resolved_title is not None:
                if resolved_title not in seen_targets:
                    seen_targets.add(resolved_title)
                    edges.append(GraphEdge(source=note.title, target=resolved_title))
                    if resolved_title != note.title:
                        backlinks_map[resolved_title].append(note.title)
                        outgoing_count[note.title] += 1
            else:
                broken.append(GraphEdge(source=note.title, target=link_target))

    orphans = sorted(
        note.path
        for note in records
        if note.path != "INDEX.md"
        and outgoing_count.get(note.title, 0) == 0
        and len(backlinks_map.get(note.title, ())) == 0
    )

    built_at = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    result = IndexBuildResult(
        built_at=built_at,
        notes=tuple(records),
        edges=tuple(edges),
        broken_links=tuple(broken),
        backlinks={k: tuple(sorted(set(v))) for k, v in sorted(backlinks_map.items())},
        tags={k: tuple(sorted(set(v))) for k, v in sorted(tags_map.items())},
        folders=dict(sorted(folder_counts.items())),
        orphans=tuple(orphans),
        changed_count=changed,
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
    )

    if write:
        write_json_atomic(config.index_file, result.to_index_json(), indent=2)

    return result


def load_or_build_index(config: VaultConfig) -> IndexBuildResult:
    """Always return a fresh incremental index (fast stat cache makes this milliseconds)."""
    return build_index(config, write=True)
