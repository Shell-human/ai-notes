"""Typed domain models for AI Notes."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


@dataclass(frozen=True)
class WikiLink:
    """A parsed [[target#heading|alias]] link."""

    target: str
    heading: str | None = None
    alias: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"target": self.target}
        if self.heading:
            data["heading"] = self.heading
        if self.alias:
            data["alias"] = self.alias
        return data


@dataclass(frozen=True)
class Frontmatter:
    """Structured YAML frontmatter extracted from a note."""

    present: bool
    title: str | None = None
    tags: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    created: str | None = None
    updated: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    raw_keys: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "present": self.present,
            "title": self.title,
            "tags": list(self.tags),
            "aliases": list(self.aliases),
            "created": self.created,
            "updated": self.updated,
            "extra": dict(self.extra),
        }


@dataclass(frozen=True)
class NoteRecord:
    """Indexed metadata for a single Markdown note."""

    path: str
    title: str
    folder: str
    tags: tuple[str, ...]
    aliases: tuple[str, ...]
    links: tuple[str, ...]
    embeds: tuple[str, ...]
    headings: tuple[str, ...]
    created: str | None
    updated: str | None
    excerpt: str
    hash: str
    chars: int
    words: int
    has_frontmatter: bool
    frontmatter_keys: tuple[str, ...]
    mtime_ns: int
    size: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "title": self.title,
            "folder": self.folder,
            "tags": list(self.tags),
            "aliases": list(self.aliases),
            "links": list(self.links),
            "embeds": list(self.embeds),
            "headings": list(self.headings),
            "created": self.created,
            "updated": self.updated,
            "excerpt": self.excerpt,
            "hash": self.hash,
            "chars": self.chars,
            "words": self.words,
            "has_frontmatter": self.has_frontmatter,
            "frontmatter_keys": list(self.frontmatter_keys),
            "mtime_ns": self.mtime_ns,
            "size": self.size,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "NoteRecord":
        return cls(
            path=str(data["path"]),
            title=str(data["title"]),
            folder=str(data.get("folder", "")),
            tags=tuple(str(t) for t in data.get("tags", ())),
            aliases=tuple(str(a) for a in data.get("aliases", ())),
            links=tuple(str(l) for l in data.get("links", ())),
            embeds=tuple(str(e) for e in data.get("embeds", ())),
            headings=tuple(str(h) for h in data.get("headings", ())),
            created=data.get("created"),
            updated=data.get("updated"),
            excerpt=str(data.get("excerpt", "")),
            hash=str(data["hash"]),
            chars=int(data.get("chars", 0)),
            words=int(data.get("words", 0)),
            has_frontmatter=bool(data.get("has_frontmatter", True)),
            frontmatter_keys=tuple(str(k) for k in data.get("frontmatter_keys", ())),
            mtime_ns=int(data.get("mtime_ns", 0)),
            size=int(data.get("size", 0)),
        )


@dataclass(frozen=True)
class GraphEdge:
    """Directed wikilink edge from source note title to target note title."""

    source: str
    target: str

    def to_dict(self) -> dict[str, str]:
        return {"from": self.source, "to": self.target}


class IssueSeverity(str, Enum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class ValidationIssue:
    """Single validation diagnostic tied to a note or rule."""

    code: str
    severity: IssueSeverity
    message: str
    path: str | None = None
    target: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity.value,
            "message": self.message,
            "path": self.path,
            "target": self.target,
        }


@dataclass(frozen=True)
class ValidationReport:
    """Aggregated validation results for the entire vault."""

    issues: tuple[ValidationIssue, ...]
    note_count: int
    edge_count: int
    broken_link_count: int
    elapsed_ms: float

    @property
    def errors(self) -> tuple[ValidationIssue, ...]:
        return tuple(i for i in self.issues if i.severity == IssueSeverity.ERROR)

    @property
    def warnings(self) -> tuple[ValidationIssue, ...]:
        return tuple(i for i in self.issues if i.severity == IssueSeverity.WARNING)

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "note_count": self.note_count,
            "edge_count": self.edge_count,
            "broken_link_count": self.broken_link_count,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "elapsed_ms": round(self.elapsed_ms, 2),
            "issues": [i.to_dict() for i in self.issues],
        }


@dataclass(frozen=True)
class SearchHit:
    """Ranked search match with highlighted snippet context."""

    path: str
    title: str
    folder: str
    tags: tuple[str, ...]
    score: float
    snippet: str
    matched_fields: tuple[str, ...]
    updated: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "title": self.title,
            "folder": self.folder,
            "tags": list(self.tags),
            "score": round(self.score, 3),
            "snippet": self.snippet,
            "matched_fields": list(self.matched_fields),
            "updated": self.updated,
        }


class NoteLifecycle(str, Enum):
    """Canonical lifecycle state used across vault, trash, and three-way merge."""

    ACTIVE = "active"
    TRASHED = "trashed"
    PURGED = "purged"
    ABSENT = "absent"


class MergeAction(str, Enum):
    UNCHANGED = "unchanged"
    CONVERGED = "converged"
    TAKE_VAULT = "take_vault"
    TAKE_VIEW = "take_view"
    TRASH_VAULT = "trash_vault"
    TRASH_VIEW = "trash_view"
    RESTORE_VAULT = "restore_vault"
    RESTORE_VIEW = "restore_view"
    DELETE_BOTH = "delete_both"
    DELETE_VAULT = "delete_vault"
    DELETE_VIEW = "delete_view"
    CONFLICT = "conflict"


@dataclass(frozen=True)
class TrashEntry:
    """A soft-deleted note held in .trash/ for the 30-day retention window."""

    id: str
    original_path: str
    title: str
    folder: str
    tags: tuple[str, ...]
    hash: str
    deleted_at: str
    expires_at: str
    excerpt: str = ""
    words: int = 0

    def to_dict(self, *, days_remaining: int | None = None) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "original_path": self.original_path,
            "title": self.title,
            "folder": self.folder,
            "tags": list(self.tags),
            "hash": self.hash,
            "deleted_at": self.deleted_at,
            "expires_at": self.expires_at,
            "excerpt": self.excerpt,
            "words": self.words,
        }
        if days_remaining is not None:
            data["days_remaining"] = days_remaining
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TrashEntry":
        return cls(
            id=str(data["id"]),
            original_path=str(data["original_path"]),
            title=str(data.get("title", "")),
            folder=str(data.get("folder", "")),
            tags=tuple(str(t) for t in data.get("tags", ())),
            hash=str(data.get("hash", "")),
            deleted_at=str(data.get("deleted_at", "")),
            expires_at=str(data.get("expires_at", "")),
            excerpt=str(data.get("excerpt", "")),
            words=int(data.get("words", 0)),
        )


@dataclass(frozen=True)
class PurgedTombstone:
    """Record of a permanently deleted (purged/expired) note for three-way merge safety."""

    original_path: str
    last_hash: str
    purged_at: str
    reason: str = "manual"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PurgedTombstone":
        return cls(
            original_path=str(data["original_path"]),
            last_hash=str(data.get("last_hash", "")),
            purged_at=str(data.get("purged_at", "")),
            reason=str(data.get("reason", "manual")),
        )


@dataclass(frozen=True)
class MergeConflict:
    """Explicit three-way merge conflict preserving both vault and view versions."""

    path: str
    reason: str
    base_hash: str | None
    vault_hash: str | None
    view_hash: str | None
    base_content: str | None
    vault_content: str | None
    view_content: str | None
    detected_at: str
    diff: str = ""
    base_state: str = "active"
    vault_state: str = "active"
    view_state: str = "active"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MergeConflict":
        return cls(
            path=str(data["path"]),
            reason=str(data["reason"]),
            base_hash=data.get("base_hash"),
            vault_hash=data.get("vault_hash"),
            view_hash=data.get("view_hash"),
            base_content=data.get("base_content"),
            vault_content=data.get("vault_content"),
            view_content=data.get("view_content"),
            detected_at=str(data.get("detected_at", "")),
            diff=str(data.get("diff", "")),
            base_state=str(data.get("base_state", "active")),
            vault_state=str(data.get("vault_state", "active")),
            view_state=str(data.get("view_state", "active")),
        )


@dataclass(frozen=True)
class MergeResult:
    """Outcome of comparing base / vault / view for a single note."""

    path: str
    action: MergeAction
    resolved_hash: str | None = None
    resolved_content: str | None = None
    conflict: MergeConflict | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "action": self.action.value,
            "resolved_hash": self.resolved_hash,
            "conflict": self.conflict.to_dict() if self.conflict else None,
        }
