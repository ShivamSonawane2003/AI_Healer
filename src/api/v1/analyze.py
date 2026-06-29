"""Analysis API endpoints."""

from __future__ import annotations

import uuid as _uuid
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.schemas.analyze import AnalyzeRequest, AnalyzeResponse
from src.db.models import Job
from src.db.repositories.job_repo import JobRepository
from src.dependencies import get_db

router = APIRouter()


@router.post("/", response_model=AnalyzeResponse, status_code=status.HTTP_202_ACCEPTED)
async def analyze_snapshot(
    request: AnalyzeRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Start an async analysis job on a DOM snapshot."""
    from src.services.analysis_service import run_analysis

    job_id = str(_uuid.uuid4())
    job = Job(
        id=_uuid.UUID(job_id),
        job_type="analyze",
        status="pending",
        target_id=str(request.snapshot_id),
    )
    job = await JobRepository(db).create(job)

    async def _run():
        from src.services.ingestion_service import _update_job
        await _update_job(job_id, status="running")
        try:
            result = await run_analysis(str(request.snapshot_id))
            await _update_job(
                job_id,
                status=result.get("status", "success"),
                result_json=result,
                error_message=None,
            )
        except Exception as exc:
            await _update_job(job_id, status="failed", error_message=str(exc))

    background_tasks.add_task(_run)

    return AnalyzeResponse(
        job_id=job_id,
        snapshot_id=request.snapshot_id,
        message="Analysis job queued",
    )


@router.get("/{job_id}/result")
async def get_analysis_result(job_id: UUID, db: AsyncSession = Depends(get_db)):
    """Get the result of a completed analysis job."""
    repo = JobRepository(db)
    job = await repo.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status not in ("success", "failed"):
        return {"status": job.status, "message": "Job still in progress"}
    return {"status": job.status, "result": job.result_json, "error": job.error_message}
