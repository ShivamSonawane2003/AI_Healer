"""Semantic text-based chunker fallback."""

from __future__ import annotations

from src.core.chunking.base_chunker import BaseChunker, Chunk


class SemanticChunker(BaseChunker):
    """Fallback chunker that splits purely by token length with overlap."""

    def chunk(self, content: str) -> list[Chunk]:
        """Split content into fixed-size chunks with overlap."""
        
        # Simple character-based fallback mimicking tokenization
        # 1 token ~= 4 chars
        max_chars = self.max_tokens * 4
        overlap_chars = self.overlap * 4
        
        chunks = []
        start = 0
        text_len = len(content)
        
        while start < text_len:
            end = min(start + max_chars, text_len)
            
            # Try to snap to nearest newline if possible
            if end < text_len:
                last_newline = content.rfind("\n", start, end)
                if last_newline != -1 and last_newline > start + (max_chars // 2):
                    end = last_newline + 1
                    
            chunk_text = content[start:end]
            tokens = self.estimate_tokens(chunk_text)
            
            chunks.append(Chunk(
                text_content=chunk_text,
                html_content=chunk_text, # HTML is same as text here
                tokens=tokens,
                metadata={"strategy": "semantic"}
            ))
            
            start = end - overlap_chars
            if start < 0:
                start = 0
                
            # Prevent infinite loop if overlap is weird
            if end <= start:
                break
                
        return chunks
