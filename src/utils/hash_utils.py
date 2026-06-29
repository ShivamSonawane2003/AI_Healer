"""Content hashing and ID generation utilities."""

from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path


def hash_content(content: str) -> str:
    """SHA-256 hash of content string."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def hash_string(content: str) -> str:
    """Backward-compatible SHA-256 hash of a string."""
    return hash_content(content)


def hash_file(path: Path) -> str:
    """SHA-256 hash of file contents."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def short_hash(content: str, length: int = 8) -> str:
    """Short hash for generating compact IDs."""
    return hash_content(content)[:length]


def generate_id() -> str:
    """Generate a UUID4 string."""
    return str(uuid.uuid4())


def content_fingerprint(content: str) -> str:
    """Normalized hash — strips whitespace, lowercases before hashing."""
    normalized = re.sub(r"\s+", " ", content.strip().lower())
    return hash_content(normalized)
