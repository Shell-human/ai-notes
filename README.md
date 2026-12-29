<div align="center">

# AI Notes

**A local-first, Obsidian-compatible Markdown vault built for human + AI agent workflows — paired with a zero-dependency Apple HIG & Liquid Glass web view.**

*Concise · Efficient · Built to run for years.*

[![Validate](https://github.com/Shell-human/ai-notes/actions/workflows/validate.yml/badge.svg)](https://github.com/Shell-human/ai-notes/actions/workflows/validate.yml)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-0071ec)
![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero-34c759)
![WCAG AA 4.5:1](https://img.shields.io/badge/Contrast-WCAG_AA_%E2%89%A5_4.5:1-166d2d)
![License MIT](https://img.shields.io/badge/License-MIT-8e8e93)

English · [简体中文](README.zh-CN.md)

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/preview-dark.png">
  <source media="(prefers-color-scheme: light)" srcset=".github/assets/preview-light.png">
  <img alt="AI Notes — Apple HIG & Liquid Glass three-pane web view" src=".github/assets/preview-light.png" width="100%">
</picture>

</div>

---

## Philosophy

1. **Files are canonical.** Plain Markdown, YAML frontmatter, `[[wikilinks]]`, and Git history are the single source of truth. Any UI — Obsidian, the built-in web view, or a hosted Space — is just a replaceable view.
2. **Never silently lose data or diverge.** Every edit, soft-delete, purge, and rename runs through a deterministic four-state **three-way merge** (`base / vault / view`). Concurrent edits return `409 Conflict` and preserve both versions explicitly.
3. **Zero bloat, zero lock-in.** Pure Python 3.11+ standard library on the backend; vanilla HTML/CSS/ES modules with zero external CDN fonts or scripts on the frontend. Unzip a backup years from now and open it directly in Obsidian.

---

## Capabilities

| Area | What's Built In |
| --- | --- |
| **Canonical Vault** | Obsidian-compatible YAML frontmatter (`title`, `tags`, `aliases`, `created`, `updated`), code-block-aware `[[wikilinks]]`, full Unicode/CJK support, atomic disk writes (`temp + fsync + os.replace`). |
| **4-State Three-Way Merge** | Tracks `active`, `trashed`, `purged`, and `absent` states across `base / vault / view` via `.vault-manifest.json`. Soft-delete vs. edit and permanent-purge vs. stale edit both surface explicit conflicts preserving both versions. |
| **30-Day Recently Deleted** | Obsidian-native `.trash/` soft-delete store with 30-day retention, 1-click Undo banner, read-only preview, collision-safe restore, automatic expiration cleanup, and purge tombstones. |
| **Safe Title Rename** | Atomically updates frontmatter `title` and rewrites every prose `[[Old]]`, `[[Old#Anchor]]`, and `[[Old|Alias]]` reference vault-wide while skipping code blocks and protecting concurrently edited referencing notes from silent overwrite. |
| **Apple HIG Web View** | Adaptive three-pane split view (`>= 900px`) and floating 4-tab bar + `34pt` Large Title (`< 900px`), compact `Sync` pill visible in every view, multi-select batch Move & Trash with 1-click Undo, `⌘K` fuzzy command palette, `[[` & `#` autocomplete, literal source editors (`---` YAML-safe), unsaved-leave guard + draft recovery, and `760×420` proportional neighbor graph. |
| **Image Attachments** | Paste, drag-and-drop, or pick PNG/JPEG/GIF/WebP images into `attachments/` with magic-byte verification (SVG rejected), 10 MiB limit, automatic `-2`/`-3` suffixing, and inline `![[image.png]]` rendering. |
| **Scale & Validation** | Single-pass `stat (mtime_ns, size)` + SHA-256 incremental index, strict frontmatter/date/title/link validator, and `build-web` single-file offline HTML exporter. |

---

## Quick Start

### 1. Launch the built-in Apple HIG Web View

```bash
git clone https://github.com/Shell-human/ai-notes.git
cd ai-notes
python3 .vault-tools/vault.py serve --open
```

Opens at `http://127.0.0.1:8765/` (prints full clickable `http://<IP>:<port>/` addresses on startup, bound strictly to loopback by default with Origin CSRF checks and CSP headers).

### 2. Open directly in Obsidian

Open the repository folder as an existing vault in Obsidian. `.obsidian/app.json` is preconfigured for `00-inbox/`, `attachments/`, `.trash/`, and `alwaysUpdateLinks`.

### 3. Export a self-contained static snapshot

```bash
python3 .vault-tools/vault.py build-web --out dist/index.html
```

Produces a single offline HTML file embedding styles, scripts, vault index, and base64 image attachments — no server required.

---

## Sync & Lifecycle Architecture

```mermaid
flowchart LR
  Base[".vault-manifest.json<br/>(Sync Base)"] --> Merge{"Four-State<br/>Three-Way Merge"}
  Vault["Canonical Markdown<br/>+ .trash/"] --> Merge
  View["Web View / Space<br/>(base_hash + edit)"] --> Merge
  Merge -->|One side changed| Write["Atomic Write<br/>+ Advance Base"]
  Merge -->|Both changed & differ| Conflict["HTTP 409 Conflict<br/>Keep Both + Diff"]
  Conflict --> Resolve["Explicit Resolution<br/>Vault · View · Merged"]
```

- **One-sided change** (edit, soft-delete to `.trash/`, restore, purge) → converges cleanly and updates `.vault-manifest.json`.
- **Edit vs. Edit**, **Soft-delete vs. Edit**, or **Permanent Purge vs. Stale Offline Edit** → explicit `409 Conflict` stored in `.vault-state/conflicts.json` with unified diff and both versions intact.
- **Title Rename vs. Concurrent Reference Edit** → target `base_hash` drift aborts cleanly with zero files touched; referencing notes edited concurrently are queued as conflicts rather than silently overwritten.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the complete specification and sync contract.

---

## CLI & Agent Workflows

Every command supports `--json` for structured AI agent automation.

| Command | Purpose |
| --- | --- |
| `vault.py serve [--port 8765] [--open]` | Start the local Apple HIG web view and REST API |
| `vault.py validate [--strict]` | Check frontmatter, ISO dates, unique titles/aliases, and `[[wikilinks]]` |
| `vault.py build [--verify-hashes]` | Incrementally refresh `.vault-index.json` |
| `vault.py manifest` | Refresh `.vault-manifest.json` three-way merge base |
| `vault.py sync` | Reconcile disk changes and `.trash/` against `.vault-manifest.json` (same as Web `Sync` pill) |
| `vault.py new "Title" --folder 00-inbox --tags a,b` | Create a note with valid frontmatter and unique title check |
| `vault.py archive <path> --to 10-notes` | Move an inbox note to a permanent folder |
| `vault.py rename <path> "New Title" [--rename-file]` | Rename title and atomically update all `[[wikilinks]]` vault-wide |
| `vault.py attach /path/to/image.png` | Validate and copy an image into `attachments/` |
| `vault.py search "query" [--folder ...] [--tag ...]` | Ranked full-text + metadata search (Latin & CJK) |
| `vault.py graph --center "Note Title" --depth 2 --limit 40` | Bounded k-hop neighbor graph |
| `vault.py trash list \| delete \| restore \| purge` | Manage 30-day Recently Deleted notes (`.trash/`) |
| `vault.py conflicts` / `vault.py resolve <path> --strategy ...` | Inspect or resolve active three-way merge conflicts |
| `vault.py stats` / `vault.py bench --count 1000` | Vault health summary or synthetic scale benchmark |

### Web Keyboard Shortcuts

| Shortcut | Action |
| --- | --- |
| `⌘K` / `Ctrl+K` | Open Spotlight-style Command Palette (fuzzy search notes & commands) |
| `N` / `E` / `⌘S` | New note / Edit current note / Save changes |
| `[[` / `#` | In-editor note link and tag autocomplete (`↑↓`, `Enter`/`Tab`, `Esc`) |
| `/` / `I` / `⌘\` / `⇧⌘\` | Focus list search / Toggle inspector / Toggle outer sidebar / Toggle note list |

---

## Vault Layout & Measured Scale

```text
ai-notes/
├── 00-inbox/          Quick capture; triage and archive regularly
├── 10-notes/          Evergreen notes
├── 20-projects/       Active and archived projects
├── 30-people/         People & relationships
├── 90-templates/      Note, project, and person templates
├── attachments/       Validated image attachments (created on first upload)
├── .trash/            30-day Recently Deleted store (Obsidian-compatible)
├── .vault-tools/
│   ├── vault.py       CLI entrypoint (zero third-party dependencies)
│   ├── ai_notes/      Modular Python engine (parser, indexer, merge, trash, attachments, server)
│   ├── web/           Apple HIG & Liquid Glass web view
│   ├── commit.sh      Pipeline: validate -> conflict gate -> manifest -> git commit
│   ├── export.sh      Verified tar.gz backup (incl. Git history) + SHA-256 checksum
│   └── tests/         35 unit, merge, API, Markdown, security, and WCAG contrast audit tests
├── ARCHITECTURE.md    System doc: sync semantics, conflict matrix, and design specs (excluded from user notes)
└── INDEX.md           System doc: vault map (excluded from user notes)
```

**Measured performance** (`python3 .vault-tools/vault.py bench --count 1000`, Apple Silicon):
- **1,000 notes**: first index `45.9 ms` · incremental index `18.7 ms` · full-text search `22.7 ms` · 2-hop neighbor graph `0.3 ms`
- **10,000+ notes**: single-pass stat+hash caching keeps incremental updates sub-second; graph view always enforces a bounded k-hop node cap.

---

## Design & Accessibility

The built-in web view follows Apple Human Interface Guidelines via [`dickwu/apple-design-skill`](https://github.com/dickwu/apple-design-skill):

- **Two-layer material discipline**: Liquid Glass (`backdrop-filter`) is restricted exclusively to floating navigation chrome (sidebar, sticky toolbar, compact bottom tab bar); reading surfaces, grouped lists, graph cards, and sheets remain opaque semantic surfaces.
- **Verified contrast**: All 27 semantic tokens and text/background pairs are tested automatically in CI to satisfy **WCAG ≥ 4.5:1** across both light and dark modes.
- **Native system adaptation**: Follows OS `prefers-color-scheme` automatically (no manual theme switch) and honors `prefers-reduced-motion`, `prefers-reduced-transparency`, `prefers-contrast: more`, and `44×44 px` minimum touch targets.

---

## Testing & Backup

```bash
# Run all 35 unit, three-way merge, trash, rename, batch, Markdown, API, security & WCAG audit tests
python3 .vault-tools/tests/test_vault.py

# Engineering commit pipeline (validate -> conflict check -> manifest -> git commit)
.vault-tools/commit.sh --strict "describe your update"

# Verified full vault + Git history backup with SHA-256 checksum
.vault-tools/export.sh
```

## License

[MIT](LICENSE)
