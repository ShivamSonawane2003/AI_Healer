"""
AI-Healer Model Server
======================
Runs as its own Docker container. Loads the HuggingFace Mistral model
once at startup and keeps it in RAM for the lifetime of the container.

The API container never touches the model — it calls this service over
HTTP for every inference request. Restarting the API does not reload the
model; the model-server container keeps running untouched.

Endpoints:
  GET  /health    → 200 {"status":"ok","model":"..."} when ready, 503 while loading
  POST /generate  → runs inference, returns {"response":"...","model":"..."}
"""
from __future__ import annotations

import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator

# Add project root so we can import from src/
sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
logger = logging.getLogger("model_server")

_GENERATE_LOCK = asyncio.Lock()


# ── Lifespan: load model once at container start ──────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    from src.agents.model_manager import ModelManager

    logger.info("=" * 60)
    logger.info("  AI-Healer Model Server starting")
    logger.info("  Loading HuggingFace model — may take 1-3 min...")
    logger.info("=" * 60)

    mm = ModelManager.get_instance()
    await mm.startup_check()

    loaded = mm.get_loaded()
    if loaded:
        logger.info("Model ready: %s  — serving inference requests", loaded[0])
    else:
        logger.error("Model FAILED to load — /health will return 503")

    yield

    logger.info("Model server shutting down")


app = FastAPI(
    title="AI-Healer Model Server",
    description="Internal inference service. Not exposed publicly.",
    docs_url=None,
    redoc_url=None,
    lifespan=lifespan,
)


# ── Schemas ───────────────────────────────────────────────────────────────────

class GenerateRequest(BaseModel):
    prompt: str
    temperature: float = 0.1
    max_tokens: int = 2048


class GenerateResponse(BaseModel):
    response: str
    model: str


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    """
    Returns 200 only when the model is fully loaded and ready.
    docker-compose uses this as the health check for `model-server`
    so the `api` container will not start until this returns 200.
    """
    from src.agents.model_manager import ModelManager
    loaded = ModelManager.get_instance().get_loaded()
    if loaded is None:
        raise HTTPException(status_code=503, detail="Model not loaded yet — check startup logs")
    return {"status": "ok", "model": loaded[0]}


@app.post("/generate", response_model=GenerateResponse)
async def generate(req: GenerateRequest):
    """
    Run inference using the loaded model.
    Dispatches blocking model.generate() to a thread-pool executor
    so the event loop stays free to handle concurrent requests.
    """
    from src.agents.base import _generate_sync
    from src.agents.model_manager import ModelManager

    loaded = ModelManager.get_instance().get_loaded()
    if loaded is None:
        raise HTTPException(status_code=503, detail="Model not loaded yet")

    hf_id, model_obj, tokenizer = loaded

    try:
        async with _GENERATE_LOCK:
            loop = asyncio.get_running_loop()
            result = await loop.run_in_executor(
                None,
                _generate_sync,
                model_obj,
                tokenizer,
                req.prompt,
                req.temperature,
                req.max_tokens,
            )
    except Exception as exc:
        logger.exception(
            "inference failed  model=%s  tokens_requested=%d",
            hf_id.split("/")[-1],
            req.max_tokens,
        )
        raise HTTPException(
            status_code=500,
            detail=f"Model inference failed: {type(exc).__name__}: {exc}",
        ) from exc

    logger.info("inference done  model=%s  tokens_requested=%d", hf_id.split("/")[-1], req.max_tokens)
    return GenerateResponse(response=result, model=hf_id)

