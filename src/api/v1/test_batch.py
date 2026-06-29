"""
POST /api/v1/test/analyze-batch  — Batch test failure analysis.

Accepts one or more failed test cases with their logs and artifacts.
Processes them in parallel, returns root cause + fix + diff for each.

Small batches (≤ 5): synchronous, results returned immediately (HTTP 200).
Large batches (> 5): queued, returns batch_id for polling (HTTP 202).
"""

from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.schemas.test_batch import (
    TestBatchRequest,
    TestBatchResponse,
    TestCaseResult,
)
from src.dependencies import get_db

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/analyze-batch",
    response_model=TestBatchResponse,
    response_model_exclude_none=True,
    status_code=status.HTTP_200_OK,
    summary="Batch Test Failure Analysis",
    description=(
        "Submit one or more failed test cases with their tracebacks, test code, "
        "and optional artifacts (Playwright logs, network logs, console logs). "
        "The system classifies each failure, identifies the root cause, and generates "
        "a code fix with a diff."
    ),
)
async def analyze_test_batch(
    request: TestBatchRequest,
    db: AsyncSession = Depends(get_db),  # noqa: ARG001
) -> TestBatchResponse:
    from src.services.test_batch.batch_service import BatchAnalysisService

    batch_id = request.batch_id or str(uuid.uuid4())
    logger.info(
        "[TestBatch] Received batch_id=%s cases=%d",
        batch_id, len(request.test_cases),
    )

    service = BatchAnalysisService()
    response = await service.process(
        batch_id=batch_id,
        test_cases=request.test_cases,
        options=request.options,
    )

    logger.info("[TestBatch] Done batch_id=%s total=%d", batch_id, response.total_cases)
    return response
