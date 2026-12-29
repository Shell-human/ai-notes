"""Local HTTP API server & static single-file exporter for the Apple-HIG Web View."""

from __future__ import annotations

import json
import mimetypes
import pathlib
import socket
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .attachments import (
    export_attachments_data_urls,
    load_attachment_bytes,
    save_image_attachment,
    save_image_base64,
)
from .config import VaultConfig
from .graph import build_neighbor_graph
from .indexer import build_index
from .manager import (
    archive_note,
    batch_move_notes,
    batch_restore_trash,
    batch_trash_notes,
    create_note,
    delete_note,
    empty_trash,
    purge_trash_item,
    rename_note_title,
    restore_from_trash,
    save_note_with_links,
    trash_note,
    vault_summary,
)
from .merge import load_conflicts, resolve_conflict, sync_now, write_manifest
from .models import MergeAction
from .parser import parse_frontmatter, parse_note_file
from .search import search_vault
from .storage import PathSafetyError, hash_file, resolve_note_path, write_text_atomic
from .trash import days_remaining_for, list_trash_items, read_trash_content, resolve_trash_identifier
from .validator import validate_vault


WEB_DIR = pathlib.Path(__file__).resolve().parent.parent / "web"
MAX_BODY_BYTES = 16 * 1024 * 1024  # 16 MiB (accommodates base64 for 10 MiB images)


def _build_note_detail(config: VaultConfig, rel_path: str) -> dict[str, Any]:
    target = resolve_note_path(config, rel_path, allow_missing=False)
    rel_posix = target.relative_to(config.root).as_posix()
    rec, _ = parse_note_file(config, target)
    raw_text, digest, _ = hash_file(target)
    fm, body = parse_frontmatter(raw_text)
    idx = build_index(config, write=False)
    conflicts = load_conflicts(config)

    title_to_path = {n.title: n.path for n in idx.notes}
    alias_to_path = {alias: n.path for n in idx.notes for alias in n.aliases}

    outgoing = []
    for link_title in rec.links:
        resolved = title_to_path.get(link_title) or alias_to_path.get(link_title)
        outgoing.append(
            {
                "title": link_title,
                "path": resolved,
                "exists": resolved is not None,
            }
        )

    backlinks = [
        {
            "title": src_title,
            "path": title_to_path.get(src_title, ""),
        }
        for src_title in idx.backlinks.get(rec.title, ())
    ]

    conflict = conflicts.get(rel_posix)
    return {
        "note": rec.to_dict(),
        "frontmatter": fm.to_dict(),
        "raw": raw_text,
        "body": body,
        "hash": digest,
        "outgoing_links": outgoing,
        "backlinks": backlinks,
        "conflict": conflict.to_dict() if conflict else None,
        "neighbor_graph": build_neighbor_graph(
            idx,
            center=rec.title,
            depth=2,
            limit=config.default_graph_limit,
        ),
    }


def _build_trash_detail(config: VaultConfig, trash_id: str) -> dict[str, Any]:
    entry = resolve_trash_identifier(config, trash_id)
    raw_text = read_trash_content(config, entry.id)
    fm, body = parse_frontmatter(raw_text)
    return {
        "item": entry.to_dict(days_remaining=days_remaining_for(entry.expires_at)),
        "frontmatter": fm.to_dict(),
        "raw": raw_text,
        "body": body,
    }


def build_static_snapshot(config: VaultConfig) -> dict[str, Any]:
    """Assemble full read-only vault snapshot for standalone static HTML export."""
    report, idx = validate_vault(config, strict=False, write_index=True)
    summary = vault_summary(config, idx)
    trash_listing = list_trash_items(config, auto_purge=True)
    notes_content: dict[str, dict[str, Any]] = {}
    for rec in idx.notes:
        target = config.root / rec.path
        if target.is_file():
            raw_text, digest, _ = hash_file(target)
            fm, body = parse_frontmatter(raw_text)
            notes_content[rec.path] = {
                "raw": raw_text,
                "body": body,
                "hash": digest,
                "frontmatter": fm.to_dict(),
            }
    trash_contents: dict[str, dict[str, Any]] = {}
    for item in trash_listing["items"]:
        raw_text = read_trash_content(config, item["id"])
        fm, body = parse_frontmatter(raw_text)
        trash_contents[item["id"]] = {"raw": raw_text, "body": body, "frontmatter": fm.to_dict()}
    return {
        "mode": "static",
        "vault": summary,
        "notes": [n.to_dict() for n in idx.notes],
        "edges": [e.to_dict() for e in idx.edges],
        "backlinks": {k: list(v) for k, v in idx.backlinks.items()},
        "validation": report.to_dict(),
        "contents": notes_content,
        "trash": trash_listing,
        "trash_contents": trash_contents,
        "attachments": export_attachments_data_urls(config),
    }


def export_static_web(config: VaultConfig, out_path: pathlib.Path) -> pathlib.Path:
    """Bundle index.html + CSS + JS + vault snapshot into a single self-contained HTML file."""
    html_tpl = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    css = (WEB_DIR / "styles" / "apple-notes.css").read_text(encoding="utf-8")
    js_md = (WEB_DIR / "js" / "markdown.js").read_text(encoding="utf-8")
    js_graph = (WEB_DIR / "js" / "graph.js").read_text(encoding="utf-8")
    js_app = (WEB_DIR / "js" / "app.js").read_text(encoding="utf-8")

    # Strip ES module import/export syntax cleanly for inline bundle execution
    def _strip_module_syntax(src: str) -> str:
        lines = []
        for line in src.splitlines():
            stripped = line.strip()
            if stripped.startswith("import ") and " from " in stripped:
                continue
            if stripped.startswith("export function "):
                line = line.replace("export function ", "function ", 1)
            elif stripped.startswith("export const "):
                line = line.replace("export const ", "const ", 1)
            elif stripped.startswith("export class "):
                line = line.replace("export class ", "class ", 1)
            lines.append(line)
        return "\n".join(lines)

    snapshot_json = json.dumps(build_static_snapshot(config), ensure_ascii=False).replace("</", "<\\/")
    bundled_js = "\n\n".join(
        [
            f"window.__AI_NOTES_SNAPSHOT__ = {snapshot_json};",
            _strip_module_syntax(js_md),
            _strip_module_syntax(js_graph),
            _strip_module_syntax(js_app),
        ]
    )

    out_html = html_tpl.replace(
        '<link rel="stylesheet" href="/styles/apple-notes.css">',
        f"<style>\n{css}\n</style>",
    ).replace(
        '<script type="module" src="/js/app.js"></script>',
        f"<script>\n{bundled_js}\n</script>",
    )
    write_text_atomic(out_path, out_html)
    return out_path


class VaultHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer carrying vault configuration and write lock."""

    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], config: VaultConfig) -> None:
        self.config = config
        self.write_lock = threading.Lock()
        super().__init__(server_address, VaultRequestHandler)


class VaultRequestHandler(BaseHTTPRequestHandler):
    """Serves the Apple-HIG Web UI and the three-way-merge JSON API."""

    server: VaultHTTPServer  # type: ignore[assignment]

    def log_message(self, format: str, *args: Any) -> None:
        # Keep stdout clean during automated tests; silence noisy request logs unless desired
        return

    def _send_common_headers(self, content_type: str, length: int) -> None:
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; img-src 'self' data:;",
        )

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        body = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        self.send_response(status)
        self._send_common_headers("application/json; charset=utf-8", len(body))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, status: int, message: str, *, code: str = "ERROR", extra: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"error": message, "code": code}
        if extra:
            payload.update(extra)
        self._send_json(payload, status=status)

    def _read_json_body(self) -> dict[str, Any]:
        raw_len = self.headers.get("Content-Length", "0")
        try:
            length = int(raw_len)
        except ValueError:
            raise ValueError("Invalid Content-Length")
        if length < 0 or length > MAX_BODY_BYTES:
            raise ValueError("Payload size out of bounds")
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    def _check_origin(self) -> bool:
        """Prevent cross-origin CSRF writes from external browser tabs."""
        origin = self.headers.get("Origin")
        if not origin:
            return True
        parsed = urllib.parse.urlparse(origin)
        host = self.headers.get("Host", "")
        return parsed.netloc == host or parsed.hostname in ("127.0.0.1", "localhost", "::1")

    def _serve_static(self, rel_url_path: str, preview_theme: str | None = None) -> None:
        clean = rel_url_path.lstrip("/") or "index.html"
        target = (WEB_DIR / clean).resolve()
        try:
            target.relative_to(WEB_DIR.resolve())
        except ValueError:
            self._send_error_json(HTTPStatus.FORBIDDEN, "Forbidden static path", code="FORBIDDEN")
            return
        if not target.is_file():
            # SPA fallback for client routes
            target = WEB_DIR / "index.html"
        data = target.read_bytes()
        if target.name == "index.html" and preview_theme in ("light", "dark"):
            # Local preview/QA hook only (keeps zero UI theme toggle in the app per dark-mode.md)
            html_text = data.decode("utf-8").replace(
                '<html lang="en">',
                f'<html lang="en" data-theme="{preview_theme}">',
                1,
            )
            data = html_text.encode("utf-8")
        mime, _ = mimetypes.guess_type(str(target))
        content_type = mime or "application/octet-stream"
        if content_type.startswith("text/") or content_type in ("application/javascript", "image/svg+xml"):
            content_type = f"{content_type}; charset=utf-8"
        self.send_response(HTTPStatus.OK)
        self._send_common_headers(content_type, len(data))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        cfg = self.server.config

        try:
            if path == "/api/health":
                self._send_json({"ok": True, "vault": cfg.root.name})
                return

            if path == "/api/vault":
                idx = build_index(cfg, write=True)
                self._send_json(vault_summary(cfg, idx))
                return

            if path == "/api/notes":
                idx = build_index(cfg, write=True)
                folder = qs.get("folder", [None])[0]
                tag = qs.get("tag", [None])[0]
                sort = qs.get("sort", ["updated"])[0]
                conflicts = load_conflicts(cfg)
                items = list(idx.notes)
                if folder is not None and folder != "__all__":
                    items = [n for n in items if n.folder == folder]
                if tag:
                    items = [n for n in items if tag in n.tags]
                if sort == "title":
                    items.sort(key=lambda n: n.title.casefold())
                elif sort == "links":
                    items.sort(
                        key=lambda n: (
                            -(len(n.links) + len(idx.backlinks.get(n.title, ()))),
                            n.title.casefold(),
                        )
                    )
                else:
                    items.sort(key=lambda n: (n.updated or "", n.mtime_ns, n.title.casefold()), reverse=True)

                out = []
                for n in items:
                    d = n.to_dict()
                    d["backlink_count"] = len(idx.backlinks.get(n.title, ()))
                    d["has_conflict"] = n.path in conflicts
                    out.append(d)
                self._send_json({"count": len(out), "notes": out})
                return

            if path.startswith("/api/notes/"):
                rel_path = urllib.parse.unquote(path[len("/api/notes/") :])
                detail = _build_note_detail(cfg, rel_path)
                self._send_json(detail)
                return

            if path == "/api/search":
                idx = build_index(cfg, write=True)
                q = qs.get("q", [""])[0]
                folder = qs.get("folder", [None])[0]
                if folder == "__all__":
                    folder = None
                tag = qs.get("tag", [None])[0]
                limit = int(qs.get("limit", ["40"])[0])
                hits = search_vault(cfg, idx, q, folder=folder, tag=tag, limit=limit)
                self._send_json({"query": q, "count": len(hits), "hits": [h.to_dict() for h in hits]})
                return

            if path == "/api/graph":
                idx = build_index(cfg, write=True)
                center = qs.get("center", [None])[0]
                depth = int(qs.get("depth", [str(cfg.default_graph_depth)])[0])
                limit = int(qs.get("limit", [str(cfg.default_graph_limit)])[0])
                folder = qs.get("folder", [None])[0]
                if folder == "__all__":
                    folder = None
                tag = qs.get("tag", [None])[0]
                graph = build_neighbor_graph(idx, center=center, depth=depth, limit=limit, folder=folder, tag=tag)
                self._send_json(graph)
                return

            if path == "/api/validate":
                strict = qs.get("strict", ["false"])[0].lower() == "true"
                report, _ = validate_vault(cfg, strict=strict, write_index=True)
                self._send_json(report.to_dict())
                return

            if path == "/api/conflicts":
                conflicts = load_conflicts(cfg)
                self._send_json({"count": len(conflicts), "conflicts": [c.to_dict() for c in conflicts.values()]})
                return

            if path == "/api/trash":
                self._send_json(list_trash_items(cfg, auto_purge=True))
                return

            if path.startswith("/api/trash/"):
                trash_id = urllib.parse.unquote(path[len("/api/trash/") :])
                self._send_json(_build_trash_detail(cfg, trash_id))
                return

            if path.startswith("/attachments/"):
                filename = urllib.parse.unquote(path[len("/attachments/") :])
                data, mime = load_attachment_bytes(cfg, filename)
                self.send_response(HTTPStatus.OK)
                self._send_common_headers(mime, len(data))
                self.send_header("Cache-Control", "public, max-age=3600")
                self.end_headers()
                self.wfile.write(data)
                return

            if path.startswith("/api/"):
                self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown API endpoint: {path}", code="NOT_FOUND")
                return

            preview_theme = qs.get("__preview_theme", [None])[0]
            self._serve_static(path, preview_theme=preview_theme)
        except PathSafetyError as exc:
            self._send_error_json(HTTPStatus.FORBIDDEN, str(exc), code="PATH_FORBIDDEN")
        except FileNotFoundError as exc:
            self._send_error_json(HTTPStatus.NOT_FOUND, str(exc), code="NOT_FOUND")
        except ValueError as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc), code="BAD_REQUEST")
        except Exception as exc:
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc), code="INTERNAL_ERROR")

    def do_POST(self) -> None:
        if not self._check_origin():
            self._send_error_json(HTTPStatus.FORBIDDEN, "Cross-origin write rejected", code="CSRF_REJECTED")
            return
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        cfg = self.server.config

        try:
            content_type_hdr = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if path == "/api/attachments" and content_type_hdr.startswith("image/"):
                raw_len = int(self.headers.get("Content-Length", "0"))
                if raw_len <= 0 or raw_len > cfg.max_attachment_bytes:
                    raise ValueError(
                        f"Image exceeds maximum allowed size of {cfg.max_attachment_bytes / (1024 * 1024):.1f} MB."
                    )
                raw_bytes = self.rfile.read(raw_len)
                fname = urllib.parse.unquote(self.headers.get("X-Filename", "pasted-image.png"))
                with self.server.write_lock:
                    meta = save_image_attachment(cfg, filename=fname, data=raw_bytes, declared_mime=content_type_hdr)
                self._send_json(meta, status=HTTPStatus.CREATED)
                return

            body = self._read_json_body()
            with self.server.write_lock:
                if path == "/api/attachments":
                    data_b64 = body.get("data_base64")
                    if not isinstance(data_b64, str) or not data_b64.strip():
                        raise ValueError("'data_base64' string is required")
                    meta = save_image_base64(
                        cfg,
                        filename=str(body.get("filename", "pasted-image.png")),
                        data_base64=data_b64,
                        declared_mime=body.get("content_type"),
                    )
                    self._send_json(meta, status=HTTPStatus.CREATED)
                    return

                if path == "/api/notes":
                    rec = create_note(
                        cfg,
                        title=str(body.get("title", "")),
                        folder=str(body.get("folder", cfg.inbox_folder)),
                        tags=list(body.get("tags", ())) if isinstance(body.get("tags"), list) else [],
                        body=str(body.get("body", "")),
                    )
                    detail = _build_note_detail(cfg, rec.path)
                    self._send_json(detail, status=HTTPStatus.CREATED)
                    return

                if path == "/api/notes/batch/move":
                    paths = body.get("paths")
                    folder = str(body.get("folder", ""))
                    if not isinstance(paths, list):
                        raise ValueError("'paths' list is required")
                    res = batch_move_notes(cfg, [str(p) for p in paths], target_folder=folder)
                    self._send_json(res)
                    return

                if path == "/api/notes/batch/trash":
                    paths = body.get("paths")
                    base_hashes = body.get("base_hashes") if isinstance(body.get("base_hashes"), dict) else None
                    if not isinstance(paths, list):
                        raise ValueError("'paths' list is required")
                    res = batch_trash_notes(cfg, [str(p) for p in paths], base_hashes=base_hashes)
                    status_code = HTTPStatus.CONFLICT if (res["conflicts"] and not res["trashed"]) else HTTPStatus.OK
                    self._send_json(res, status=status_code)
                    return

                if path == "/api/trash/batch/restore":
                    ids = body.get("ids")
                    if not isinstance(ids, list):
                        raise ValueError("'ids' list is required")
                    res = batch_restore_trash(cfg, [str(i) for i in ids])
                    self._send_json(res)
                    return

                if path == "/api/sync/now":
                    result = sync_now(cfg)
                    self._send_json({**result, "vault": vault_summary(cfg)})
                    return

                if path == "/api/sync/manifest":
                    data = write_manifest(cfg, save_snapshots=True)
                    self._send_json({"ok": True, "count": len(data)})
                    return

                if path == "/api/trash/empty":
                    expired_only = bool(body.get("expired_only", False))
                    purged = empty_trash(cfg, expired_only=expired_only)
                    self._send_json({"ok": True, "purged_count": len(purged)})
                    return

                if path.startswith("/api/trash/") and path.endswith("/restore"):
                    trash_id = urllib.parse.unquote(path[len("/api/trash/") : -len("/restore")])
                    target_folder = body.get("folder")
                    rec = restore_from_trash(
                        cfg,
                        trash_id,
                        target_folder=str(target_folder) if target_folder else None,
                    )
                    self._send_json({"restored": True, "detail": _build_note_detail(cfg, rec.path)})
                    return

                if path.startswith("/api/notes/") and path.endswith("/archive"):
                    rel_path = urllib.parse.unquote(path[len("/api/notes/") : -len("/archive")])
                    target_folder = str(body.get("folder", "10-notes"))
                    add_tags = list(body.get("tags", ())) if isinstance(body.get("tags"), list) else []
                    rec = archive_note(cfg, rel_path, target_folder=target_folder, add_tags=add_tags)
                    self._send_json(_build_note_detail(cfg, rec.path))
                    return

                if path.startswith("/api/notes/") and path.endswith("/rename"):
                    rel_path = urllib.parse.unquote(path[len("/api/notes/") : -len("/rename")])
                    new_title = str(body.get("new_title", ""))
                    base_hash = body.get("base_hash")
                    rename_file = bool(body.get("rename_file", False))
                    expected_hashes = body.get("expected_hashes") if isinstance(body.get("expected_hashes"), dict) else None
                    res = rename_note_title(
                        cfg,
                        rel_path,
                        new_title=new_title,
                        base_hash=str(base_hash) if base_hash is not None else None,
                        rename_file=rename_file,
                        expected_hashes=expected_hashes,
                    )
                    if res.get("status") == "conflict":
                        self._send_json(res, status=HTTPStatus.CONFLICT)
                        return
                    res["detail"] = _build_note_detail(cfg, res["path"])
                    self._send_json(res)
                    return

                if path.startswith("/api/notes/") and path.endswith("/resolve"):
                    rel_path = urllib.parse.unquote(path[len("/api/notes/") : -len("/resolve")])
                    strategy = str(body.get("strategy", ""))
                    merged_content = body.get("content")
                    res = resolve_conflict(cfg, rel_path, strategy=strategy, merged_content=merged_content)
                    payload: dict[str, Any] = {"resolved": res}
                    if not res["deleted"]:
                        payload["detail"] = _build_note_detail(cfg, rel_path)
                    self._send_json(payload)
                    return

            self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown API endpoint: {path}", code="NOT_FOUND")
        except PathSafetyError as exc:
            self._send_error_json(HTTPStatus.FORBIDDEN, str(exc), code="PATH_FORBIDDEN")
        except FileNotFoundError as exc:
            self._send_error_json(HTTPStatus.NOT_FOUND, str(exc), code="NOT_FOUND")
        except FileExistsError as exc:
            self._send_error_json(HTTPStatus.CONFLICT, str(exc), code="ALREADY_EXISTS")
        except (ValueError, KeyError) as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc), code="BAD_REQUEST")
        except Exception as exc:
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc), code="INTERNAL_ERROR")

    def do_PUT(self) -> None:
        if not self._check_origin():
            self._send_error_json(HTTPStatus.FORBIDDEN, "Cross-origin write rejected", code="CSRF_REJECTED")
            return
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        cfg = self.server.config

        try:
            body = self._read_json_body()
            if not path.startswith("/api/notes/"):
                self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown API endpoint: {path}", code="NOT_FOUND")
                return
            rel_path = urllib.parse.unquote(path[len("/api/notes/") :])
            content = body.get("content")
            if not isinstance(content, str):
                raise ValueError("'content' string is required")
            base_hash = body.get("base_hash")
            touch_updated = bool(body.get("touch_updated", True))
            expected_hashes = body.get("expected_hashes") if isinstance(body.get("expected_hashes"), dict) else None

            with self.server.write_lock:
                res, link_info = save_note_with_links(
                    cfg,
                    rel_path,
                    content=content,
                    base_hash=str(base_hash) if base_hash is not None else None,
                    touch_updated=touch_updated,
                    expected_hashes=expected_hashes,
                )
                if res.action == MergeAction.CONFLICT and res.conflict is not None:
                    self._send_json(
                        {
                            "status": "conflict",
                            "result": res.to_dict(),
                            "conflict": res.conflict.to_dict(),
                        },
                        status=HTTPStatus.CONFLICT,
                    )
                    return

                detail = _build_note_detail(cfg, rel_path)
                self._send_json(
                    {
                        "status": res.action.value,
                        "result": res.to_dict(),
                        "link_updates": link_info,
                        "detail": detail,
                    }
                )
        except PathSafetyError as exc:
            self._send_error_json(HTTPStatus.FORBIDDEN, str(exc), code="PATH_FORBIDDEN")
        except FileNotFoundError as exc:
            self._send_error_json(HTTPStatus.NOT_FOUND, str(exc), code="NOT_FOUND")
        except ValueError as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc), code="BAD_REQUEST")
        except Exception as exc:
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc), code="INTERNAL_ERROR")

    def do_DELETE(self) -> None:
        if not self._check_origin():
            self._send_error_json(HTTPStatus.FORBIDDEN, "Cross-origin write rejected", code="CSRF_REJECTED")
            return
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        cfg = self.server.config

        try:
            if path.startswith("/api/trash/"):
                trash_id = urllib.parse.unquote(path[len("/api/trash/") :])
                with self.server.write_lock:
                    removed = purge_trash_item(cfg, trash_id)
                self._send_json({"purged": True, "item": removed.to_dict()})
                return

            if not path.startswith("/api/notes/"):
                self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown API endpoint: {path}", code="NOT_FOUND")
                return
            rel_path = urllib.parse.unquote(path[len("/api/notes/") :])
            base_hash = qs.get("base_hash", [None])[0]
            permanent = qs.get("permanent", ["false"])[0].lower() == "true"

            with self.server.write_lock:
                if permanent:
                    res = delete_note(cfg, rel_path, base_hash=base_hash, permanent=True)
                    entry = None
                else:
                    res, entry = trash_note(cfg, rel_path, base_hash=base_hash)
                if res.action == MergeAction.CONFLICT and res.conflict is not None:
                    self._send_json(
                        {
                            "status": "conflict",
                            "result": res.to_dict(),
                            "conflict": res.conflict.to_dict(),
                        },
                        status=HTTPStatus.CONFLICT,
                    )
                    return
                self._send_json(
                    {
                        "status": res.action.value,
                        "deleted": True,
                        "trashed": not permanent,
                        "item": entry.to_dict() if entry else None,
                    }
                )
        except PathSafetyError as exc:
            self._send_error_json(HTTPStatus.FORBIDDEN, str(exc), code="PATH_FORBIDDEN")
        except FileNotFoundError as exc:
            self._send_error_json(HTTPStatus.NOT_FOUND, str(exc), code="NOT_FOUND")
        except Exception as exc:
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc), code="INTERNAL_ERROR")


def create_server(config: VaultConfig, *, host: str = "127.0.0.1", port: int = 8765) -> VaultHTTPServer:
    """Create a configured VaultHTTPServer without blocking."""
    build_index(config, write=True)
    return VaultHTTPServer((host, port), config)


def _detect_lan_ip() -> str | None:
    """Best-effort local LAN IP detection when server binds to 0.0.0.0."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 80))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        return None
    return None


def serve_vault(
    config: VaultConfig,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = False,
) -> None:
    """Run the local Apple-HIG Web View server until interrupted."""
    httpd = create_server(config, host=host, port=port)
    actual_port = httpd.server_address[1]
    primary_host = "127.0.0.1" if host in ("0.0.0.0", "", "::") else host
    local_url = f"http://{primary_host}:{actual_port}/"
    print(f"AI Notes Web View: {local_url}")
    if host in ("0.0.0.0", "", "::"):
        lan_ip = _detect_lan_ip()
        if lan_ip:
            print(f"Network address:   http://{lan_ip}:{actual_port}/")
    print(f"Vault directory:   {config.root}")
    print("Press Ctrl+C to stop.")
    if open_browser:
        webbrowser.open(local_url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping AI Notes server.")
    finally:
        httpd.server_close()
