"""Redis-backed sliding window rate limiter."""

from __future__ import annotations

import time
from typing import Any

import redis.asyncio as redis


class RateLimiter:
    """Sliding window rate limiter using Redis."""

    def __init__(self, redis_url: str, prefix: str = "rate_limit:") -> None:
        self.redis = redis.from_url(redis_url, decode_responses=True)
        self.prefix = prefix

    async def is_allowed(
        self,
        identifier: str,
        limit: int,
        window_seconds: int,
    ) -> bool:
        """
        Check if the request is allowed.
        
        Args:
            identifier: Unique ID for the client (e.g., IP or API key)
            limit: Maximum requests allowed in the window
            window_seconds: Time window in seconds
            
        Returns:
            True if allowed, False if rate limited
        """
        key = f"{self.prefix}{identifier}"
        now = time.time()
        window_start = now - window_seconds

        async with self.redis.pipeline(transaction=True) as pipe:
            # 1. Remove old requests outside the window
            pipe.zremrangebyscore(key, "-inf", window_start)
            # 2. Add current request
            pipe.zadd(key, {str(now): now})
            # 3. Count requests in window
            pipe.zcard(key)
            # 4. Set expiry to clean up
            pipe.expire(key, window_seconds)
            
            results = await pipe.execute()
            
        # results[2] contains the zcard (count) result
        request_count = results[2]
        return request_count <= limit

    async def close(self) -> None:
        """Close the Redis connection."""
        await self.redis.close()
