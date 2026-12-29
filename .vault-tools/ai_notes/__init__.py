"""AI Notes — engineering-grade personal Markdown vault toolkit."""

from __future__ import annotations

__version__ = "2.0.0"

from .config import VaultConfig
from .models import (
    Frontmatter,
    GraphEdge,
    MergeAction,
    MergeConflict,
    MergeResult,
    NoteLifecycle,
    NoteRecord,
    PurgedTombstone,
    SearchHit,
    TrashEntry,
    ValidationIssue,
    ValidationReport,
    WikiLink,
)

__all__ = [
    "__version__",
    "VaultConfig",
    "Frontmatter",
    "GraphEdge",
    "MergeAction",
    "MergeConflict",
    "MergeResult",
    "NoteLifecycle",
    "NoteRecord",
    "PurgedTombstone",
    "SearchHit",
    "TrashEntry",
    "ValidationIssue",
    "ValidationReport",
    "WikiLink",
]
