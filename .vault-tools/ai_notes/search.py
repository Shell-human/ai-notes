"""Fast CJK-aware ranked full-text & metadata search across the vault."""

from __future__ import annotations

import re
from typing import Iterable

from .config import VaultConfig
from .indexer import IndexBuildResult
from .models import NoteRecord, SearchHit
from .parser import parse_frontmatter
from .storage import hash_file


TOKEN_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]+|[A-Za-z0-9_'-]+")


def tokenize_query(query: str) -> list[str]:
    """Tokenize mixed Latin/CJK search queries cleanly."""
    tokens = [t.casefold() for t in TOKEN_RE.findall(query)]
    return [t for t in tokens if t]


def _extract_snippet(body: str, query_lower: str, tokens: list[str], radius: int = 80) -> str:
    clean = re.sub(r"\s+", " ", body).strip()
    if not clean:
        return ""
    lower = clean.casefold()
    pos = lower.find(query_lower)
    if pos < 0:
        for tok in tokens:
            pos = lower.find(tok)
            if pos >= 0:
                break
    if pos < 0:
        return clean[: radius * 2] + ("…" if len(clean) > radius * 2 else "")
    start = max(0, pos - radius)
    end = min(len(clean), pos + len(query_lower) + radius)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(clean) else ""
    return f"{prefix}{clean[start:end].strip()}{suffix}"


def search_vault(
    config: VaultConfig,
    index: IndexBuildResult,
    query: str,
    *,
    folder: str | None = None,
    tag: str | None = None,
    limit: int = 50,
    include_body: bool = True,
) -> list[SearchHit]:
    """Search titles, tags, headings, aliases, and full note bodies with field weighting."""
    q = query.strip()
    candidates: Iterable[NoteRecord] = index.notes
    if folder:
        candidates = [n for n in candidates if n.folder == folder]
    if tag:
        candidates = [n for n in candidates if tag in n.tags]

    if not q:
        ordered = sorted(
            candidates,
            key=lambda n: (n.updated or "", n.title.casefold()),
            reverse=True,
        )
        return [
            SearchHit(
                path=n.path,
                title=n.title,
                folder=n.folder,
                tags=n.tags,
                score=1.0,
                snippet=n.excerpt,
                matched_fields=(),
                updated=n.updated,
            )
            for n in ordered[:limit]
        ]

    q_lower = q.casefold()
    tokens = tokenize_query(q)
    if not tokens:
        tokens = [q_lower]

    hits: list[SearchHit] = []
    for note in candidates:
        score = 0.0
        matched_fields: list[str] = []

        title_l = note.title.casefold()
        if q_lower == title_l:
            score += 20.0
            matched_fields.append("title")
        elif q_lower in title_l:
            score += 12.0
            matched_fields.append("title")
        else:
            title_hits = sum(1 for t in tokens if t in title_l)
            if title_hits:
                score += 6.0 * (title_hits / len(tokens))
                matched_fields.append("title")

        aliases_l = " ".join(note.aliases).casefold()
        if aliases_l and (q_lower in aliases_l or any(t in aliases_l for t in tokens)):
            score += 7.0
            matched_fields.append("alias")

        tags_l = [t.casefold() for t in note.tags]
        if any(q_lower == t or any(tok == t for tok in tokens) for t in tags_l):
            score += 8.0
            matched_fields.append("tag")
        elif any(q_lower in t or any(tok in t for tok in tokens) for t in tags_l):
            score += 4.5
            matched_fields.append("tag")

        headings_l = " ".join(note.headings).casefold()
        if headings_l:
            if q_lower in headings_l:
                score += 5.0
                matched_fields.append("heading")
            else:
                h_hits = sum(1 for t in tokens if t in headings_l)
                if h_hits:
                    score += 3.0 * (h_hits / len(tokens))
                    matched_fields.append("heading")

        snippet = note.excerpt
        if include_body:
            note_file = config.root / note.path
            if note_file.is_file():
                text, _, _ = hash_file(note_file)
                _, body = parse_frontmatter(text)
                body_l = body.casefold()
                if q_lower in body_l:
                    occurrences = min(body_l.count(q_lower), 8)
                    score += 4.0 + 0.5 * occurrences
                    matched_fields.append("body")
                    snippet = _extract_snippet(body, q_lower, tokens)
                else:
                    matched_toks = [t for t in tokens if t in body_l]
                    if matched_toks:
                        coverage = len(matched_toks) / len(tokens)
                        score += 2.5 * coverage
                        matched_fields.append("body")
                        snippet = _extract_snippet(body, q_lower, matched_toks)

        if score > 0:
            hits.append(
                SearchHit(
                    path=note.path,
                    title=note.title,
                    folder=note.folder,
                    tags=note.tags,
                    score=score,
                    snippet=snippet,
                    matched_fields=tuple(dict.fromkeys(matched_fields)),
                    updated=note.updated,
                )
            )

    hits.sort(key=lambda h: (-h.score, h.title.casefold()))
    return hits[:limit]
