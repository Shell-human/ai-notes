"""Integration tests for the HTTP API server, 409 conflicts, security, and static export."""

from __future__ import annotations

import base64
import json
import pathlib
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

TOOLS_DIR = pathlib.Path(__file__).resolve().parent.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from ai_notes.config import VaultConfig
from ai_notes.server import create_server, export_static_web


class TestServerAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        for d in ("00-inbox", "10-notes", "20-projects", "30-people"):
            (self.root / d).mkdir(parents=True)
        (self.root / "INDEX.md").write_text(
            "---\ntitle: Index\ntags: [index]\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\n\n# Index\n",
            encoding="utf-8",
        )
        self.cfg = VaultConfig.from_root(self.root)
        self.httpd = create_server(self.cfg, host="127.0.0.1", port=0)
        self.port = self.httpd.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def _req(self, method: str, path: str, body: dict | None = None, headers: dict | None = None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        hdrs = {"Content-Type": "application/json", **(headers or {})}
        req = urllib.request.Request(f"{self.base}{path}", data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, dict(resp.headers), json.loads(raw) if "json" in resp.headers.get("Content-Type", "") else raw
        except urllib.error.HTTPError as err:
            raw = err.read().decode("utf-8")
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                parsed = raw
            return err.code, dict(err.headers), parsed

    def test_full_note_lifecycle_conflict_and_archive(self) -> None:
        # Static UI served with CSP & nosniff
        status, headers, html = self._req("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("Content-Security-Policy", headers)
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertIn("AI Notes", html)

        # Create inbox note
        status, _, created = self._req(
            "POST",
            "/api/notes",
            {"title": "Quick Idea", "folder": "00-inbox", "tags": ["idea"], "body": "Initial thought."},
        )
        self.assertEqual(status, 201)
        rel_path = created["note"]["path"]
        base_hash = created["hash"]

        # Clean update with matching base_hash
        updated_raw = created["raw"].replace("Initial thought", "Refined thought")
        status, _, saved = self._req(
            "PUT",
            f"/api/notes/{rel_path}",
            {"content": updated_raw, "base_hash": base_hash, "touch_updated": False},
        )
        self.assertEqual(status, 200)
        new_hash = saved["detail"]["hash"]

        # Concurrent disk mutation -> PUT with stale hash yields 409 Conflict
        disk_file = self.root / rel_path
        disk_version = saved["detail"]["raw"].replace("Refined thought", "Agent disk update")
        disk_file.write_text(disk_version, encoding="utf-8")

        status, _, conflict_resp = self._req(
            "PUT",
            f"/api/notes/{rel_path}",
            {"content": updated_raw + "\nBrowser edit.\n", "base_hash": new_hash, "touch_updated": False},
        )
        self.assertEqual(status, 409)
        self.assertEqual(conflict_resp["status"], "conflict")
        self.assertEqual(disk_file.read_text(encoding="utf-8"), disk_version)

        # Resolve conflict keeping merged content
        status, _, resolved = self._req(
            "POST",
            f"/api/notes/{rel_path}/resolve",
            {"strategy": "merged", "content": disk_version + "\nMerged browser edit.\n"},
        )
        self.assertEqual(status, 200)
        self.assertIn("Merged browser edit.", resolved["detail"]["raw"])

        # Archive from 00-inbox -> 10-notes
        status, _, archived = self._req(
            "POST",
            f"/api/notes/{rel_path}/archive",
            {"folder": "10-notes", "tags": ["archived"]},
        )
        self.assertEqual(status, 200)
        self.assertTrue(archived["note"]["path"].startswith("10-notes/"))
        self.assertIn("archived", archived["note"]["tags"])

        # Soft-delete cleanly into Recently Deleted (.trash/) using current hash
        del_path = archived["note"]["path"]
        del_hash = archived["hash"]
        status, _, deleted = self._req("DELETE", f"/api/notes/{del_path}?base_hash={del_hash}")
        self.assertEqual(status, 200)
        self.assertTrue(deleted["deleted"])
        self.assertTrue(deleted["trashed"])
        trash_id = deleted["item"]["id"]

        # List & preview trashed note via /api/trash
        status, _, trash_list = self._req("GET", "/api/trash")
        self.assertEqual(status, 200)
        self.assertEqual(trash_list["count"], 1)
        self.assertEqual(trash_list["items"][0]["id"], trash_id)

        status, _, trash_detail = self._req("GET", f"/api/trash/{trash_id}")
        self.assertEqual(status, 200)
        self.assertIn("Merged browser edit.", trash_detail["raw"])

        # Restore from trash -> back to active notes
        status, _, restored = self._req("POST", f"/api/trash/{trash_id}/restore", {})
        self.assertEqual(status, 200)
        self.assertTrue(restored["restored"])
        self.assertEqual(restored["detail"]["note"]["path"], del_path)

        # Trash again then permanently purge via DELETE /api/trash/<id>
        status, _, deleted2 = self._req("DELETE", f"/api/notes/{del_path}?base_hash={restored['detail']['hash']}")
        self.assertEqual(status, 200)
        trash_id2 = deleted2["item"]["id"]
        status, _, purged = self._req("DELETE", f"/api/trash/{trash_id2}")
        self.assertEqual(status, 200)
        self.assertTrue(purged["purged"])
        status, _, empty_list = self._req("GET", "/api/trash")
        self.assertEqual(empty_list["count"], 0)

    def test_rename_and_attachment_endpoints(self) -> None:
        # Create two linked notes
        status, _, n1 = self._req(
            "POST",
            "/api/notes",
            {"title": "Topic A", "folder": "10-notes", "body": "Details of Topic A."},
        )
        self.assertEqual(status, 201)
        status, _, n2 = self._req(
            "POST",
            "/api/notes",
            {"title": "Topic B", "folder": "10-notes", "body": "References [[Topic A]] and [[Topic A#Top|Alias]]."},
        )
        self.assertEqual(status, 201)

        # Rename Topic A -> Topic Alpha via API
        status, _, renamed = self._req(
            "POST",
            f"/api/notes/{n1['note']['path']}/rename",
            {"new_title": "Topic Alpha", "base_hash": n1["hash"], "rename_file": False},
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(renamed["updated_references"]), 1)

        # Verify Topic B wikilinks updated
        status, _, b_detail = self._req("GET", f"/api/notes/{n2['note']['path']}")
        self.assertEqual(status, 200)
        self.assertIn("[[Topic Alpha]]", b_detail["raw"])
        self.assertIn("[[Topic Alpha#Top|Alias]]", b_detail["raw"])

        # Stale base_hash rename returns 409 Conflict
        status, _, conflict = self._req(
            "POST",
            f"/api/notes/{n1['note']['path']}/rename",
            {"new_title": "Stale Rename", "base_hash": n1["hash"]},
        )
        self.assertEqual(status, 409)
        self.assertEqual(conflict["status"], "conflict")

        # Upload PNG via base64 + verify auto-suffix + fetch /attachments/<filename>
        tiny_png_b64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
        status, _, att1 = self._req(
            "POST",
            "/api/attachments",
            {"filename": "shot.png", "content_type": "image/png", "data_base64": tiny_png_b64},
        )
        self.assertEqual(status, 201)
        self.assertEqual(att1["filename"], "shot.png")
        self.assertEqual(att1["wikilink"], "![[shot.png]]")

        status, _, att2 = self._req(
            "POST",
            "/api/attachments",
            {"filename": "shot.png", "content_type": "image/png", "data_base64": tiny_png_b64},
        )
        self.assertEqual(status, 201)
        self.assertEqual(att2["filename"], "shot-2.png")

        # Reject invalid SVG upload
        svg_b64 = base64.b64encode(b"<svg></svg>").decode("ascii")
        status, _, _ = self._req(
            "POST",
            "/api/attachments",
            {"filename": "bad.svg", "content_type": "image/svg+xml", "data_base64": svg_b64},
        )
        self.assertEqual(status, 400)

        # Fetch saved image bytes
        req = urllib.request.Request(f"{self.base}/attachments/shot.png", method="GET")
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get("Content-Type"), "image/png")
            self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
            self.assertTrue(resp.read().startswith(b"\x89PNG"))

        # Reject attachment path traversal
        status, _, _ = self._req("GET", "/attachments/..%2FINDEX.md")
        self.assertEqual(status, 403)

    def test_system_files_forbidden_and_sync_now_and_batch_operations(self) -> None:
        (self.root / "ARCHITECTURE.md").write_text(
            "---\ntitle: Architecture\ntags: [arch]\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\n\n# Architecture\n",
            encoding="utf-8",
        )
        # System files hidden from notes, search, graph, and vault counts
        status, _, notes_list = self._req("GET", "/api/notes")
        self.assertEqual(status, 200)
        self.assertEqual(notes_list["count"], 0)

        status, _, summary = self._req("GET", "/api/vault")
        self.assertEqual(status, 200)
        self.assertEqual(summary["note_count"], 0)
        self.assertNotIn("index", [t["name"] for t in summary["tags"]])
        self.assertIn("sync", summary)

        # Direct API access/mutation on INDEX.md & ARCHITECTURE.md returns 403 PATH_FORBIDDEN
        for sys_name in ("INDEX.md", "ARCHITECTURE.md"):
            status, _, _ = self._req("GET", f"/api/notes/{sys_name}")
            self.assertEqual(status, 403)
            status, _, _ = self._req("PUT", f"/api/notes/{sys_name}", {"content": "overwrite"})
            self.assertEqual(status, 403)
            status, _, _ = self._req("DELETE", f"/api/notes/{sys_name}")
            self.assertEqual(status, 403)
            status, _, _ = self._req("POST", f"/api/notes/{sys_name}/rename", {"new_title": "Hijack"})
            self.assertEqual(status, 403)

        # Create 3 inbox notes for multi-select batch move & trash tests
        created = []
        for title in ("Batch One", "Batch Two", "Batch Three"):
            st, _, det = self._req("POST", "/api/notes", {"title": title, "folder": "00-inbox", "body": f"Body of {title}."})
            self.assertEqual(st, 201)
            created.append(det)

        # Batch move first two notes from 00-inbox -> 10-notes
        p1, p2, p3 = [c["note"]["path"] for c in created]
        status, _, moved = self._req("POST", "/api/notes/batch/move", {"paths": [p1, p2], "folder": "10-notes"})
        self.assertEqual(status, 200)
        self.assertEqual(len(moved["moved"]), 2)
        self.assertEqual(moved["errors"], [])
        new_p1, new_p2 = moved["moved"][0]["to"], moved["moved"][1]["to"]
        self.assertTrue(new_p1.startswith("10-notes/"))
        self.assertTrue(new_p2.startswith("10-notes/"))

        # External disk edit on p3 -> POST /api/sync/now imports it and records sync timestamp
        disk_p3 = self.root / p3
        disk_p3.write_text(disk_p3.read_text(encoding="utf-8") + "\nExternal edit.\n", encoding="utf-8")
        status, _, sync_res = self._req("POST", "/api/sync/now", {})
        self.assertEqual(status, 200)
        self.assertEqual(sync_res["imported"], 1)
        self.assertEqual(sync_res["conflicts"], 0)
        self.assertIsNotNone(sync_res["vault"]["sync"]["last_sync_at"])

        # Batch trash new_p1 cleanly while new_p2 has stale hash (conflict preserved, not lost!)
        disk_p2 = self.root / new_p2
        disk_p2.write_text(disk_p2.read_text(encoding="utf-8") + "\nConcurrent edit.\n", encoding="utf-8")
        status, _, btrash = self._req(
            "POST",
            "/api/notes/batch/trash",
            {
                "paths": [new_p1, new_p2],
                "base_hashes": {new_p2: "stale-hash-000"},
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(btrash["trashed"]), 1)
        self.assertEqual(len(btrash["conflicts"]), 1)
        self.assertTrue(disk_p2.is_file())  # Conflicted note NOT deleted

        # Batch restore trashed note via /api/trash/batch/restore
        tid = btrash["trashed"][0]["id"]
        status, _, brestore = self._req("POST", "/api/trash/batch/restore", {"ids": [tid]})
        self.assertEqual(status, 200)
        self.assertEqual(len(brestore["restored"]), 1)
        self.assertTrue((self.root / new_p1).is_file())

    def test_security_path_traversal_and_csrf_origin(self) -> None:
        status, _, _ = self._req("GET", "/api/notes/..%2F..%2Fetc%2Fpasswd")
        self.assertEqual(status, 403)

        status, _, _ = self._req("GET", "/api/notes/.git/config")
        self.assertEqual(status, 403)

        status, _, _ = self._req(
            "POST",
            "/api/notes",
            {"title": "CSRF Attempt"},
            headers={"Origin": "https://evil.example"},
        )
        self.assertEqual(status, 403)

    def test_static_export_self_contained(self) -> None:
        out = self.root / "dist" / "index.html"
        export_static_web(self.cfg, out)
        self.assertTrue(out.is_file())
        content = out.read_text(encoding="utf-8")
        self.assertIn("window.__AI_NOTES_SNAPSHOT__", content)
        self.assertNotIn('<link rel="stylesheet"', content)
        self.assertNotIn('<script type="module" src=', content)


if __name__ == "__main__":
    unittest.main()
