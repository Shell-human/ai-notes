# AI Notes

An engineering-grade personal notes system: an Obsidian-compatible Markdown vault as the canonical store, maintained by an AI agent, with a web view on top.

**Principles: concise + efficient + built to run for years.** Files are canonical; any UI is a view. No sync may silently lose data or silently diverge.

English | [简体中文](README.zh-CN.md)

## Layout

```
00-inbox/   inbox — drop things here, agent archives them
10-notes/     notes
20-projects/     projects
30-people/     people
90-templates/     templates
.vault-tools/ index / validate / manifest / commit pipeline / tests / export
ARCHITECTURE.md  sync semantics, data rules, scale measurements
INDEX.md     root index with [[wikilinks]]
```

## How it works

- Notes are Markdown + frontmatter (`title` / `tags` / `created` / `updated`) + `[[wikilinks]]`. Titles are unique link targets. **Titles, body text and tags may be in any language** (English, Chinese, mixed); link parsing has no CJK restrictions.
- The agent maintains the vault: archive the inbox, tag, link, validate, commit. Inbox never piles up.
- Git is the version history. `.vault-tools/commit.sh` runs validate → index → manifest → commit as one pipeline.
- A web view (e.g. a Muse Space) renders folders, search, tags, backlinks and a neighbor graph. Sync between view and vault is a **three-way merge** (base / vault / view): one-sided changes converge, two-sided changes become explicit conflicts with both versions kept. See ARCHITECTURE.md.
- Scale-tested at 10,000 notes: first index ~2.8s, incremental ~1.6s, full-text scan ~0.3s.

## Quick start

```bash
python3 .vault-tools/vault.py validate   # broken links / duplicate titles / frontmatter
python3 .vault-tools/tests/test_vault.py # smoke tests
.vault-tools/commit.sh "my change"       # validate + index + manifest + git commit
.vault-tools/export.sh                   # tar.gz backup incl. Git history
```

Open the directory in Obsidian directly — it is a standard vault.

## License

MIT
