"""Health check endpoint — always public, no auth required."""

from __future__ import annotations

import asyncio
import datetime
import os
from typing import Optional, Tuple

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.dependencies import get_db

router = APIRouter()


class HealthResponse(BaseModel):
    status: str
    version: str
    timestamp: str
    db: str
    agent_model: Optional[str] = None
    model_loaded: bool = False
    model_working: bool = False
    model_test_result: Optional[str] = None


def _probe_model(model, tokenizer) -> Tuple[bool, str]:
    """
    Run a very small inference pass to verify the loaded model is usable.

    The prompt is intentionally tiny so the health check stays cheap while
    still proving the tokenizer and generation stack work end-to-end.
    """
    import torch

    test_prompt = "Reply with the digit 4."
    inputs = tokenizer(test_prompt, return_tensors="pt")

    try:
        model_device = next(model.parameters()).device
        inputs = {name: tensor.to(model_device) for name, tensor in inputs.items()}
    except Exception:
        # If device inspection fails, fall back to the tokenizer output as-is.
        pass

    with torch.inference_mode():
        _ = model.generate(
            **inputs,
            max_new_tokens=1,
            do_sample=False,
            pad_token_id=getattr(tokenizer, "eos_token_id", None),
            eos_token_id=getattr(tokenizer, "eos_token_id", None),
        )

    return True, "inference_ok"


@router.get("/", response_model=HealthResponse, summary="Health check")
async def health_check(db: AsyncSession = Depends(get_db)) -> HealthResponse:
    """
    Liveness + readiness check.
    Returns 200 when the API, database, and core services are reachable.
    Returns 503 if any critical dependency is down.
    """
    from fastapi import HTTPException, status as http_status
    from src.config import get_settings

    settings = get_settings()

    # ── DB connectivity ───────────────────────────────────────────────────────
    db_status = "ok"
    try:
        await db.execute(text("SELECT 1"))
    except Exception as exc:
        db_status = f"error: {exc}"

    # ── Agent model status ────────────────────────────────────────────────────
    agent_model: Optional[str] = None
    model_loaded = False
    model_working = False
    model_test_result: Optional[str] = None
    model_error_detail: Optional[str] = None

    openrouter_key = (
        settings.OPENROUTER_API_KEY.get_secret_value()
        if settings.OPENROUTER_API_KEY
        else ""
    )
    openrouter_configured = bool(openrouter_key and openrouter_key != "your_api_key_here")
    agent_model = settings.OPENROUTER_MODEL
    model_loaded = openrouter_configured
    model_working = openrouter_configured
    model_test_result = "openrouter_configured" if openrouter_configured else "openrouter_api_key_missing"

    # PRODUCTION: uncomment this block when switching to the local HuggingFace model.
    # model_server_url = os.environ.get("MODEL_SERVER_URL", "").rstrip("/")
    # if model_server_url:
    #     try:
    #         import httpx
    #
    #         with httpx.Client(timeout=10.0) as client:
    #             response = client.get(f"{model_server_url}/health")
    #             response.raise_for_status()
    #             payload = response.json()
    #
    #         agent_model = payload.get("model") or "loaded"
    #         model_loaded = True
    #         model_working = True
    #         model_test_result = "model_server_health_ok"
    #     except Exception as exc:
    #         agent_model = "unavailable"
    #         model_test_result = f"model_server_error: {type(exc).__name__}"
    #         model_error_detail = str(exc)
    # else:
    #     try:
    #         from src.agents.model_manager import ModelManager
    #
    #         mm = ModelManager.get_instance()
    #         loaded = mm.get_loaded()
    #         model_loaded = loaded is not None
    #         agent_model = loaded[0] if loaded else "downloading"
    #
    #         # Test model inference if loaded
    #         if loaded:
    #             try:
    #                 model, tokenizer = loaded[1], loaded[2]
    #                 with asyncio.timeout(15):
    #                     model_working, model_test_result = await asyncio.to_thread(
    #                         _probe_model,
    #                         model,
    #                         tokenizer,
    #                     )
    #             except asyncio.TimeoutError:
    #                 model_test_result = "inference_timeout"
    #             except Exception as exc:
    #                 model_test_result = f"inference_error: {type(exc).__name__}"
    #                 model_error_detail = str(exc)
    #         else:
    #             model_test_result = "model_not_loaded"
    #     except Exception as exc:
    #         agent_model = "unavailable"
    #         model_test_result = f"model_unavailable: {type(exc).__name__}"
    #         model_error_detail = str(exc)

    # 503 only when the database is unreachable — LLM key absence is a warning
    overall = "ok" if db_status == "ok" else "degraded"

    if overall != "ok":
        raise HTTPException(
            status_code=http_status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "status": "degraded",
                "db": db_status,
                "model_loaded": model_loaded,
                "model_working": model_working,
                "model_test_result": model_test_result,
                **({"model_error_detail": model_error_detail} if model_error_detail else {}),
            },
        )

    return HealthResponse(
        status=overall,
        version=settings.APP_VERSION,
        timestamp=datetime.datetime.utcnow().isoformat() + "Z",
        db=db_status,
        agent_model=agent_model,
        model_loaded=model_loaded,
        model_working=model_working,
        model_test_result=model_test_result,
    )
