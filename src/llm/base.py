"""Base interfaces for LLM providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BaseLLMProvider(ABC):
    """Base interface for completion and embedding providers."""

    @abstractmethod
    async def generate_completion(self, prompt: str, **kwargs: Any) -> str:
        """Generate a text completion for the given prompt."""
        return ""

    @abstractmethod
    async def generate_embeddings(self, text: str, **kwargs: Any) -> list[float]:
        """Generate embeddings for the given text."""
        return []
