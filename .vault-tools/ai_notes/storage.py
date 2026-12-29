"""Atomic file I/O, canonical hashing, and safe vault path containment."""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import tempfile
from typing import Any

from .config import VaultConfig


class PathSafetyError(ValueError):
    """Raised when a relative path escapes or violates vault boundaries."""


def normalize_newlines(text: str) -> str:
    """Normalize CRLF/CR to LF for deterministic hashing and parsing."""
    if text.startswith("\ufeff"):
        text = text[1:]
    return text.replace("\r\n", "\n").replace("\r", "\n")


def hash_bytes(data: bytes) -> str:
    """Return a 16-hex-char SHA-256 prefix matching canonical content digest."""
    return hashlib.sha256(data).hexdigest()[:16]


def hash_text(text: str) -> str:
    """Compute canonical hash of UTF-8 text (LF-normalized)."""
    normalized = normalize_newlines(text)
    return hash_bytes(normalized.encode("utf-8"))


def hash_file(path: pathlib.Path) -> tuple[str, str, bool]:
    """Read a file, return (normalized_text, canonical_hash, had_encoding_error)."""
    raw = path.read_bytes()
    had_error = False
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError:
        decoded = raw.decode("utf-8", errors="replace")
        had_error = True
    normalized = normalize_newlines(decoded)
    return normalized, hash_bytes(normalized.encode("utf-8")), had_error


def write_bytes_atomic(path: pathlib.Path, data: bytes) -> None:
    """Write raw binary bytes atomically via temp file + fsync + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = pathlib.Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def write_text_atomic(path: pathlib.Path, content: str) -> None:
    """Write UTF-8 text atomically via temp file + fsync + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = normalize_newlines(content)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = pathlib.Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(normalized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def write_json_atomic(path: pathlib.Path, payload: Any, *, indent: int = 2) -> None:
    """Serialize JSON with UTF-8 preservation and atomic replacement."""
    encoded = json.dumps(payload, ensure_ascii=False, indent=indent) + "\n"
    write_text_atomic(path, encoded)


def read_json_safe(path: pathlib.Path, default: Any = None) -> Any:
    """Load JSON file, returning default if missing or malformed."""
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def is_system_file(config: VaultConfig, rel_path: str) -> bool:
    """True when `rel_path` points to a root system document (e.g. INDEX.md, ARCHITECTURE.md)."""
    cleaned = rel_path.replace("\\", "/").strip("/")
    if not cleaned:
        return False
    lower_set = {f.casefold() for f in config.system_files}
    return cleaned.casefold() in lower_set


def resolve_note_path(config: VaultConfig, rel_path: str, *, allow_missing: bool = False) -> pathlib.Path:
    """Validate and resolve a vault-relative Markdown note path securely."""
    if not rel_path or rel_path.startswith("/") or rel_path.startswith("\\"):
        raise PathSafetyError(f"Path must be vault-relative: {rel_path!r}")
    if "\x00" in rel_path:
        raise PathSafetyError("Null byte in path")

    cleaned = rel_path.replace("\\", "/").strip("/")
    parts = pathlib.PurePosixPath(cleaned).parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise PathSafetyError(f"Invalid path traversal segment: {rel_path!r}")

    if any(part in config.skip_dirs for part in parts):
        raise PathSafetyError(f"Path touches protected directory: {rel_path!r}")

    if not cleaned.lower().endswith(".md"):
        raise PathSafetyError(f"Only Markdown (.md) notes are allowed: {rel_path!r}")

    if is_system_file(config, cleaned):
        raise PathSafetyError(f"System file is read-only and excluded from user notes: {rel_path!r}")

    if parts[-1] in config.skip_files or parts[-1].startswith("README"):
        raise PathSafetyError(f"Cannot modify documentation file as note: {rel_path!r}")

    target = (config.root / cleaned).resolve()
    try:
        target.relative_to(config.root.resolve())
    except ValueError as exc:
        raise PathSafetyError(f"Resolved path escapes vault root: {rel_path!r}") from exc

    if not allow_missing and not target.is_file():
        raise FileNotFoundError(f"Note not found: {cleaned}")

    return target


def iter_note_paths(config: VaultConfig) -> list[pathlib.Path]:
    """Deterministically list all canonical Markdown note files in the vault."""
    found: list[pathlib.Path] = []
    root = config.root
    for dirpath, dirnames, filenames in os.walk(root):
        # Prune skipped directories in-place for O(N) performance on large trees
        dirnames[:] = sorted(d for d in dirnames if d not in config.skip_dirs)
        current = pathlib.Path(dirpath)
        for name in sorted(filenames):
            if not name.endswith(".md"):
                continue
            if name in config.skip_files or name.startswith("README"):
                continue
            full = current / name
            rel_posix = full.relative_to(root).as_posix()
            if is_system_file(config, rel_posix):
                continue
            found.append(full)
    found.sort(key=lambda p: p.relative_to(root).as_posix())
    return found


def note_folder_key(rel_posix: str) -> str:
    """Return top-level folder key for a vault-relative POSIX path."""
    parts = rel_posix.split("/")
    return parts[0] if len(parts) > 1 else ""
