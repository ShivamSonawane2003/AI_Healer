"""Google Gemini LLM provider."""

from __future__ import annotations

from typing import Any

from src.config import get_settings
from src.llm.base import BaseLLMProvider


class GeminiProvider(BaseLLMProvider):
    """Google Gemini provider."""

    def __init__(self, api_key: str, model: str | None = None):
        settings = get_settings()
        self.api_key = api_key
        self.model = model or settings.GEMINI_MODEL

    async def generate_completion(self, prompt: str, **kwargs: Any) -> str:
        """Generate a Gemini completion."""
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        import google.generativeai as genai

        genai.configure(api_key=self.api_key)
        # temperature lives in GenerationConfig, not generate_content_async kwargs
        temperature = kwargs.pop("temperature", 0.7)
        generation_config = genai.GenerationConfig(temperature=temperature)
        model = genai.GenerativeModel(self.model)
        response = await model.generate_content_async(
            prompt, generation_config=generation_config, **kwargs
        )
        return getattr(response, "text", "") or ""

    async def generate_embeddings(self, text: str, **kwargs: Any) -> list[float]:
        """Generate Gemini embeddings."""
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        import google.generativeai as genai

        genai.configure(api_key=self.api_key)
        response = genai.embed_content(model="models/embedding-001", content=text, **kwargs)
        return list(response.get("embedding", []))
