"""DOM-aware chunker based on HTML structure."""

from __future__ import annotations

import hashlib
import logging
from typing import Any

from bs4 import BeautifulSoup, Tag

from src.core.chunking.base_chunker import BaseChunker, Chunk

logger = logging.getLogger(__name__)


class DOMChunker(BaseChunker):
    """Chunks HTML by preserving DOM element boundaries."""

    def __init__(self) -> None:
        super().__init__()
        self.boundary_tags = {"nav", "header", "footer", "form", "main", "section", "aside"}
        self.secondary_tags = {"article", "table", "ul", "ol", "div"}
        self.min_chunk_chars = 50
        self.max_chunk_chars = 2000

    def chunk(self, content: str | Any) -> list[Chunk]:
        """Chunk HTML while respecting semantic element boundaries."""
        if isinstance(content, str):
            from src.core.processing.html_parser import HTMLParser
            parser = HTMLParser()
            soup = parser.parse(content)
        else:
            soup = content

        root = soup.body or soup
        candidates = root.find_all(list(self.boundary_tags), recursive=True)
        if not candidates and isinstance(root, Tag):
            candidates = [child for child in root.find_all(list(self.secondary_tags), recursive=True)]
        if not candidates and isinstance(root, Tag):
            candidates = [root]

        chunks: list[Chunk] = []
        for node in candidates:
            self._append_node_chunks(node, chunks)

        if not chunks and isinstance(root, Tag):
            self._append_node_chunks(root, chunks)
        return chunks

    def _append_node_chunks(self, node: Tag, chunks: list[Chunk]) -> None:
        """Append one or more chunks for a semantic node."""
        html = str(node).strip()
        text = " ".join(node.stripped_strings).strip()
        if len(html) < self.min_chunk_chars:
            return
        if len(html) > self.max_chunk_chars:
            child_tags = [child for child in node.children if isinstance(child, Tag)]
            if child_tags:
                for child in child_tags:
                    self._append_node_chunks(child, chunks)
                return
            for index, start in enumerate(range(0, len(html), self.max_chunk_chars)):
                part = html[start:start + self.max_chunk_chars]
                self._append_chunk(part, text[: self.max_chunk_chars], node.name or "unknown", chunks, f"split_{index}")
            return
        self._append_chunk(html, text, node.name or "unknown", chunks, "semantic_boundary")

    def _append_chunk(
        self,
        html: str,
        text: str,
        tag_type: str,
        chunks: list[Chunk],
        split_reason: str,
    ) -> None:
        """Append a chunk with required metadata."""
        chunk_hash = hashlib.sha256(html.encode("utf-8")).hexdigest()
        semantic_label = self._semantic_label(tag_type)
        chunks.append(Chunk(
            text_content=text,
            html_content=html,
            tokens=self.estimate_tokens(html),
            metadata={
                "strategy": "dom_boundary",
                "split_reason": split_reason,
            },
            id=chunk_hash[:16],
            tag_type=tag_type,
            semantic_label=semantic_label,
            hash=chunk_hash,
        ))

    @staticmethod
    def _semantic_label(tag_type: str) -> str:
        """Map HTML tags to semantic labels."""
        labels = {
            "nav": "navigation",
            "header": "header",
            "footer": "footer",
            "form": "form",
            "main": "main",
            "section": "section",
            "aside": "aside",
        }
        return labels.get(tag_type, "content")
