"""Embedder — batch embedding interface delegating to the active LLM provider."""

from __future__ import annotations

from typing import List

from src.llm.router import get_llm_provider


class Embedder:
    """Generates embeddings for a batch of texts using the configured LLM provider."""

    async def get_embeddings(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for a list of texts.
        Calls generate_embeddings() for each text individually (provider is per-string).
        """
        provider = get_llm_provider()
        embeddings = []
        for text in texts:
            emb = await provider.generate_embeddings(text)
            embeddings.append(emb)
        return embeddings
