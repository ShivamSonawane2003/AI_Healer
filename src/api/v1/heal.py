"""Healing API endpoints."""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.schemas.heal import HealRequest, HealResponse
from src.db.models import Job
from src.db.repositories.job_repo import JobRepository
from src.dependencies import get_db

router = APIRouter()


@router.post("/", response_model=HealResponse, status_code=status.HTTP_202_ACCEPTED)
async def heal_selectors(
    request: HealRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Start a healing job to repair broken selectors in a snapshot.
    Returns immediately; healing runs in the background.
    Poll GET /api/v1/report/{run_id} for the result.
    """
    if request.broken_selector and request.page_html:
        run_id = str(uuid4())
        from src.workers.healing_tasks import heal_selector_payload
        background_tasks.add_task(
            heal_selector_payload,
            run_id=run_id,
            broken_selector=request.broken_selector,
            page_html=request.page_html,
            test_name=request.test_name or "",
        )
        return HealResponse(
            job_id=run_id,
            run_id=run_id,
            message="Healing started in background",
        )

    job_repo = JobRepository(db)
    job = Job(
        job_type="heal",
        status="pending",
        target_id=str(request.snapshot_id or ""),
    )
    job = await job_repo.create(job)
    job_id_str = str(job.id)

    target_ids = (
        [str(s) for s in request.target_selector_ids]
        if request.target_selector_ids
        else []
    )

    if not target_ids and request.snapshot_id:
        try:
            from src.db.repositories.selector_repo import SelectorRepository
            sel_repo = SelectorRepository(db)
            broken_states = await sel_repo.get_broken_selectors(request.snapshot_id)
            target_ids = [str(state.selector_id) for state in broken_states]
        except Exception:
            pass

    if not target_ids:
        await job_repo.update(
            job.id,
            status="success",
            result_json={"healed": 0, "message": "No broken selectors found"},
        )
        return HealResponse(
            job_id=job_id_str,
            snapshot_id=request.snapshot_id,
            message="No broken selectors found; job completed",
        )

    from src.workers.healing_tasks import heal_selector as _heal
    for sel_id in target_ids:
        background_tasks.add_task(_heal, selector_id=sel_id, job_id=job_id_str)

    return HealResponse(
        job_id=job_id_str,
        snapshot_id=request.snapshot_id,
        message=f"Healing job started ({len(target_ids)} selector(s))",
    )
