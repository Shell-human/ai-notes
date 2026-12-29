"""Industrial-grade Markdown frontmatter, wikilink, and structure parser."""

from __future__ import annotations

import pathlib
import re
from typing import Any

from .config import VaultConfig
from .models import Frontmatter, NoteRecord, WikiLink
from .storage import hash_file, hash_text, normalize_newlines, note_folder_key


FRONTMATTER_RE = re.compile(r"\A---[ \t]*\n(.*?)\n(?:---|\.\.\.)[ \t]*(?:\n|\Z)", re.DOTALL)
FENCED_CODE_RE = re.compile(r"(?m)^[ \t]*(`{3,}|~{3,})[^\n]*\n.*?\n[ \t]*\1[ \t]*$", re.DOTALL)
INLINE_CODE_RE = re.compile(r"(`+)(?:(?!\1).)+?\1")
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
WIKILINK_RE = re.compile(r"(?<!\\)(!)?\[\[([^\]|#\n]+)(?:#([^\]|\n]*))?(?:\|([^\]\n]*))?\]\]")
HEADING_RE = re.compile(r"(?m)^(#{1,6})\s+(.+?)\s*#*\s*$")
WORD_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]|[A-Za-z0-9_'-]+")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?)?$")


def _unquote(value: str) -> str:
    val = value.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        inner = val[1:-1]
        if val[0] == '"':
            inner = (
                inner.replace('\\"', '"')
                .replace("\\n", "\n")
                .replace("\\t", "\t")
                .replace("\\\\", "\\")
            )
        else:
            inner = inner.replace("''", "'")
        return inner
    return val


def _parse_inline_list(raw: str) -> list[str]:
    inner = raw.strip()
    if inner.startswith("[") and inner.endswith("]"):
        inner = inner[1:-1].strip()
    if not inner:
        return []
    items: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    escaped = False
    for ch in inner:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == "\\" and quote == '"':
            escaped = True
            buf.append(ch)
            continue
        if quote is not None:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
            continue
        if ch == ",":
            token = _unquote("".join(buf))
            if token:
                items.append(token)
            buf = []
            continue
        buf.append(ch)
    token = _unquote("".join(buf))
    if token:
        items.append(token)
    return items


def parse_frontmatter(text: str) -> tuple[Frontmatter, str]:
    """Parse YAML-subset frontmatter and return (Frontmatter, body_text)."""
    normalized = normalize_newlines(text)
    match = FRONTMATTER_RE.match(normalized)
    if not match:
        return Frontmatter(present=False), normalized

    raw_block = match.group(1)
    body = normalized[match.end() :]
    fields: dict[str, Any] = {}
    ordered_keys: list[str] = []
    current_list_key: str | None = None

    for raw_line in raw_block.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if current_list_key is not None and re.match(r"^[ \t]*-\s+", raw_line):
            item_raw = re.sub(r"^[ \t]*-\s+", "", raw_line).strip()
            item = _unquote(item_raw)
            if item:
                fields[current_list_key].append(item)
            continue
        current_list_key = None
        if ":" not in raw_line:
            continue
        key, val_raw = raw_line.split(":", 1)
        key = key.strip()
        if not key:
            continue
        if key not in ordered_keys:
            ordered_keys.append(key)
        val = val_raw.strip()
        if val == "":
            fields[key] = []
            current_list_key = key
        elif val.startswith("[") and val.endswith("]"):
            fields[key] = _parse_inline_list(val)
        else:
            fields[key] = _unquote(val)

    def _as_str(val: Any) -> str | None:
        if val is None or val == [] or val == "":
            return None
        if isinstance(val, list):
            return ", ".join(str(x) for x in val)
        return str(val).strip() or None

    def _as_list(val: Any) -> tuple[str, ...]:
        if val is None or val == "":
            return ()
        if isinstance(val, list):
            return tuple(dict.fromkeys(str(x).strip() for x in val if str(x).strip()))
        if isinstance(val, str):
            return tuple(dict.fromkeys(x.strip() for x in val.split(",") if x.strip()))
        return ()

    extra = {
        k: v
        for k, v in fields.items()
        if k not in ("title", "tags", "aliases", "alias", "created", "updated")
    }
    aliases = _as_list(fields.get("aliases") or fields.get("alias"))

    fm = Frontmatter(
        present=True,
        title=_as_str(fields.get("title")),
        tags=_as_list(fields.get("tags")),
        aliases=aliases,
        created=_as_str(fields.get("created")),
        updated=_as_str(fields.get("updated")),
        extra=extra,
        raw_keys=tuple(ordered_keys),
    )
    return fm, body


def strip_non_prose(body: str) -> str:
    """Remove fenced code blocks, inline code, and HTML comments before link parsing."""
    cleaned = FENCED_CODE_RE.sub("\n", body)
    cleaned = HTML_COMMENT_RE.sub("", cleaned)
    cleaned = INLINE_CODE_RE.sub("", cleaned)
    return cleaned


_PROTECTED_TOKEN_RE = re.compile(
    r"(?m)^[ \t]*(`{3,}|~{3,})[^\n]*\n.*?\n[ \t]*\1[ \t]*$"
    r"|<!--.*?-->"
    r"|(`+)(?:(?!\2).)+?\2",
    re.DOTALL,
)


def rewrite_wikilinks(text: str, old_title: str, new_title: str) -> tuple[str, int]:
    """Rewrite [[old_title]], [[old_title#heading]], [[old_title|alias]], and
    [[old_title#heading|alias]] to new_title while preserving frontmatter,
    fenced code blocks, inline code, HTML comments, embeds (![[...]]), and escapes.

    Returns (updated_text, replacement_count).
    """
    normalized = normalize_newlines(text)
    old_clean = old_title.strip()
    new_clean = new_title.strip()
    if not old_clean or not new_clean or old_clean == new_clean:
        return normalized, 0

    fm_match = FRONTMATTER_RE.match(normalized)
    prefix = normalized[: fm_match.end()] if fm_match else ""
    body = normalized[fm_match.end() :] if fm_match else normalized

    count = 0

    def _replace_in_prose(segment: str) -> str:
        nonlocal count

        def _sub(m: re.Match[str]) -> str:
            nonlocal count
            is_embed = bool(m.group(1))
            if is_embed:
                return m.group(0)
            target = m.group(2).strip()
            if target != old_clean:
                return m.group(0)
            heading = m.group(3)
            alias = m.group(4)
            rebuilt = f"[[{new_clean}"
            if heading is not None:
                rebuilt += f"#{heading}"
            if alias is not None:
                rebuilt += f"|{alias}"
            rebuilt += "]]"
            count += 1
            return rebuilt

        return WIKILINK_RE.sub(_sub, segment)

    out_parts: list[str] = []
    pos = 0
    for protected in _PROTECTED_TOKEN_RE.finditer(body):
        if protected.start() > pos:
            out_parts.append(_replace_in_prose(body[pos : protected.start()]))
        out_parts.append(protected.group(0))
        pos = protected.end()
    if pos < len(body):
        out_parts.append(_replace_in_prose(body[pos:]))

    return prefix + "".join(out_parts), count


def extract_wikilinks(body: str) -> tuple[list[WikiLink], list[str]]:
    """Extract note wikilinks and embedded assets (![[...]]) ignoring code blocks."""
    prose = strip_non_prose(body)
    links: list[WikiLink] = []
    embeds: list[str] = []
    for match in WIKILINK_RE.finditer(prose):
        is_embed = bool(match.group(1))
        target = match.group(2).strip()
        heading = (match.group(3) or "").strip() or None
        alias = (match.group(4) or "").strip() or None
        if not target:
            continue
        if is_embed:
            embeds.append(target)
        else:
            links.append(WikiLink(target=target, heading=heading, alias=alias))
    return links, sorted(set(embeds))


def extract_headings(body: str) -> tuple[str, ...]:
    """Extract Markdown heading text outside fenced code blocks."""
    without_code = FENCED_CODE_RE.sub("\n", body)
    headings = [m.group(2).strip() for m in HEADING_RE.finditer(without_code)]
    return tuple(headings)


def extract_excerpt(body: str, max_chars: int = 180) -> str:
    """Produce a concise plain-text preview excerpt from Markdown body."""
    without_code = FENCED_CODE_RE.sub(" ", body)
    lines: list[str] = []
    for raw_line in without_code.splitlines():
        line = raw_line.strip()
        if not line:
            if lines:
                break
            continue
        if line.startswith("#") or line.startswith("---") or line.startswith("```"):
            continue
        # Flatten wikilinks and markdown decorations
        line = re.sub(r"!?\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]", lambda m: m.group(2) or m.group(1), line)
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
        line = re.sub(r"[*_~`>]", "", line)
        line = re.sub(r"^[-+*]\s+|^\d+\.\s+", "", line).strip()
        if line:
            lines.append(line)
        if sum(len(s) for s in lines) >= max_chars:
            break
    joined = re.sub(r"\s+", " ", " ".join(lines)).strip()
    if len(joined) > max_chars:
        return joined[: max_chars - 1].rstrip() + "…"
    return joined


def count_words(text: str) -> int:
    """Count words accurately across both Latin and CJK scripts."""
    return len(WORD_RE.findall(text))


def is_valid_iso_date(value: str | None) -> bool:
    """Validate YYYY-MM-DD or ISO-8601 datetime strings."""
    if not value:
        return False
    if not ISO_DATE_RE.match(value):
        return False
    date_part = value[:10]
    try:
        year, month, day = (int(x) for x in date_part.split("-"))
        import datetime

        datetime.date(year, month, day)
        return True
    except ValueError:
        return False


def format_frontmatter(
    *,
    title: str,
    tags: list[str] | tuple[str, ...] = (),
    created: str,
    updated: str,
    aliases: list[str] | tuple[str, ...] = (),
    extra: dict[str, Any] | None = None,
) -> str:
    """Render clean, Obsidian-compatible YAML frontmatter."""
    def _quote_if_needed(s: str) -> str:
        if any(ch in s for ch in (":", "#", "[", "]", "{", "}", ",", '"', "'")) or s != s.strip():
            escaped = s.replace("\\", "\\\\").replace('"', '\\"')
            return f'"{escaped}"'
        return s

    tag_str = ", ".join(_quote_if_needed(t.strip()) for t in tags if t.strip())
    lines = [
        "---",
        f"title: {_quote_if_needed(title.strip())}",
        f"tags: [{tag_str}]",
    ]
    if aliases:
        alias_str = ", ".join(_quote_if_needed(a.strip()) for a in aliases if a.strip())
        lines.append(f"aliases: [{alias_str}]")
    lines.append(f"created: {created}")
    lines.append(f"updated: {updated}")
    if extra:
        for key, value in extra.items():
            if isinstance(value, list):
                rendered = ", ".join(_quote_if_needed(str(v)) for v in value)
                lines.append(f"{key}: [{rendered}]")
            else:
                lines.append(f"{key}: {_quote_if_needed(str(value))}")
    lines.append("---")
    return "\n".join(lines) + "\n"


def parse_note_text(
    rel_posix: str,
    text: str,
    *,
    content_hash: str | None = None,
    mtime_ns: int = 0,
    size: int = 0,
) -> NoteRecord:
    """Parse raw note text into a structured NoteRecord."""
    normalized = normalize_newlines(text)
    fm, body = parse_frontmatter(normalized)
    stem = pathlib.PurePosixPath(rel_posix).stem
    title = fm.title or stem
    links, embeds = extract_wikilinks(body)
    unique_targets = tuple(sorted({lnk.target for lnk in links}))
    headings = extract_headings(body)
    excerpt = extract_excerpt(body)
    digest = content_hash or hash_text(normalized)

    return NoteRecord(
        path=rel_posix,
        title=title,
        folder=note_folder_key(rel_posix),
        tags=fm.tags,
        aliases=fm.aliases,
        links=unique_targets,
        embeds=tuple(embeds),
        headings=headings,
        created=fm.created,
        updated=fm.updated,
        excerpt=excerpt,
        hash=digest,
        chars=len(normalized),
        words=count_words(body),
        has_frontmatter=fm.present,
        frontmatter_keys=fm.raw_keys,
        mtime_ns=mtime_ns,
        size=size,
    )


def parse_note_file(config: VaultConfig, path: pathlib.Path) -> tuple[NoteRecord, bool]:
    """Read and parse a note file on disk. Returns (NoteRecord, had_encoding_error)."""
    stat = path.stat()
    text, digest, had_error = hash_file(path)
    rel_posix = path.relative_to(config.root).as_posix()
    record = parse_note_text(
        rel_posix,
        text,
        content_hash=digest,
        mtime_ns=stat.st_mtime_ns,
        size=stat.st_size,
    )
    return record, had_error
