"""Configuration API endpoints."""
from fastapi import APIRouter
from src.config import get_settings

router = APIRouter()

@router.get("/")
async def get_config():
    """Return non-sensitive application configuration."""
    s = get_settings()
    return {
        "status": "ok",
        "config": {
            "app_name": s.APP_NAME,
            "app_version": s.APP_VERSION,
            "debug": s.DEBUG,
            "llm_provider": s.LLM_PROVIDER,
            "llm_provider_priority": s.LLM_PROVIDER_PRIORITY,
            "embedding_model": s.EMBEDDING_MODEL,
            "embedding_dimension": s.EMBEDDING_DIMENSION,
            "max_chunk_tokens": s.MAX_CHUNK_TOKENS,
            "chunk_overlap_tokens": s.CHUNK_OVERLAP_TOKENS,
            "heal_confidence_threshold": s.HEAL_CONFIDENCE_THRESHOLD,
            "max_heal_candidates": s.MAX_HEAL_CANDIDATES,
            "local_llm_model": s.LOCAL_LLM_MODEL,
            "ollama_model": s.OLLAMA_MODEL,
        },
    }
