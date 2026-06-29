"""Hybrid chunker orchestrating various strategies."""

from __future__ import annotations

import logging
from typing import Any

from src.core.chunking.base_chunker import BaseChunker, Chunk
from src.core.chunking.dom_chunker import DOMChunker
from src.core.chunking.react_chunker import ReactChunker
from src.core.chunking.semantic_chunker import SemanticChunker

logger = logging.getLogger(__name__)


class HybridChunker(BaseChunker):
    """Selects the best chunking strategy based on file type and metadata."""

    def __init__(self) -> None:
        super().__init__()
        self.dom = DOMChunker()
        self.react = ReactChunker()
        self.semantic = SemanticChunker()

    def chunk(self, content: str | Any, metadata: dict[str, Any] | None = None) -> list[Chunk]:
        """
        Choose strategy based on file_type or source_type in metadata.
        """
        meta = metadata or {}
        file_type = meta.get("file_type", "html")
        
        if file_type in ("jsx", "tsx", "vue", "svelte"):
            logger.info(f"Using ReactChunker for {file_type}")
            return self.react.chunk(content)
            
        if file_type == "html" or "source_type" in meta:
            logger.info("Using DOMChunker for HTML")
            return self.dom.chunk(content)
            
        logger.info(f"Using SemanticChunker fallback for {file_type}")
        return self.semantic.chunk(content if isinstance(content, str) else str(content))
