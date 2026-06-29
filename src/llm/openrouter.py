"""OpenRouter LLM provider."""

from __future__ import annotations

from typing import Any

import httpx

from src.config import get_settings
from src.llm.base import BaseLLMProvider


class OpenRouterProvider(BaseLLMProvider):
    """OpenRouter chat-completions provider."""

    def __init__(self, api_key: str, model: str | None = None, base_url: str | None = None):
        settings = get_settings()
        self.api_key = api_key
        self.model = model or settings.OPENROUTER_MODEL
        self.base_url = (base_url or settings.OPENROUTER_BASE_URL).rstrip("/")

    async def generate_completion(self, prompt: str, **kwargs: Any) -> str:
        """Generate a chat completion from OpenRouter."""
        if not self.api_key:
            raise RuntimeError("OPENROUTER_API_KEY is not configured")

        temperature = kwargs.pop("temperature", 0.2)
        max_tokens = kwargs.pop("max_tokens", kwargs.pop("max_new_tokens", None))
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        payload.update(kwargs)

        async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=10.0)) as client:
            response = await client.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
            return data["choices"][0]["message"]["content"] or ""

    async def generate_embeddings(self, text: str, **kwargs: Any) -> list[float]:
        """OpenRouter is used here only for chat completions."""
        raise RuntimeError("OpenRouter embeddings are not configured for this app")
