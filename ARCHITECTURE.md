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
- **Toolkit package** (`.vault-tools/ai_notes/`): zero-dependency Python 3.10+ modular engine behind `.vault-tools/vault.py`:
  - `parser.py`: YAML frontmatter (inline & block lists, quotes, aliases, CRLF/BOM normalization), code-block-aware `[[wikilink]]` extraction, CJK-safe word counting
  - `storage.py`: atomic temp-file + `fsync` + `os.replace` writes, canonical LF-normalized SHA-256 hashing, strict vault path containment
  - `indexer.py`: single-pass `stat (mtime_ns, size)` + SHA-256 incremental index with backlinks, tag inverted index, folder counts, broken links, and orphan detection
  - `validator.py`: structured diagnostics for missing frontmatter/fields, invalid ISO dates, exact & case-colliding duplicate titles, duplicate aliases, self-links, broken wikilinks, and folder shard thresholds
  - `merge.py`: deterministic three-way merge engine (`base / vault / view`), manifest base tracking (`.vault-manifest.json`), local base content snapshots, and explicit conflict persistence (`.vault-state/conflicts.json`)
  - `search.py` & `graph.py`: CJK-aware field-weighted full-text search and bounded k-hop neighbor subgraph builder with configurable node cap
  - `server.py`: local `ThreadingHTTPServer` bound to `127.0.0.1` with CSRF Origin verification, strict CSP headers, REST API, and single-file static HTML snapshot export (`build-web`)
- **Web View** (`.vault-tools/web/`): Apple Human Interface Guidelines & Liquid Glass interface built with zero external runtime dependencies:
  - Strict two-layer material discipline: Liquid Glass only on floating functional chrome (toolbar, sidebar, compact tab bar); opaque semantic surfaces on the content layer
  - Verified WCAG ≥ 4.5:1 text contrast across all light and dark semantic token pairs
  - Automatic system appearance (`prefers-color-scheme`), plus `prefers-reduced-motion`, `prefers-reduced-transparency`, and `prefers-contrast: more`
  - Built-in Three-Way Merge Conflict Resolution Sheet so concurrent edits on disk and in the UI never overwrite each other

## Sync semantics (three-way merge)

Each note compares three versions: **base** (last sync), **vault** (canonical file on disk), and **view** (UI edit).

- Only one side changed → accept that side, write atomically, advance base
- Both sides changed identically → converged, advance base
- Both sides changed and differ → **conflict**: return HTTP `409 Conflict`, persist both versions + unified diff in `.vault-state/conflicts.json`, never overwrite the canonical file, and wait for explicit resolution (`vault` / `view` / `merged`)
- One side deleted, other changed → **conflict**; both deleted → delete cleanly

Design lesson: preventing overwrite is not enough. A sync that neither writes back nor merges lets divergence exist silently, and notes edited in the view stop receiving file updates. The three-way merge is the fix.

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
