<div align="center">

# AI Notes

**An AI-Agent-native Markdown knowledge vault — safe, structured long-term memory for autonomous agents, 100% compatible with Obsidian and paired with a zero-dependency Apple HIG web view for human review.**

*Built for AI agents to read, write, link, and maintain · Built for humans to trust for years.*

[![Validate](https://github.com/Shell-human/ai-notes/actions/workflows/validate.yml/badge.svg)](https://github.com/Shell-human/ai-notes/actions/workflows/validate.yml)
![AI Agents Ready](https://img.shields.io/badge/AI_Agents-CLI_%2B_JSON_%2B_REST-007aff)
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

## Why Built for AI Agents

Most note apps treat AI as a bolted-on chat sidebar over an opaque database. **AI Notes is engineered from the ground up as an external memory & knowledge layer that AI agents can safely operate alongside humans** — compatible with Claude Code, Codex, Cursor, Gemini / Antigravity, OpenClaw / Muse, and any shell- or HTTP-capable agent.

| Agent Challenge | How AI Notes Solves It |
| --- | --- |
| **Fragile file parsing & scraping** | Every vault operation is exposed through a **zero-dependency CLI (`--json`)** and local **REST API** with deterministic JSON payloads and exit codes. |
| **Context-window bloat** | Instead of stuffing whole folders into prompts, agents query **ranked Latin + CJK search** (`22.7 ms` / 1k notes) and a **bounded k-hop neighbor graph** (`0.3 ms`) to load only the exact neighborhood needed. |
| **Agent vs. Human overwrite races** | Every write, soft-delete, purge, and rename runs through a **four-state three-way merge** (`base / vault / view`). Concurrent edits never silently clobber each other — they return `409 Conflict` with unified diff and both versions intact. |
| **Hallucinated frontmatter & broken links** | `validate --strict` and `commit.sh` act as a hard **schema & graph guardrail** (YAML frontmatter, ISO dates, unique titles/aliases, valid `[[wikilinks]]`) before an agent commits; `rename` atomically rewrites every `[[wikilink]]` vault-wide while skipping code blocks. |
| **Accidental agent deletion** | Soft deletes move notes into Obsidian-native 30-day `.trash/` with collision-safe restore and purge tombstones, so offline edits against purged notes surface cleanly instead of vanishing. |
| **System-prompt / vault-map pollution** | Root `INDEX.md` and `ARCHITECTURE.md` give agents a clean machine-readable vault map while staying **strictly isolated (`403 PATH_FORBIDDEN`)** from user note lists, search, graph, and sync payloads. |
| **Zero setup friction** | Pure Python 3.11+ standard library (`vault.py` runs immediately with no `pip install`, no vector DB daemon, and no vendor lock-in). |

---

## Plug Into Any AI Agent (30 Seconds)

### 1. Typical Agent Tool Loop

Every subcommand accepts the top-level `--json` flag for deterministic tool calling:

```bash
# 1. Retrieve relevant context without flooding the prompt
python3 .vault-tools/vault.py --json search "three-way merge" --limit 8
python3 .vault-tools/vault.py --json graph --center "Three-Way Merge Sync" --depth 2 --limit 25

# 2. Capture, link, or safely rename notes with schema checks
python3 .vault-tools/vault.py --json new "Meeting Decisions" --folder 00-inbox --tags "project,decisions"
python3 .vault-tools/vault.py --json rename 00-inbox/Meeting-Decisions.md "Q2 Architecture Decisions"

# 3. Validate frontmatter & links, check conflicts, advance manifest, and commit
.vault-tools/commit.sh --strict "agent: capture Q2 architecture decisions"
```

### 2. Drop-In Instructions for `AGENTS.md` / `CLAUDE.md` / Agent Skills

Paste this block into your coding or personal assistant agent instructions so it maintains your vault safely:

```markdown
## AI Notes Vault Rules
- Read `ARCHITECTURE.md` and `INDEX.md` for vault conventions, but never edit them as user notes.
- Retrieve context with `python3 .vault-tools/vault.py --json search "<query>"` and `python3 .vault-tools/vault.py --json graph --center "<Title>" --depth 2 --limit 25` instead of reading the entire vault.
- Create/modify notes via `vault.py --json new | archive | rename | trash` or valid YAML frontmatter (`title`, `tags`, `created`, `updated`) and unique `[[Title]]` wikilinks.
- Never overwrite unresolved conflicts (`vault.py --json conflicts`); finish changes with `.vault-tools/commit.sh --strict "<summary>"`.
```

---

## Human-in-the-Loop Interfaces

Agents work directly against canonical Markdown, the CLI, or the local HTTP API; humans review, edit, and organize through whichever interface fits the moment:

### 1. Built-in Apple HIG & Liquid Glass Web View

```bash
git clone https://github.com/Shell-human/ai-notes.git
cd ai-notes
python3 .vault-tools/vault.py serve --open
```

Opens at `http://127.0.0.1:8765/` (prints full clickable `http://<IP>:<port>/` addresses on startup, bound strictly to loopback by default with Origin CSRF verification and strict CSP headers).

### 2. Native Obsidian Compatibility

Open the repository folder as an existing vault in Obsidian. `.obsidian/app.json` is preconfigured for `00-inbox/`, `attachments/`, `.trash/`, and `alwaysUpdateLinks`.

### 3. Single-File Offline Snapshot

```bash
python3 .vault-tools/vault.py build-web --out dist/index.html
```

Exports a self-contained HTML bundle embedding styles, scripts, vault index, and base64 image attachments — no server required.

---

## Core Philosophy

1. **Files are canonical.** Plain Markdown, YAML frontmatter, `[[wikilinks]]`, and Git history are the single source of truth. Any agent, Obsidian instance, built-in web view, or remote Space is a replaceable client over the same files.
2. **Never silently lose data or diverge.** Human and agent concurrency runs through a deterministic four-state **three-way merge** (`base / vault / view`). Conflicts return `409 Conflict` and preserve both versions explicitly.
3. **Zero bloat, zero lock-in.** Pure Python 3.11+ standard library on the backend; vanilla HTML/CSS/ES modules with zero external CDN fonts or scripts on the frontend. Unzip a backup years from now and open it directly in Obsidian.

---

## Human + Agent Sync Architecture

```mermaid
flowchart LR
  Base[".vault-manifest.json<br/>(Sync Base)"] --> Merge{"Four-State<br/>Three-Way Merge"}
  Vault["AI Agent / Obsidian<br/>(Canonical Markdown + .trash/)"] --> Merge
  View["Web View / Space<br/>(base_hash + Human Edits)"] --> Merge
  Merge -->|One side changed| Write["Atomic Write<br/>+ Advance Base"]
  Merge -->|Both changed & differ| Conflict["HTTP 409 Conflict<br/>Keep Both + Diff"]
  Conflict --> Resolve["Explicit Resolution<br/>Vault · View · Merged"]
```

- **One-sided change** (agent write, human edit, soft-delete to `.trash/`, restore, purge) → converges atomically and updates `.vault-manifest.json`.
- **Edit vs. Edit**, **Soft-delete vs. Edit**, or **Permanent Purge vs. Stale Offline Edit** → explicit `409 Conflict` persisted in `.vault-state/conflicts.json` with unified diff and both versions intact.
- **Title Rename vs. Concurrent Reference Edit** → target `base_hash` drift aborts cleanly with zero files touched; concurrently edited referencing notes are queued as conflicts rather than silently overwritten.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the complete protocol and sync contract.

---

## Capabilities

| Area | What's Built In |
| --- | --- |
| **Agent-Ready CLI & REST API** | Top-level `--json` mode on every command plus local REST API (`/api/notes`, `/api/search`, `/api/graph`, `/api/sync/now`, `/api/notes/batch/*`, `/api/trash/*`, `/api/conflicts/*`) with strict vault path containment. |
| **Canonical Vault** | Obsidian-compatible YAML frontmatter (`title`, `tags`, `aliases`, `created`, `updated`), code-block-aware `[[wikilinks]]`, full Unicode/CJK support, atomic disk writes (`temp + fsync + os.replace`). |
| **4-State Three-Way Merge** | Tracks `active`, `trashed`, `purged`, and `absent` states across `base / vault / view` via `.vault-manifest.json`, safeguarding concurrent AI agent and human edits. |
| **30-Day Recently Deleted** | Obsidian-native `.trash/` soft-delete store with 30-day retention, 1-click Undo banner, read-only preview, collision-safe restore, automatic expiration cleanup, and purge tombstones. |
| **Safe Title Rename** | Atomically updates frontmatter `title` and rewrites every prose `[[Old]]`, `[[Old#Anchor]]`, and `[[Old|Alias]]` reference vault-wide while skipping code blocks and protecting concurrent edits. |
| **Apple HIG Web View** | Adaptive three-pane split view (`>= 900px`) and floating 4-tab bar + `34pt` Large Title (`< 900px`), compact `Sync` pill visible across all views, multi-select batch Move & Trash with Undo, `⌘K` fuzzy command palette, `[[` & `#` autocomplete, literal source editors (`---` YAML-safe), unsaved-leave guard + draft recovery, and `760×420` proportional neighbor graph. |
| **Image Attachments** | Paste, drag-and-drop, pick, or CLI-attach PNG/JPEG/GIF/WebP images into `attachments/` with magic-byte verification (SVG rejected), 10 MiB limit, automatic `-2`/`-3` suffixing, and inline `![[image.png]]` rendering. |
| **Scale & Validation** | Single-pass `stat (mtime_ns, size)` + SHA-256 incremental index, strict frontmatter/date/title/link validator, and `build-web` single-file offline HTML exporter. |

---

## CLI Reference & Shortcuts

Prefix any command with `--json` (e.g. `vault.py --json search "query"`) for structured agent output.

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
| `vault.py graph --center "Note Title" --depth 2 --limit 40` | Bounded k-hop neighbor graph for token-efficient context loading |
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
│   ├── vault.py       CLI entrypoint (zero third-party dependencies, --json ready)
│   ├── ai_notes/      Modular Python engine (parser, indexer, merge, trash, attachments, server)
│   ├── web/           Apple HIG & Liquid Glass web view
│   ├── commit.sh      Agent-safe pipeline: validate -> conflict gate -> manifest -> git commit
│   ├── export.sh      Verified tar.gz backup (incl. Git history) + SHA-256 checksum
│   └── tests/         35 unit, merge, API, Markdown, security, and WCAG contrast audit tests
├── ARCHITECTURE.md    System doc: sync semantics, conflict matrix, and specs (excluded from user notes)
└── INDEX.md           System doc: machine- & human-readable vault map (excluded from user notes)
```

**Measured performance** (`python3 .vault-tools/vault.py bench --count 1000`, Apple Silicon):
- **1,000 notes**: first index `45.9 ms` · incremental index `18.7 ms` · full-text search `22.7 ms` · 2-hop neighbor graph `0.3 ms`
- **10,000+ notes**: single-pass stat+hash caching keeps incremental updates sub-second; graph queries always enforce a bounded k-hop node cap.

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
