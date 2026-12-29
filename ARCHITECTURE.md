---
title: Architecture
tags: [system]
created: 2026-01-01
updated: 2026-01-01
---

# AI Notes — Architecture

## Principles

Concise + efficient + built to run for years. Vault files are canonical; any UI is a view. No sync may silently lose data or silently diverge.

## Components

- **Vault** (this directory): Markdown + frontmatter + `[[wikilinks]]`, Git history, Obsidian-compatible
- **Index** (`.vault-tools/vault.py`): incremental index (hash cache), validation (broken links / duplicate titles / missing frontmatter)
- **Manifest** (`.vault-manifest.json`): per-note hash at last sync, the base of the three-way merge
- **View** (web UI): stores a base hash per note for three-way merge, marks conflicts explicitly
- **Sync**: daily schedule + manual trigger; reconcile first, merge differences into files and commit, then converge

## Sync semantics (three-way merge)

Each note compares three versions: base (last sync), vault (file), view (UI).

- Only one side changed → accept that side, update base
- Both sides changed and differ → **conflict**: keep both versions, mark explicitly, wait for merge; never silently overwrite or silently diverge
- One side deleted, other changed → conflict; both deleted → delete

Design lesson: preventing overwrite is not enough. A sync that neither writes back nor merges lets divergence exist silently, and notes edited in the view stop receiving file updates. The three-way merge is the fix.

## Data rules

- Required frontmatter: `title` / `tags` / `created` / `updated`; titles are unique across the vault (they are link targets)
- Folders: `00-inbox`, `10-notes`, `20-projects`, `30-people`, `90-templates`; shard by year past ~1,000 notes per folder
- Commit pipeline: validate → build index → manifest → git commit (`.vault-tools/commit.sh`)

## Scale (measured)

- 10,008 notes: first index 2.8s, incremental 1.6s, full-text scan 0.3s, graph edge build 0.26s
- Graph view: neighbor view + tag/folder filters by default, node cap applied; never draw the full graph by default

## Backup and restore

- `.vault-tools/export.sh` packages the whole vault including Git history; restore is unzip-and-use, Obsidian opens it directly
- Take important exports with you; never treat any single cloud as the only backup
