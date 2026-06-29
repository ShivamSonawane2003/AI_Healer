"""Local LLM provider via Ollama REST API."""

from __future__ import annotations

from typing import Any, List

import httpx

from src.config import get_settings
from src.llm.base import BaseLLMProvider


class LocalLLMProvider(BaseLLMProvider):
    """Talks to a local Ollama instance."""

    def __init__(self, base_url: str | None = None, model: str | None = None):
        settings = get_settings()
        self.base_url = (base_url or settings.OLLAMA_URL or settings.OLLAMA_BASE_URL).rstrip("/")
        self.model = model or settings.OLLAMA_MODEL

    async def generate_completion(self, prompt: str, **kwargs: Any) -> str:
        """Generate a completion from Ollama /api/generate."""
        model = kwargs.pop("model", self.model)
        payload: dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "stream": False,
        }
        payload.update(kwargs)

        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.base_url}/api/generate",
                json=payload,
                timeout=120.0,
            )
            response.raise_for_status()
            return response.json().get("response", "")

    async def generate_embeddings(self, text: str, **kwargs: Any) -> List[float]:
        """Generate embeddings from Ollama /api/embeddings."""
        model = kwargs.pop("model", self.model)
        payload: dict[str, Any] = {
            "model": model,
            "prompt": text,
        }

        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.base_url}/api/embeddings",
                json=payload,
                timeout=60.0,
            )
            response.raise_for_status()
            return response.json().get("embedding", [])
