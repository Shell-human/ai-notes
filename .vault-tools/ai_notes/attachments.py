"""Secure image attachment storage for Obsidian-compatible attachments/ directory.

Rules:
- Allowed formats: PNG, JPEG, GIF, WebP (verified by BOTH extension/MIME and magic bytes).
- SVG is intentionally rejected to prevent stored XSS in rendered Markdown views.
- Size limit enforced (default 10 MiB from VaultConfig.max_attachment_bytes).
- Colliding filenames automatically receive numeric suffixes (-2, -3, ...), never overwriting.
- Atomic binary writes (temp + fsync + os.replace) + strict path containment.
"""

from __future__ import annotations

import base64
import hashlib
import pathlib
import re
from typing import Any

from .config import VaultConfig
from .storage import PathSafetyError, write_bytes_atomic


ALLOWED_IMAGE_TYPES: dict[str, tuple[str, ...]] = {
    "image/png": (".png",),
    "image/jpeg": (".jpg", ".jpeg"),
    "image/gif": (".gif",),
    "image/webp": (".webp",),
}

EXT_TO_MIME: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}

SAFE_STEM_RE = re.compile(r"[^A-Za-z0-9\u4e00-\u9fff._-]+")


def detect_image_mime(data: bytes) -> str | None:
    """Verify actual image format from file magic bytes."""
    if len(data) < 12:
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _sanitize_filename(filename: str, detected_mime: str) -> tuple[str, str]:
    raw_name = pathlib.PurePosixPath(filename.replace("\\", "/")).name
    p = pathlib.PurePosixPath(raw_name)
    stem = SAFE_STEM_RE.sub("-", p.stem).strip("-._") or "image"
    stem = stem[:80]
    raw_ext = p.suffix.lower()
    allowed_exts = ALLOWED_IMAGE_TYPES[detected_mime]
    ext = raw_ext if raw_ext in allowed_exts else allowed_exts[0]
    return stem, ext


def resolve_attachment_path(config: VaultConfig, filename: str, *, allow_missing: bool = False) -> pathlib.Path:
    """Safely resolve a single-segment filename inside vault attachments/."""
    if not filename or "/" in filename or "\\" in filename or "\x00" in filename:
        raise PathSafetyError(f"Invalid attachment filename: {filename!r}")
    if filename in (".", "..") or ".." in filename:
        raise PathSafetyError(f"Invalid attachment filename: {filename!r}")
    ext = pathlib.PurePosixPath(filename).suffix.lower()
    if ext not in EXT_TO_MIME:
        raise PathSafetyError(f"Unsupported attachment type: {filename!r}")

    target = (config.attachments_dir / filename).resolve()
    try:
        target.relative_to(config.attachments_dir.resolve())
    except ValueError as exc:
        raise PathSafetyError(f"Attachment escapes attachments directory: {filename!r}") from exc

    if not allow_missing and not target.is_file():
        raise FileNotFoundError(f"Attachment not found: {filename}")
    return target


def save_image_attachment(
    config: VaultConfig,
    *,
    filename: str,
    data: bytes,
    declared_mime: str | None = None,
) -> dict[str, Any]:
    """Validate and atomically store an image inside attachments/ with auto-suffixing."""
    if not data:
        raise ValueError("Image payload is empty.")
    if len(data) > config.max_attachment_bytes:
        limit_mb = config.max_attachment_bytes / (1024 * 1024)
        raise ValueError(f"Image exceeds maximum allowed size of {limit_mb:.1f} MB.")

    detected = detect_image_mime(data)
    if detected is None or detected not in ALLOWED_IMAGE_TYPES:
        raise ValueError("Unsupported or invalid image file. Allowed types: PNG, JPEG, GIF, WebP.")

    if declared_mime:
        norm_declared = declared_mime.split(";", 1)[0].strip().lower()
        if norm_declared and norm_declared != "application/octet-stream":
            if norm_declared == "image/jpg":
                norm_declared = "image/jpeg"
            if norm_declared not in ALLOWED_IMAGE_TYPES:
                raise ValueError(f"Unsupported media type {norm_declared!r}. Allowed: PNG, JPEG, GIF, WebP.")
            if norm_declared != detected:
                raise ValueError(f"Image content ({detected}) does not match declared type ({norm_declared}).")

    stem, ext = _sanitize_filename(filename or "pasted-image", detected)
    config.attachments_dir.mkdir(parents=True, exist_ok=True)

    candidate_name = f"{stem}{ext}"
    target = resolve_attachment_path(config, candidate_name, allow_missing=True)
    suffix = 2
    while target.exists():
        candidate_name = f"{stem}-{suffix}{ext}"
        target = resolve_attachment_path(config, candidate_name, allow_missing=True)
        suffix += 1

    write_bytes_atomic(target, data)
    digest = hashlib.sha256(data).hexdigest()[:16]
    return {
        "filename": candidate_name,
        "path": f"attachments/{candidate_name}",
        "wikilink": f"![[{candidate_name}]]",
        "content_type": detected,
        "size": len(data),
        "hash": digest,
    }


def save_image_base64(
    config: VaultConfig,
    *,
    filename: str,
    data_base64: str,
    declared_mime: str | None = None,
) -> dict[str, Any]:
    """Decode base64 (raw or data URL) and persist via save_image_attachment."""
    payload = data_base64.strip()
    mime = declared_mime
    if payload.startswith("data:"):
        header, _, b64_part = payload.partition(",")
        if not b64_part:
            raise ValueError("Malformed data URL.")
        m = re.match(r"^data:([^;]+);base64$", header, re.IGNORECASE)
        if not m:
            raise ValueError("Data URL must be base64-encoded.")
        mime = mime or m.group(1).lower()
        payload = b64_part

    # Fast size pre-check before base64 decoding to avoid huge allocations
    estimated = (len(payload) * 3) // 4
    if estimated > config.max_attachment_bytes + 1024:
        limit_mb = config.max_attachment_bytes / (1024 * 1024)
        raise ValueError(f"Image exceeds maximum allowed size of {limit_mb:.1f} MB.")

    try:
        raw = base64.b64decode(payload, validate=True)
    except Exception as exc:
        raise ValueError("Invalid base64 image payload.") from exc

    return save_image_attachment(config, filename=filename, data=raw, declared_mime=mime)


def load_attachment_bytes(config: VaultConfig, filename: str) -> tuple[bytes, str]:
    """Read validated attachment bytes and content-type from attachments/."""
    target = resolve_attachment_path(config, filename, allow_missing=False)
    data = target.read_bytes()
    mime = EXT_TO_MIME.get(target.suffix.lower()) or detect_image_mime(data) or "application/octet-stream"
    return data, mime


def export_attachments_data_urls(config: VaultConfig) -> dict[str, str]:
    """Encode vault image attachments as data URLs for standalone static HTML export."""
    out: dict[str, str] = {}
    if not config.attachments_dir.is_dir():
        return out
    for item in sorted(config.attachments_dir.iterdir()):
        if not item.is_file():
            continue
        ext = item.suffix.lower()
        if ext not in EXT_TO_MIME:
            continue
        try:
            data = item.read_bytes()
            if len(data) <= config.max_attachment_bytes:
                mime = EXT_TO_MIME[ext]
                encoded = base64.b64encode(data).decode("ascii")
                out[item.name] = f"data:{mime};base64,{encoded}"
        except OSError:
            continue
    return out
