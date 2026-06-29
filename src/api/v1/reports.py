"""Healing report polling endpoints."""

from __future__ import annotations

import json

from fastapi import APIRouter

from src.config import get_settings

router = APIRouter()


@router.get("/{run_id}")
async def get_report(run_id: str) -> dict:
    """Return a healing result if the worker has emitted one."""
    try:
        import redis

        client = redis.Redis.from_url(get_settings().REDIS_URL, decode_responses=True)
        payload = client.get(f"heal_result:{run_id}")
        if payload:
            return json.loads(payload)
    except Exception:
        return {"run_id": run_id, "status": "pending", "healed_selector": None}
    return {"run_id": run_id, "status": "pending", "healed_selector": None}
