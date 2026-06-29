"""Jobs API endpoints."""
from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.schemas.job import JobResponse
from src.db.repositories.job_repo import JobRepository
from src.dependencies import get_db

router = APIRouter()

@router.get("/", response_model=List[JobResponse])
async def list_jobs(db: AsyncSession = Depends(get_db)):
    """List all jobs."""
    repo = JobRepository(db)
    jobs = await repo.get_all()
    return jobs

@router.get("/{job_id}", response_model=JobResponse)
async def get_job(job_id: UUID, db: AsyncSession = Depends(get_db)):
    """Get a job by ID."""
    repo = JobRepository(db)
    job = await repo.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job
