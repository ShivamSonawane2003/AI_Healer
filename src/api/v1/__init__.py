"""API v1 package — re-exports sub-routers for convenience imports."""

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

__all__ = [
    "health_router", "ingest_router", "analyze_router",
    "heal_router", "heal_sync_router",
    "selectors_router", "snapshots_router", "models_router", "validate_router",
    "chunks_router", "jobs_router", "config_router",
]
