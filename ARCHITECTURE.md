---
title: Architecture
tags: [system]
created: 2026-01-01
updated: 2026-12-29
---

# AI Notes — Architecture

## Principles

Concise + efficient + built to run for years. Vault files are canonical; any UI is a view. No sync may silently lose data or silently diverge.

## Components

- **Vault** (this directory): Markdown + YAML frontmatter + `[[wikilinks]]`, Git history, Obsidian-compatible
- **Toolkit package** (`.vault-tools/ai_notes/`): zero-dependency Python 3.11+ modular engine behind `.vault-tools/vault.py`:
  - `parser.py`: YAML frontmatter (inline & block lists, quotes, aliases, CRLF/BOM normalization), code-block-aware `[[wikilink]]` extraction, CJK-safe word counting
  - `storage.py`: atomic temp-file + `fsync` + `os.replace` writes, canonical LF-normalized SHA-256 hashing, strict vault path containment
  - `indexer.py`: single-pass `stat (mtime_ns, size)` + SHA-256 incremental index with backlinks, tag inverted index, folder counts, broken links, and orphan detection
  - `validator.py`: structured diagnostics for missing frontmatter/fields, invalid ISO dates, exact & case-colliding duplicate titles, duplicate aliases, self-links, broken wikilinks, and folder shard thresholds
  - `merge.py` & `trash.py`: deterministic 4-state three-way merge engine (`base / vault / view` across `active`, `trashed`, `purged`, `absent`), Obsidian-compatible `.trash/` soft-delete storage (30-day retention + `.trash/.trash-index.json` + purge tombstones), manifest base tracking (`.vault-manifest.json`), and explicit conflict persistence (`.vault-state/conflicts.json`)
  - `attachments.py`: validated image attachment storage in `attachments/` (PNG/JPEG/GIF/WebP verified by magic bytes, 10 MiB limit, SVG rejected, auto-suffixed filenames, atomic binary writes)
  - `manager.py`: high-level note workflows including atomic title rename with vault-wide `[[wikilink]]` propagation (preserving anchors `#heading`, aliases `|alias`, code blocks, comments, and concurrency safety) and multi-select batch move/trash/restore
  - `search.py` & `graph.py`: CJK-aware field-weighted full-text search and bounded k-hop neighbor subgraph builder with configurable node cap
  - `server.py`: local `ThreadingHTTPServer` bound to `127.0.0.1` (printing full clickable `http://<IP>:<port>/` startup URLs) with CSRF Origin verification, strict CSP headers, REST API (`/api/sync/now`, `/api/notes/batch/*`), and single-file static HTML snapshot export (`build-web`)
- **Web View** (`.vault-tools/web/`): Apple Human Interface Guidelines & Liquid Glass interface built with zero external runtime dependencies:
  - Strict two-layer material discipline: Liquid Glass only on floating functional chrome (toolbar, sidebar, compact tab bar); opaque semantic surfaces on the content layer
  - Verified WCAG ≥ 4.5:1 text contrast across all light and dark semantic token pairs
  - Automatic system appearance (`prefers-color-scheme`), plus `prefers-reduced-motion`, `prefers-reduced-transparency`, and `prefers-contrast: more`
  - Strict single prominent CTA ceiling (`<= 1` prominent button per view), compact `Sync Now` pill (`30px` visual / `44px` hit target) visible across every mode + quiet 1-line sidebar sync footer, `860px` centered `760×420` proportional neighbor graph, multi-select batch Move & Trash (`Undo` supported), and literal source editors (`autocorrect="off" autocapitalize="off" spellcheck="false"` + `beforeinput` guard so YAML `---` frontmatter never mutates)
  - Built-in Three-Way Merge Conflict Resolution Sheet so concurrent edits on disk and in the UI never overwrite each other

## Sync semantics (three-way merge + Recently Deleted)

Each note carries a lifecycle state (`active` | `trashed` | `purged` | `absent`) plus content hash, compared across three versions: **base** (last sync), **vault** (canonical file / `.trash/` on disk), and **view** (UI).

- Only one side changed (edit, soft-delete to `.trash/`, restore, or purge) → accept that side atomically, advance base
- Both sides changed identically → converged, advance base
- **Edit vs Edit** → **conflict**: return HTTP `409 Conflict`, persist both versions + unified diff in `.vault-state/conflicts.json`, never overwrite canonical file
- **Soft-delete (trash) vs Edit** → **conflict**: keep both versions so neither the delete intent nor the concurrent edit is silently discarded
- **Permanent purge (manual or 30-day expiry) vs Stale Edit** → **conflict** (NOT silent drop and NOT silent resurrection): `.trash/.trash-index.json` records a purge tombstone (`purged[path]`), so an offline edit against a pre-purge `base_hash` becomes an explicit conflict letting the user choose **Restore Edited Version** or **Confirm Permanent Delete**. By contrast, an intentional brand-new note created with `base_hash = null` after a purge creates cleanly and clears the old tombstone.
- **Permanent purge vs Restore** → **conflict**; **Both purged / deleted** → delete cleanly

### System files isolation (`INDEX.md` & `ARCHITECTURE.md`)

- `INDEX.md` and `ARCHITECTURE.md` at vault root are repository/system documentation, **not user notes**.
- They remain on disk in the vault, but are strictly excluded from note indexing, counts, search, tags, neighbor graph, Recently Deleted, and `.vault-manifest.json`.
- Direct API read/write/delete/rename requests targeting system files return HTTP `403 PATH_FORBIDDEN`.
- Three-way sync (`reconcile_vault_with_view`, `apply_view_write`, `sync_now`) ignores system file entries completely (reported under `ignored_system_files`): they never create, modify, delete, or conflict, and deletion from any view never propagates back to disk.

### Recently Deleted (`.trash/`)

- Follows Apple Notes "Recently Deleted" semantics and Obsidian's native `.trash/` convention (`"trashOption": "local"` in `.obsidian/app.json`)
- Soft-deleted notes move to `.trash/<id>.md` with metadata in `.trash/.trash-index.json` (`original_path`, `deleted_at`, `expires_at` = +30 days)
- `.trash/` is excluded from normal note indexing, full-text search, neighbor graph, and validation so deleted notes never pollute active views
- Expired items (`now >= expires_at`) are automatically purged on access/maintenance, recording a tombstone (`reason: "expired"`) pruned after 90 days
- Restore checks both path and title collisions so restoring an older note never overwrites an existing active note

### Title rename & concurrent link-update semantics (mirrored by Muse Space)

Because note titles are unique link targets (`[[Title]]`), renaming a note updates both the target note's frontmatter `title` and every prose reference across the vault (`[[Old]]`, `[[Old#Heading]]`, `[[Old|Alias]]`, `[[Old#Heading|Alias]]`), while strictly skipping frontmatter, fenced code blocks, inline code, HTML comments, embeds (`![[...]]`), and escaped brackets.

Concurrency rules when renaming in Vault or syncing a rename from Muse Space:

- **Target note concurrency**: rename carries the caller's `base_hash`. If the target file changed on disk since `base_hash`, the rename returns HTTP `409 Conflict` immediately and touches **zero files** (target and referencing notes remain untouched until resolved).
- **Clean referencing notes**: every referencing note without an active conflict (and matching `expected_hashes[path]` when supplied by a syncing view/Space) is rewritten in memory first and committed atomically via `write_text_atomic`, advancing `.vault-manifest.json` and rebuilding `.vault-index.json`.
- **Concurrently edited referencing notes**: if a referencing note `R` already has an unresolved conflict in `.vault-state/conflicts.json`, OR if its disk hash drifted from the syncing client's `expected_hashes[R]`, `R` is **never silently overwritten**. The canonical disk version of `R` stays intact and an explicit `MergeConflict` is recorded containing `vault_content` (disk) and `view_content` (link-rewritten proposal) for manual resolution.
- **Title uniqueness**: renaming fails with HTTP `400` before touching any file if another active note already uses the new title (case-insensitive check).

### Image attachments (`attachments/`)

- Paste, drag-and-drop, or file-picker uploads write validated binary images into `attachments/` (matching `.obsidian/app.json`'s `attachmentFolderPath`) and insert Obsidian embeds `![[<filename>]]`.
- Allowed formats: PNG, JPEG, GIF, WebP — verified by both MIME/extension and file magic bytes (SVG rejected to prevent stored XSS); maximum size 10 MiB; colliding filenames receive automatic numeric suffixes (`-2`, `-3`, ...).

Design lesson: preventing overwrite is not enough. A sync that neither writes back nor merges lets divergence exist silently, and hard-deleting without a reversible trash or purge tombstones makes accidental deletion painful and post-purge offline edits ambiguous. Four-state three-way merge + `.trash/` solves both.

## Data rules

- Required frontmatter: `title` / `tags` / `created` / `updated`; titles are unique across the vault (they are link targets; `aliases` are also supported)
- Folders: `00-inbox`, `10-notes`, `20-projects`, `30-people`, `90-templates`; shard by year past ~1,000 notes per folder
- Commit pipeline: validate → conflict check → build index → manifest → git commit (`.vault-tools/commit.sh`)

## Scale & performance

- Incremental indexing uses a `(mtime_ns, size)` fast path backed by SHA-256 verification so unchanged notes require zero file reads
- Graph view always computes a bounded k-hop neighborhood around the focal note (default 2 hops, 40-node cap) with folder/tag filters — never draws the full graph by default
- Reproducible benchmark built in: `python3 .vault-tools/vault.py bench --count 1000`

## Backup and restore

- `.vault-tools/export.sh` packages the whole vault including Git history, verifies archive readability, and writes a `.sha256` checksum alongside the tarball
- Restore is unzip-and-use; Obsidian opens it directly
- Related root map: [[Index]]
