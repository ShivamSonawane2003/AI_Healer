"""
Ingestion API endpoints.

Uses FastAPI BackgroundTasks to run the full crawl→normalize→chunk→persist
pipeline asynchronously — no Redis / Celery required.

Job lifecycle:
  pending → running → success | failed
"""

from __future__ import annotations

import logging
import uuid as _uuid

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.schemas.ingest import IngestResponse, RepoIngestRequest, URLIngestRequest
from src.db.models import Job
from src.db.repositories.job_repo import JobRepository
from src.dependencies import get_db

logger = logging.getLogger("ai_healer.api.ingest")

router = APIRouter()


# ---------------------------------------------------------------------------
# POST /ingest/url
# ---------------------------------------------------------------------------

@router.post("/url", response_model=IngestResponse, status_code=status.HTTP_202_ACCEPTED)
async def ingest_url(
    request: URLIngestRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> IngestResponse:
    """
    Kick off URL ingestion.

    Creates a Job record (status='pending'), queues the crawl pipeline as a
    FastAPI background task, and returns the job_id immediately.
    """
    from src.services.ingestion_service import run_ingest_url

    job_id = str(_uuid.uuid4())

    # Create job record
    job = Job(
        id=_uuid.UUID(job_id),
        job_type="ingest_url",
        status="pending",
        target_id=str(request.url),
    )
    await JobRepository(db).create(job)
    logger.info(f"[ingest] Created job {job_id} type=ingest_url url={request.url}")

    # Queue background pipeline
    background_tasks.add_task(
        run_ingest_url,
        job_id=job_id,
        url=str(request.url),
        wait_for_selector=request.wait_for_selector,
        js_to_execute=request.js_to_execute,
        capture_screenshot=request.capture_screenshot,
        username=request.username,
        password=request.password.get_secret_value() if request.password else None,
        username_selector=request.username_selector,
        password_selector=request.password_selector,
        submit_selector=request.submit_selector,
        post_login_selector=request.post_login_selector,
        select_role=request.select_role,
        select_system=request.select_system,
    )

    return IngestResponse(job_id=job_id, message="URL ingestion started in background")


# ---------------------------------------------------------------------------
# POST /ingest/repo
# ---------------------------------------------------------------------------

@router.post("/repo", response_model=IngestResponse, status_code=status.HTTP_202_ACCEPTED)
async def ingest_repo(
    request: RepoIngestRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> IngestResponse:
    """Kick off a git repo ingestion job."""
    from src.services.ingestion_service import run_ingest_html
    import asyncio

    job_id = str(_uuid.uuid4())

    job = Job(
        id=_uuid.UUID(job_id),
        job_type="ingest_repo",
        status="pending",
        target_id=str(request.repo_url),
    )
    await JobRepository(db).create(job)
    logger.info(f"[ingest] Created job {job_id} type=ingest_repo repo={request.repo_url}")

    async def _run_repo():
        from src.services.ingestion_service import _update_job
        try:
            await _update_job(job_id, status="running")
            from src.core.ingestion.extractor import Extractor
            extractor = Extractor()
            all_data = extractor.extract_from_repo(
                str(request.repo_url), request.branch, request.sub_path
            )
            snapshot_ids = []
            total_chunks = 0
            from src.core.chunking.hybrid_chunker import HybridChunker
            from src.services.ingestion_service import _save_snapshot
            chunker = HybridChunker()
            for data in all_data:
                chunks = chunker.chunk(data["html"], data.get("metadata", {}))
                total_chunks += len(chunks)
                snap_id = await _save_snapshot(
                    data["url"], data["html"],
                    source_type="repo", metadata=data.get("metadata"),
                )
                snapshot_ids.append(snap_id)
            result = {
                "status": "success",
                "repo_url": str(request.repo_url),
                "files_processed": len(all_data),
                "total_chunks": total_chunks,
                "snapshot_ids": snapshot_ids,
            }
            await _update_job(job_id, status="success", result_json=result, error_message=None)
        except Exception as exc:
            logger.error(f"[ingest] ingest_repo failed: {exc}", exc_info=True)
            from src.services.ingestion_service import _update_job as _upd
            await _upd(job_id, status="failed", error_message=str(exc))

    background_tasks.add_task(_run_repo)

    return IngestResponse(job_id=job_id, message="Repo ingestion started in background")
