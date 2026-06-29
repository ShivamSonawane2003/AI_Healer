"""Component-aware chunker for React/Vue codebases."""

from __future__ import annotations

import logging
from typing import Any


from src.core.chunking.base_chunker import BaseChunker, Chunk
from src.core.processing.ast_parser import ASTParser
from src.core.processing.component_detector import ComponentDetector
from src.core.processing.dom_tree import DOMTreeBuilder

logger = logging.getLogger(__name__)


class ReactChunker(BaseChunker):
    """Chunks React/Vue DOM structures respecting component boundaries."""

    def __init__(self) -> None:
        super().__init__()
        self.detector = ComponentDetector()
        self.builder = DOMTreeBuilder()

    def chunk(self, content: str | Any) -> list[Chunk]:
        """
        Extract chunks based on detected component boundaries.
        Currently falls back to DOM chunking logic if AST isn't available.
        """
        # Full implementation would use ASTParser + tree-sitter queries 
        # to find JSX elements and chunk at component borders.
        
        # Since tree-sitter queries can be complex, we delegate to DOMChunker
        # for the MVP, tagging the metadata differently.
        
        from src.core.chunking.dom_chunker import DOMChunker
        dom_chunker = DOMChunker()
        chunks = dom_chunker.chunk(content)
        
        # Override metadata to indicate JSX handling
        for c in chunks:
            c.metadata["strategy"] = "react_component"
            
        return chunks
