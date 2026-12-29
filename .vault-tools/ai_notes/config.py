"""Vault configuration and taxonomy definitions."""

from __future__ import annotations

import json
import pathlib
from dataclasses import dataclass, field


DEFAULT_FOLDERS: tuple[tuple[str, str], ...] = (
    ("00-inbox", "Inbox"),
    ("10-notes", "Notes"),
    ("20-projects", "Projects"),
    ("30-people", "People"),
)

DEFAULT_SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".github",
        ".trash",
        ".vault-tools",
        ".vault-state",
        ".obsidian",
        "90-templates",
        "attachments",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        "dist",
    }
)

DEFAULT_SKIP_FILES: frozenset[str] = frozenset(
    {
        "README.md",
        "README.zh-CN.md",
        "LICENSE",
        "LICENSE.md",
        "CHANGELOG.md",
    }
)

# Vault-root system documents: preserved on disk as root map & architecture docs,
# but excluded from user notes, search, graph, counts, tags, trash, and sync payloads.
DEFAULT_SYSTEM_FILES: frozenset[str] = frozenset(
    {
        "INDEX.md",
        "ARCHITECTURE.md",
    }
)

REQUIRED_FRONTMATTER_KEYS: tuple[str, ...] = ("title", "tags", "created", "updated")


@dataclass(frozen=True)
class VaultConfig:
    """Resolved paths and rules for an AI Notes vault."""

    root: pathlib.Path
    index_file: pathlib.Path
    manifest_file: pathlib.Path
    state_dir: pathlib.Path
    bases_dir: pathlib.Path
    conflicts_file: pathlib.Path
    sync_status_file: pathlib.Path
    trash_dir: pathlib.Path
    trash_index_file: pathlib.Path
    attachments_dir: pathlib.Path
    templates_dir: pathlib.Path
    inbox_folder: str = "00-inbox"
    folders: tuple[tuple[str, str], ...] = DEFAULT_FOLDERS
    skip_dirs: frozenset[str] = DEFAULT_SKIP_DIRS
    skip_files: frozenset[str] = DEFAULT_SKIP_FILES
    system_files: frozenset[str] = DEFAULT_SYSTEM_FILES
    shard_threshold: int = 1000
    default_graph_limit: int = 40
    default_graph_depth: int = 2
    trash_retention_days: int = 30
    max_attachment_bytes: int = 10 * 1024 * 1024
    extra: dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_root(cls, root: pathlib.Path | str | None = None) -> "VaultConfig":
        resolved = (
            pathlib.Path(root).resolve()
            if root is not None
            else pathlib.Path(__file__).resolve().parents[2]
        )
        overrides: dict[str, object] = {}
        config_path = resolved / ".vault-config.json"
        if config_path.is_file():
            try:
                loaded = json.loads(config_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    overrides = loaded
            except (OSError, json.JSONDecodeError):
                overrides = {}

        skip_dirs = set(DEFAULT_SKIP_DIRS)
        if isinstance(overrides.get("skip_dirs"), list):
            skip_dirs.update(str(item) for item in overrides["skip_dirs"])

        skip_files = set(DEFAULT_SKIP_FILES)
        if isinstance(overrides.get("skip_files"), list):
            skip_files.update(str(item) for item in overrides["skip_files"])

        system_files = set(DEFAULT_SYSTEM_FILES)
        if isinstance(overrides.get("system_files"), list):
            system_files.update(str(item) for item in overrides["system_files"])

        folders = DEFAULT_FOLDERS
        if isinstance(overrides.get("folders"), list):
            parsed_folders: list[tuple[str, str]] = []
            for entry in overrides["folders"]:
                if isinstance(entry, list) and len(entry) == 2:
                    parsed_folders.append((str(entry[0]), str(entry[1])))
                elif isinstance(entry, dict) and "path" in entry and "label" in entry:
                    parsed_folders.append((str(entry["path"]), str(entry["label"])))
            if parsed_folders:
                folders = tuple(parsed_folders)

        state_dir = resolved / ".vault-state"
        trash_dir = resolved / ".trash"
        attachments_dir = resolved / "attachments"
        return cls(
            root=resolved,
            index_file=resolved / ".vault-index.json",
            manifest_file=resolved / ".vault-manifest.json",
            state_dir=state_dir,
            bases_dir=state_dir / "bases",
            conflicts_file=state_dir / "conflicts.json",
            sync_status_file=state_dir / "sync-status.json",
            trash_dir=trash_dir,
            trash_index_file=trash_dir / ".trash-index.json",
            attachments_dir=attachments_dir,
            templates_dir=resolved / "90-templates",
            inbox_folder=str(overrides.get("inbox_folder", "00-inbox")),
            folders=folders,
            skip_dirs=frozenset(skip_dirs),
            skip_files=frozenset(skip_files),
            system_files=frozenset(system_files),
            shard_threshold=int(overrides.get("shard_threshold", 1000)),
            default_graph_limit=int(overrides.get("default_graph_limit", 40)),
            default_graph_depth=int(overrides.get("default_graph_depth", 2)),
            trash_retention_days=max(1, int(overrides.get("trash_retention_days", 30))),
            max_attachment_bytes=max(1024, int(overrides.get("max_attachment_bytes", 10 * 1024 * 1024))),
            extra=overrides,
        )

    def folder_label(self, folder_key: str) -> str:
        for key, label in self.folders:
            if key == folder_key:
                return label
        if folder_key in ("", "."):
            return "Root"
        return folder_key
