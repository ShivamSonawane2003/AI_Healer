"""Master API router — single source of truth for all routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from src.api.v1.health import router as health_router
from src.api.v1.ingest import router as ingest_router
from src.api.v1.analyze import router as analyze_router
from src.api.v1.heal import router as heal_router
from src.api.v1.heal_sync import router as heal_sync_router
from src.api.v1.selectors import router as selectors_router
from src.api.v1.snapshots import router as snapshots_router
from src.api.v1.models import router as models_router
from src.api.v1.validate import router as validate_router
from src.api.v1.chunks import router as chunks_router
from src.api.v1.jobs import router as jobs_router
from src.api.v1.config_api import router as config_router
from src.api.v1.reports import router as reports_router
from src.api.v1.test_analyze import router as test_analyze_router
from src.api.v1.test_batch import router as test_batch_router
from src.api.v1.compare import router as compare_router
from src.dependencies import verify_api_key

api_router = APIRouter()

# ── Public routes (no auth) ───────────────────────────────────────────────────
api_router.include_router(health_router, prefix="/health", tags=["health"])

# ── Authenticated routes — all require X-API-Key or Authorization: Bearer ─────
_auth = [Depends(verify_api_key)]

api_router.include_router(compare_router,      prefix="/compare",   tags=["compare"],       dependencies=_auth)
api_router.include_router(ingest_router,       prefix="/ingest",    tags=["ingestion"],     dependencies=_auth)
api_router.include_router(analyze_router,      prefix="/analyze",   tags=["analysis"],      dependencies=_auth)
api_router.include_router(heal_router,         prefix="/heal",      tags=["healing"],       dependencies=_auth)
api_router.include_router(heal_sync_router,    prefix="/heal",      tags=["healing"],       dependencies=_auth)
api_router.include_router(selectors_router,    prefix="/selectors", tags=["selectors"],     dependencies=_auth)
api_router.include_router(snapshots_router,    prefix="/snapshots", tags=["snapshots"],     dependencies=_auth)
api_router.include_router(models_router,       prefix="/models",    tags=["models"],        dependencies=_auth)
api_router.include_router(validate_router,     prefix="/validate",  tags=["validation"],    dependencies=_auth)
api_router.include_router(chunks_router,       prefix="/chunks",    tags=["chunks"],        dependencies=_auth)
api_router.include_router(jobs_router,         prefix="/jobs",      tags=["jobs"],          dependencies=_auth)
api_router.include_router(config_router,       prefix="/config",    tags=["config"],        dependencies=_auth)
api_router.include_router(reports_router,      prefix="/report",    tags=["reports"],       dependencies=_auth)
api_router.include_router(test_analyze_router, prefix="/test",      tags=["test-analysis"], dependencies=_auth)
api_router.include_router(test_batch_router,   prefix="/test",      tags=["test-analysis"], dependencies=_auth)
