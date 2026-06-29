"""Semantic cache abstraction."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from src.config import get_settings


class SemanticCache:
    """Redis-shaped semantic cache with in-memory fallback."""

    def __init__(self, redis_url: str | None = None):
        self.redis_url = redis_url or get_settings().REDIS_URL
        self._cache: dict[str, str] = {}

    def _generate_key(self, query: str) -> str:
        """Generate a deterministic cache key."""
        return hashlib.sha256(query.encode("utf-8")).hexdigest()

    async def get(self, query: str) -> Any | None:
        """Retrieve cached response for a query."""
        cached_value = self._cache.get(self._generate_key(query))
        if cached_value:
            return json.loads(cached_value)
        return None

    async def set(self, query: str, response: Any, ttl_seconds: int = 3600) -> None:
        """Cache a response for a query."""
        self._cache[self._generate_key(query)] = json.dumps(response)

    async def clear(self) -> None:
        """Clear the cache."""
        self._cache.clear()
