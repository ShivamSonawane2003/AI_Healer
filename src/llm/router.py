"""LLM provider router with OpenRouter as the active provider."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from src.config import get_settings
from src.llm.base import BaseLLMProvider
from src.llm.gemini import GeminiProvider
from src.llm.local_llm import LocalLLMProvider
from src.llm.openai import OpenAIProvider
from src.llm.openrouter import OpenRouterProvider

logger = logging.getLogger(__name__)


class FallbackLLMProvider(BaseLLMProvider):
    """Try configured LLM providers in deterministic fallback order."""

    def __init__(self) -> None:
        settings = get_settings()
        gemini_key = settings.GEMINI_API_KEY.get_secret_value() if settings.GEMINI_API_KEY else ""
        openai_key = settings.OPENAI_API_KEY.get_secret_value() if settings.OPENAI_API_KEY else ""
        openrouter_key = settings.OPENROUTER_API_KEY.get_secret_value() if settings.OPENROUTER_API_KEY else ""
        self.providers: list[tuple[str, BaseLLMProvider]] = [
            ("openrouter", OpenRouterProvider(
                api_key=openrouter_key,
                model=settings.OPENROUTER_MODEL,
                base_url=settings.OPENROUTER_BASE_URL,
            )),
            # OLD LOCAL MODEL IMPLEMENTATION
            # ("ollama", LocalLLMProvider(base_url=settings.OLLAMA_URL, model=settings.OLLAMA_MODEL)),
            ("gemini", GeminiProvider(api_key=gemini_key, model=settings.GEMINI_MODEL)),
            ("openai", OpenAIProvider(api_key=openai_key, model=settings.OPENAI_MODEL)),
        ]

    async def generate_completion(self, prompt: str, **kwargs: Any) -> str:
        """Generate a completion using confidence-aware provider fallback."""
        last_error: Exception | None = None
        for name, provider in self.providers:
            started = time.perf_counter()
            try:
                response = await provider.generate_completion(prompt, **kwargs)
                confidence = self._extract_confidence(response)
                latency_ms = round((time.perf_counter() - started) * 1000, 2)
                logger.info("[LLMRouter] provider=%s latency_ms=%s confidence=%.3f", name, latency_ms, confidence)
                if confidence >= 0.6:
                    return response
                last_error = RuntimeError(f"{name} returned confidence {confidence:.3f}")
            except Exception as exc:
                latency_ms = round((time.perf_counter() - started) * 1000, 2)
                logger.warning("[LLMRouter] provider=%s failed latency_ms=%s error=%s", name, latency_ms, exc)
                last_error = exc
        raise RuntimeError(f"All LLM providers failed: {last_error}")

    async def generate_embeddings(self, text: str, **kwargs: Any) -> list[float]:
        """Generate embeddings from the first available provider."""
        last_error: Exception | None = None
        for name, provider in self.providers:
            started = time.perf_counter()
            try:
                embedding = await provider.generate_embeddings(text, **kwargs)
                latency_ms = round((time.perf_counter() - started) * 1000, 2)
                logger.info("[LLMRouter] embedding_provider=%s latency_ms=%s", name, latency_ms)
                return embedding
            except Exception as exc:
                last_error = exc
                logger.warning("[LLMRouter] embedding provider=%s failed error=%s", name, exc)
        raise RuntimeError(f"All embedding providers failed: {last_error}")

    @staticmethod
    def _extract_confidence(response: str) -> float:
        """Extract the highest confidence value from a JSON-like response."""
        try:
            start = response.find("{")
            end = response.rfind("}")
            if start >= 0 and end > start:
                data = json.loads(response[start:end + 1])
                candidates = data.get("candidates", [])
                values = [float(item.get("confidence", 0.0)) for item in candidates if isinstance(item, dict)]
                if values:
                    return max(values)
                if "confidence" in data:
                    return float(data["confidence"])
        except Exception:
            return 0.6 if response.strip() else 0.0
        return 0.6 if response.strip() else 0.0


def get_llm_provider() -> BaseLLMProvider:
    """Return the confidence-aware LLM fallback provider."""
    return FallbackLLMProvider()
