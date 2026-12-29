"""Command-line interface for AI Notes vault maintenance and serving."""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import tempfile
import time
from typing import Any

from . import __version__
from .attachments import save_image_attachment
from .config import VaultConfig
from .graph import build_neighbor_graph
from .indexer import build_index
from .manager import (
    archive_note,
    create_note,
    empty_trash,
    purge_trash_item,
    rename_note_title,
    restore_from_trash,
    trash_note,
    vault_summary,
)
from .merge import load_conflicts, resolve_conflict, sync_now, write_manifest
from .models import IssueSeverity, MergeAction
from .search import search_vault
from .trash import list_trash_items
from .validator import validate_vault


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _cmd_build(args: argparse.Namespace, config: VaultConfig) -> int:
    result = build_index(config, write=True, verify_hashes=getattr(args, "verify_hashes", False))
    if args.json:
        _print_json(
            {
                "built_at": result.built_at,
                "count": len(result.notes),
                "changed": result.changed_count,
                "edges": len(result.edges),
                "broken_links": len(result.broken_links),
                "orphans": len(result.orphans),
                "elapsed_ms": round(result.elapsed_ms, 2),
            }
        )
    else:
        print(
            f"indexed {len(result.notes)} notes ({result.changed_count} changed), "
            f"{len(result.edges)} edges, {len(result.broken_links)} broken links, "
            f"{result.elapsed_ms / 1000:.2f}s"
        )
    return 0


def _cmd_validate(args: argparse.Namespace, config: VaultConfig) -> int:
    report, index_result = validate_vault(config, strict=args.strict, write_index=True)
    if args.json:
        _print_json(report.to_dict())
        return 0 if report.ok else 1

    print(
        f"indexed {len(index_result.notes)} notes ({index_result.changed_count} changed), "
        f"{len(index_result.edges)} edges, {len(index_result.broken_links)} broken links, "
        f"{index_result.elapsed_ms / 1000:.2f}s"
    )
    if report.issues:
        for issue in report.issues:
            tag = "ERROR" if issue.severity == IssueSeverity.ERROR else "WARN"
            print(f"[{tag}] {issue.message}")
    if report.ok:
        print("validate OK")
        return 0
    return 1


def _cmd_manifest(args: argparse.Namespace, config: VaultConfig) -> int:
    data = write_manifest(config, save_snapshots=not args.no_snapshots)
    if args.json:
        _print_json({"count": len(data), "manifest_path": str(config.manifest_file)})
    else:
        print(f"manifest: {len(data)} notes")
    return 0


def _cmd_search(args: argparse.Namespace, config: VaultConfig) -> int:
    idx = build_index(config, write=False)
    hits = search_vault(
        config,
        idx,
        args.query,
        folder=args.folder,
        tag=args.tag,
        limit=args.limit,
    )
    if args.json:
        _print_json({"query": args.query, "count": len(hits), "hits": [h.to_dict() for h in hits]})
        return 0
    if not hits:
        print("No matching notes.")
        return 0
    for hit in hits:
        tags = f" [{', '.join(hit.tags)}]" if hit.tags else ""
        print(f"{hit.title} ({hit.path}){tags}  score={hit.score:.1f}")
        if hit.snippet:
            print(f"  {hit.snippet}")
    return 0


def _cmd_graph(args: argparse.Namespace, config: VaultConfig) -> int:
    idx = build_index(config, write=False)
    graph = build_neighbor_graph(
        idx,
        center=args.center,
        depth=args.depth,
        limit=args.limit,
        folder=args.folder,
        tag=args.tag,
    )
    if args.json:
        _print_json(graph)
        return 0
    print(
        f"graph center={graph['center']!r} depth={graph['depth']} "
        f"nodes={len(graph['nodes'])}/{graph['total_eligible']} edges={len(graph['edges'])}"
    )
    for edge in graph["edges"]:
        print(f"  {edge['from']} -> {edge['to']}")
    return 0


def _cmd_stats(args: argparse.Namespace, config: VaultConfig) -> int:
    summary = vault_summary(config)
    if args.json:
        _print_json(summary)
        return 0
    print(f"Vault: {summary['vault_name']}")
    print(
        f"Notes: {summary['note_count']} | Edges: {summary['edge_count']} | "
        f"Broken links: {summary['broken_link_count']} | Orphans: {summary['orphan_count']} | "
        f"Conflicts: {summary['conflict_count']} | Trash: {summary['trash_count']} | "
        f"Words: {summary['total_words']}"
    )
    for folder in summary["folders"]:
        print(f"  {folder['label']:<10} ({folder['key'] or 'root'}): {folder['count']}")
    sync_state = "in sync" if summary["manifest"]["in_sync"] else "drift detected"
    print(f"Manifest: {sync_state} ({summary['manifest']['tracked_count']} tracked)")
    return 0


def _cmd_new(args: argparse.Namespace, config: VaultConfig) -> int:
    tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()]
    rec = create_note(
        config,
        title=args.title,
        folder=args.folder,
        tags=tags,
        body=args.body or "",
    )
    if args.json:
        _print_json(rec.to_dict())
    else:
        print(f"created: {rec.path} ({rec.title})")
    return 0


def _cmd_archive(args: argparse.Namespace, config: VaultConfig) -> int:
    tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()]
    rec = archive_note(config, args.path, target_folder=args.to, add_tags=tags)
    if args.json:
        _print_json(rec.to_dict())
    else:
        print(f"archived: {args.path} -> {rec.path}")
    return 0


def _cmd_rename(args: argparse.Namespace, config: VaultConfig) -> int:
    res = rename_note_title(
        config,
        args.path,
        new_title=args.new_title,
        base_hash=getattr(args, "base_hash", None),
        rename_file=bool(getattr(args, "rename_file", False)),
    )
    if args.json:
        _print_json(res)
        return 1 if res.get("status") == "conflict" else 0
    if res.get("status") == "conflict":
        print(f"CONFLICT {res['path']}: {res['conflict']['reason']}", file=sys.stderr)
        return 1
    updated = len(res.get("updated_references", []))
    conflicted = len(res.get("conflicted_references", []))
    print(
        f"renamed: {res['old_title']!r} -> {res['new_title']!r} ({res['path']}), "
        f"{updated} note(s) updated, {conflicted} conflict(s)"
    )
    return 0


def _cmd_attach(args: argparse.Namespace, config: VaultConfig) -> int:
    src = pathlib.Path(args.file).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Image file not found: {src}")
    meta = save_image_attachment(config, filename=args.name or src.name, data=src.read_bytes())
    if args.json:
        _print_json(meta)
    else:
        print(f"attached: {meta['path']}  embed={meta['wikilink']}")
    return 0


def _cmd_sync(args: argparse.Namespace, config: VaultConfig) -> int:
    result = sync_now(config)
    if args.json:
        _print_json(result)
    else:
        print(
            f"synced at {result['synced_at']}: imported={result['imported']}, "
            f"written_back={result['written_back']}, conflicts={result['conflicts']}"
        )
    return 1 if result["conflicts"] > 0 else 0


def _cmd_conflicts(args: argparse.Namespace, config: VaultConfig) -> int:
    conflicts = load_conflicts(config)
    if args.json:
        _print_json({"count": len(conflicts), "conflicts": [c.to_dict() for c in conflicts.values()]})
        return 0
    if not conflicts:
        print("No active conflicts.")
        return 0
    for c in conflicts.values():
        print(f"CONFLICT {c.path}: {c.reason} (base={c.base_hash}, vault={c.vault_hash}, view={c.view_hash})")
    return 1


def _cmd_resolve(args: argparse.Namespace, config: VaultConfig) -> int:
    merged_text = None
    if args.strategy == "merged":
        if not args.file:
            raise ValueError("--file is required when --strategy merged")
        merged_text = pathlib.Path(args.file).read_text(encoding="utf-8")
    res = resolve_conflict(config, args.path, strategy=args.strategy, merged_content=merged_text)
    if args.json:
        _print_json(res)
    else:
        print(f"resolved {res['path']} using {res['strategy']} (hash={res['resolved_hash']})")
    return 0


def _cmd_trash(args: argparse.Namespace, config: VaultConfig) -> int:
    action = getattr(args, "trash_action", None) or "list"

    if action == "list":
        data = list_trash_items(config, auto_purge=not getattr(args, "no_auto_purge", False))
        if args.json:
            _print_json(data)
            return 0
        if not data["items"]:
            print("Recently Deleted is empty.")
            return 0
        for item in data["items"]:
            days = item["days_remaining"]
            day_label = f"{days}d left"
            print(f"{item['id']}  {item['title']} ({item['original_path']})  [{day_label}]")
        return 0

    if action in ("delete", "move"):
        res, entry = trash_note(config, args.path, base_hash=getattr(args, "base_hash", None))
        if res.action == MergeAction.CONFLICT and res.conflict is not None:
            if args.json:
                _print_json({"status": "conflict", "conflict": res.conflict.to_dict()})
            else:
                print(f"CONFLICT {res.path}: {res.conflict.reason}", file=sys.stderr)
            return 1
        payload = {"status": res.action.value, "item": entry.to_dict() if entry else None}
        if args.json:
            _print_json(payload)
        else:
            tid = entry.id if entry else ""
            print(f"moved to trash: {args.path} (id={tid}, retained {config.trash_retention_days} days)")
        return 0

    if action == "restore":
        rec = restore_from_trash(config, args.target, target_folder=getattr(args, "to", None))
        if args.json:
            _print_json({"restored": True, "note": rec.to_dict()})
        else:
            print(f"restored: {rec.path} ({rec.title})")
        return 0

    if action == "purge":
        if getattr(args, "expired", False):
            purged = empty_trash(config, expired_only=True)
            if args.json:
                _print_json({"purged_count": len(purged), "items": [e.to_dict() for e in purged]})
            else:
                print(f"purged {len(purged)} expired note(s)")
            return 0
        if getattr(args, "all", False):
            purged = empty_trash(config, expired_only=False)
            if args.json:
                _print_json({"purged_count": len(purged), "items": [e.to_dict() for e in purged]})
            else:
                print(f"emptied trash: {len(purged)} note(s) permanently deleted")
            return 0
        if not getattr(args, "target", None):
            raise ValueError("Provide a trash id/path, or use --expired / --all")
        removed = purge_trash_item(config, args.target)
        if args.json:
            _print_json({"purged": True, "item": removed.to_dict()})
        else:
            print(f"permanently deleted: {removed.original_path} (id={removed.id})")
        return 0

    raise ValueError(f"Unknown trash action: {action!r}")


def _cmd_serve(args: argparse.Namespace, config: VaultConfig) -> int:
    from .server import serve_vault

    serve_vault(config, host=args.host, port=args.port, open_browser=args.open)
    return 0


def _cmd_build_web(args: argparse.Namespace, config: VaultConfig) -> int:
    from .server import export_static_web

    out_path = pathlib.Path(args.out).resolve()
    export_static_web(config, out_path)
    if args.json:
        _print_json({"output": str(out_path)})
    else:
        print(f"exported static Apple-HIG web view: {out_path}")
    return 0


def _cmd_bench(args: argparse.Namespace, _config: VaultConfig) -> int:
    count = max(10, args.count)
    with tempfile.TemporaryDirectory(prefix="ai-notes-bench-") as tmp:
        root = pathlib.Path(tmp)
        notes_dir = root / "10-notes"
        notes_dir.mkdir(parents=True)
        for i in range(count):
            target = f"Note {(i + 1) % count}"
            (notes_dir / f"note-{i:05d}.md").write_text(
                f"---\ntitle: Note {i}\ntags: [bench, group-{i % 10}]\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\n\n"
                f"# Note {i}\n\nBenchmark entry linking to [[{target}]].\n",
                encoding="utf-8",
            )
        bench_cfg = VaultConfig.from_root(root)
        t0 = time.perf_counter()
        first = build_index(bench_cfg, write=True)
        t_first = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        inc = build_index(bench_cfg, write=True)
        t_inc = (time.perf_counter() - t1) * 1000.0

        t2 = time.perf_counter()
        hits = search_vault(bench_cfg, inc, f"Note {count // 2}", limit=20)
        t_search = (time.perf_counter() - t2) * 1000.0

        t3 = time.perf_counter()
        graph = build_neighbor_graph(inc, center="Note 0", depth=2, limit=40)
        t_graph = (time.perf_counter() - t3) * 1000.0

        report = {
            "notes": count,
            "first_index_ms": round(t_first, 2),
            "incremental_index_ms": round(t_inc, 2),
            "search_ms": round(t_search, 2),
            "graph_ms": round(t_graph, 2),
            "edges": len(first.edges),
            "search_hits": len(hits),
            "graph_nodes": len(graph["nodes"]),
        }
        if args.json:
            _print_json(report)
        else:
            print(
                f"Benchmark ({count} notes): first_index={t_first:.1f}ms, "
                f"incremental={t_inc:.1f}ms, search={t_search:.1f}ms, graph={t_graph:.1f}ms"
            )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vault.py",
        description="AI Notes — engineering-grade personal Markdown vault toolkit.",
    )
    parser.add_argument("--version", action="version", version=f"ai-notes {__version__}")
    parser.add_argument("--root", help="Vault root directory (default: repo root)")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    sub = parser.add_subparsers(dest="command")

    p_build = sub.add_parser("build", help="Incrementally build .vault-index.json")
    p_build.add_argument("--verify-hashes", action="store_true", help="Re-hash every file ignoring stat cache")

    p_val = sub.add_parser("validate", help="Validate frontmatter, unique titles, and wikilinks")
    p_val.add_argument("--strict", action="store_true", help="Treat warnings as validation errors")

    p_man = sub.add_parser("manifest", help="Generate .vault-manifest.json three-way merge base")
    p_man.add_argument("--no-snapshots", action="store_true", help="Skip saving local base content snapshots")

    p_search = sub.add_parser("search", help="Ranked full-text & metadata search")
    p_search.add_argument("query", nargs="?", default="", help="Search query (Latin or CJK)")
    p_search.add_argument("--folder", help="Filter by top-level folder key")
    p_search.add_argument("--tag", help="Filter by tag")
    p_search.add_argument("--limit", type=int, default=20, help="Maximum hits to return")

    p_graph = sub.add_parser("graph", help="Bounded neighbor graph query")
    p_graph.add_argument("--center", help="Center note title or path")
    p_graph.add_argument("--depth", type=int, default=2, help="Hops from center (1-4)")
    p_graph.add_argument("--limit", type=int, default=40, help="Maximum nodes returned")
    p_graph.add_argument("--folder", help="Filter by folder")
    p_graph.add_argument("--tag", help="Filter by tag")

    sub.add_parser("stats", help="Show vault summary, manifest sync state, and conflict counts")

    p_new = sub.add_parser("new", help="Create a new note with valid frontmatter")
    p_new.add_argument("title", help="Unique note title")
    p_new.add_argument("--folder", default="00-inbox", help="Target folder (default: 00-inbox)")
    p_new.add_argument("--tags", default="", help="Comma-separated tags")
    p_new.add_argument("--body", default="", help="Optional initial Markdown body")

    p_arch = sub.add_parser("archive", help="Move an inbox note into a permanent folder")
    p_arch.add_argument("path", help="Vault-relative note path (e.g. 00-inbox/idea.md)")
    p_arch.add_argument("--to", default="10-notes", help="Destination folder (default: 10-notes)")
    p_arch.add_argument("--tags", default="", help="Additional comma-separated tags")

    p_ren = sub.add_parser("rename", help="Rename note title and atomically update [[wikilinks]] vault-wide")
    p_ren.add_argument("path", help="Vault-relative note path")
    p_ren.add_argument("new_title", help="New unique note title")
    p_ren.add_argument("--base-hash", help="Expected base hash for three-way conflict check")
    p_ren.add_argument("--rename-file", action="store_true", help="Also rename the underlying .md filename")

    p_att = sub.add_parser("attach", help="Validate and copy an image into attachments/")
    p_att.add_argument("file", help="Path to local PNG/JPEG/GIF/WebP file")
    p_att.add_argument("--name", help="Optional target filename inside attachments/")

    sub.add_parser("sync", help="Reconcile vault files and manifest immediately (Sync Now)")

    sub.add_parser("conflicts", help="List unresolved three-way merge conflicts")

    p_res = sub.add_parser("resolve", help="Resolve a three-way merge conflict")
    p_res.add_argument("path", help="Conflicted vault-relative note path")
    p_res.add_argument("--strategy", choices=("vault", "view", "merged"), required=True)
    p_res.add_argument("--file", help="Path to manually merged file when --strategy merged")

    p_trash = sub.add_parser("trash", help="Manage Recently Deleted notes (.trash/, 30-day retention)")
    trash_sub = p_trash.add_subparsers(dest="trash_action")

    p_t_list = trash_sub.add_parser("list", help="List trashed notes with remaining retention days")
    p_t_list.add_argument("--no-auto-purge", action="store_true", help="Skip auto-purging expired items")

    p_t_del = trash_sub.add_parser("delete", aliases=["move"], help="Soft-delete a note into .trash/")
    p_t_del.add_argument("path", help="Vault-relative note path")
    p_t_del.add_argument("--base-hash", help="Optional expected base hash for three-way conflict check")

    p_t_res = trash_sub.add_parser("restore", help="Restore a note from .trash/")
    p_t_res.add_argument("target", help="Trash id, id prefix, or original note path")
    p_t_res.add_argument("--to", help="Optional destination folder override")

    p_t_purge = trash_sub.add_parser("purge", help="Permanently delete trashed note(s)")
    p_t_purge.add_argument("target", nargs="?", help="Trash id, id prefix, or original path")
    p_t_purge.add_argument("--expired", action="store_true", help="Purge only items past 30-day retention")
    p_t_purge.add_argument("--all", action="store_true", help="Empty entire Recently Deleted folder")

    p_serve = sub.add_parser("serve", help="Launch the local Apple-HIG Web View server")
    p_serve.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    p_serve.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    p_serve.add_argument("--open", action="store_true", help="Open web view in default browser")

    p_web = sub.add_parser("build-web", help="Export a self-contained static HTML snapshot of the vault")
    p_web.add_argument("--out", default="dist/index.html", help="Output HTML path")

    p_bench = sub.add_parser("bench", help="Run synthetic scale benchmark in an isolated temp directory")
    p_bench.add_argument("--count", type=int, default=1000, help="Number of synthetic notes")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = VaultConfig.from_root(args.root)
    command = args.command or "build"

    handlers = {
        "build": _cmd_build,
        "validate": _cmd_validate,
        "manifest": _cmd_manifest,
        "search": _cmd_search,
        "graph": _cmd_graph,
        "stats": _cmd_stats,
        "new": _cmd_new,
        "archive": _cmd_archive,
        "rename": _cmd_rename,
        "attach": _cmd_attach,
        "sync": _cmd_sync,
        "conflicts": _cmd_conflicts,
        "resolve": _cmd_resolve,
        "trash": _cmd_trash,
        "serve": _cmd_serve,
        "build-web": _cmd_build_web,
        "bench": _cmd_bench,
    }
    try:
        return handlers[command](args, config)
    except Exception as exc:
        if getattr(args, "json", False):
            _print_json({"error": str(exc)})
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 1
