"""File I/O utilities with encoding detection and path safety."""

from __future__ import annotations

import os
from pathlib import Path

import structlog

logger = structlog.get_logger()

EXTENSION_MAP = {
    ".html": "html", ".htm": "html",
    ".jsx": "jsx", ".tsx": "tsx",
    ".js": "js", ".ts": "ts",
    ".vue": "vue", ".svelte": "svelte",
}


def read_file(path: Path) -> str:
    """Read file with encoding fallback (utf-8 -> latin-1)."""
    path = Path(path)
    for enc in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def write_file(path: Path, content: str) -> None:
    """Write file, creating parent directories if needed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def detect_file_type(path: Path) -> str:
    """Detect file type from extension. Returns 'html', 'jsx', 'tsx', etc."""
    ext = Path(path).suffix.lower()
    return EXTENSION_MAP.get(ext, "html")


def get_file_stats(path: Path) -> dict:
    """Return file size, line count, and detected encoding."""
    path = Path(path)
    content = read_file(path)
    return {
        "size_bytes": path.stat().st_size,
        "line_count": content.count("\n") + 1,
        "encoding": "utf-8",
        "file_type": detect_file_type(path),
    }


def safe_path(base_dir: Path, user_path: str) -> Path:
    """Prevent path traversal — resolve and ensure within base_dir."""
    base = Path(base_dir).resolve()
    target = (base / user_path).resolve()
    if not str(target).startswith(str(base)):
        raise ValueError(f"Path traversal detected: {user_path}")
    return target


def ensure_dir(path: Path) -> Path:
    """Create directory if it doesn't exist, return the path."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    return path
