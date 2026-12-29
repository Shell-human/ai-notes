# AI Notes

An engineering-grade personal notes system: an Obsidian-compatible Markdown vault as the canonical store, maintained by an AI agent, with a built-in Apple-HIG / Liquid Glass web view on top.

**Principles: concise + efficient + built to run for years.** Files are canonical; any UI is a view. No sync may silently lose data or silently diverge.

English | [简体中文](README.zh-CN.md)

## Layout

```
00-inbox/       inbox — capture quickly, archive cleanly
10-notes/       permanent notes
20-projects/    active and archived projects
30-people/      people & relationships
90-templates/   note, project, and person templates
.vault-tools/
  vault.py      CLI entrypoint (zero third-party Python dependencies)
  ai_notes/     modular engine: parser, indexer, validator, merge, search, graph, server
  web/          Apple HIG & Liquid Glass web view (zero external CDN assets)
  commit.sh     hardened pipeline: validate -> conflict check -> manifest -> commit
  export.sh     verified tar.gz + SHA-256 backup incl. Git history
  tests/        unit, integration, three-way merge, and WCAG contrast audit suite
ARCHITECTURE.md sync semantics, data rules, scale & design specs
INDEX.md        root index with [[wikilinks]]
```

## Capabilities

- **Obsidian-compatible canonical Markdown**: YAML frontmatter (`title`, `tags`, `aliases`, `created`, `updated`), code-block-aware `[[wikilinks]]`, full Unicode/CJK support, atomic disk writes (`temp + fsync + os.replace`).
- **Incremental indexing & strict validation**: `stat (mtime_ns, size)` + SHA-256 cache scales effortlessly to 10k+ notes; validates frontmatter, ISO dates, unique titles/aliases, broken links, self-links, and shard thresholds.
- **True three-way merge sync & 30-day Recently Deleted (`.trash/`)**: compares `base / vault / view` across `active / trashed / purged / absent` states. Deletes move notes to Obsidian-compatible `.trash/` for 30 days with 1-click Undo/Restore and auto-expiry; soft-delete-vs-edit and purge-vs-edit both surface as explicit `409 Conflict` preserving both versions.
- **Built-in Apple HIG / Liquid Glass web view**:
  - Two-layer material discipline: Liquid Glass only on functional chrome (sidebar, sticky toolbar, compact tab bar); opaque semantic surfaces for reading, editing, lists, and sheets.
  - Adaptive compact (`< 900px` tab bar) and regular (`>= 900px` three-pane split view) layouts.
  - Verified WCAG ≥ 4.5:1 contrast across all light and dark token pairs; respects system dark mode, reduced motion, reduced transparency, and increased contrast.
  - Full-text search, `⌘K` fuzzy command palette, `[[` wikilink & `#` tag editor autocomplete, unsaved-change guard with `localStorage` draft recovery, atomic rename with vault-wide link propagation, image paste/drop to `attachments/`, bounded k-hop neighbor graph, backlinks inspector, inbox archiving, Recently Deleted, and visual conflict resolution sheet.

## Quick start

```bash
# Launch the local Apple-HIG Web View (http://127.0.0.1:8765)
python3 .vault-tools/vault.py serve --open

# Export a self-contained static HTML snapshot
python3 .vault-tools/vault.py build-web --out dist/index.html

# Vault maintenance & agent workflows (add --json for structured agent output)
python3 .vault-tools/vault.py validate --strict
python3 .vault-tools/vault.py new "System Design Notes" --folder 00-inbox --tags architecture
python3 .vault-tools/vault.py archive 00-inbox/System-Design-Notes.md --to 10-notes
python3 .vault-tools/vault.py rename 10-notes/System-Design-Notes.md "Distributed Systems Notes"
python3 .vault-tools/vault.py attach /path/to/diagram.png
python3 .vault-tools/vault.py search "three-way merge"
python3 .vault-tools/vault.py graph --center Architecture --depth 2 --limit 40
python3 .vault-tools/vault.py stats
python3 .vault-tools/vault.py conflicts
python3 .vault-tools/vault.py trash list
python3 .vault-tools/vault.py trash delete 10-notes/System-Design-Notes.md
python3 .vault-tools/vault.py trash restore 10-notes/System-Design-Notes.md
python3 .vault-tools/vault.py trash purge --expired

# Tests, benchmark, commit pipeline, and verified backup
python3 .vault-tools/tests/test_vault.py
python3 .vault-tools/vault.py bench --count 1000
.vault-tools/commit.sh "my change"
.vault-tools/export.sh
```

Open the directory in Obsidian directly — it remains a 100% standard vault.

## License

MIT
