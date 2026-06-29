"""OpenAI LLM provider."""

from __future__ import annotations

from typing import Any

from src.config import get_settings
from src.llm.base import BaseLLMProvider


class OpenAIProvider(BaseLLMProvider):
    """OpenAI provider."""

    def __init__(self, api_key: str, model: str | None = None):
        settings = get_settings()
        self.api_key = api_key
        self.model = model or settings.OPENAI_MODEL
        self.client = None

    async def generate_completion(self, prompt: str, **kwargs: Any) -> str:
        """Generate an OpenAI chat completion."""
        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured")
        from openai import AsyncOpenAI

        if self.client is None:
            self.client = AsyncOpenAI(api_key=self.api_key)
        response = await self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            **kwargs,
        )
        return response.choices[0].message.content or ""

    async def generate_embeddings(self, text: str, **kwargs: Any) -> list[float]:
        """Generate OpenAI embeddings."""
        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured")
        from openai import AsyncOpenAI

        if self.client is None:
            self.client = AsyncOpenAI(api_key=self.api_key)
        model = kwargs.pop("model", "text-embedding-3-small")
        response = await self.client.embeddings.create(model=model, input=text, **kwargs)
        return list(response.data[0].embedding)
