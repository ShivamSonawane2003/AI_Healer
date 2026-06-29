"""Base interface for all chunkers."""

from __future__ import annotations

import abc
import hashlib
from dataclasses import dataclass
from typing import Any

from src.config import get_settings


@dataclass
class Chunk:
    """Represents a chunk of data for RAG."""
    text_content: str
    html_content: str
    tokens: int
    metadata: dict[str, Any]
    id: str = ""
    tag_type: str = "unknown"
    semantic_label: str = "content"
    hash: str = ""

    def __post_init__(self) -> None:
        """Populate stable chunk metadata aliases."""
        if not self.hash:
            self.hash = hashlib.sha256(self.html_content.encode("utf-8")).hexdigest()
        if not self.id:
            self.id = self.hash[:16]
        self.metadata.setdefault("id", self.id)
        self.metadata.setdefault("tag_type", self.tag_type)
        self.metadata.setdefault("semantic_label", self.semantic_label)
        self.metadata.setdefault("hash", self.hash)
        self.metadata.setdefault("html", self.html_content)
        self.metadata.setdefault("text", self.text_content)


class BaseChunker(abc.ABC):
    """Abstract base class for chunking strategies."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.max_tokens = self.settings.MAX_CHUNK_TOKENS
        self.overlap = self.settings.CHUNK_OVERLAP_TOKENS

    def estimate_tokens(self, text: str) -> int:
        """
        Fast heuristic token count estimation.
        Actual tokenization happens in the embedding step.
        Roughly 4 characters per token for English/HTML.
        """
        return len(text) // 4

    @abc.abstractmethod
    def chunk(self, content: str | Any) -> list[Chunk]:
        """
        Chunk the content into a list of Chunk objects.
        """
        return []
