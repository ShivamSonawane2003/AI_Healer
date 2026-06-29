"""
POST /test/analyze — synchronous AI test failure analyzer.

Accepts a failed Python test (traceback + source) and returns:
  - Root cause analysis
  - Ranked fix suggestions with minimal diffs
  - Confidence scores
  - API issue detection

No async job, no DB writes — results returned immediately.
Mirrors the /heal/sync pattern.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.schemas.test_analyze import (
    FixSuggestion,
    TestAnalysisResponse,
    TestFailureRequest,
)
from src.dependencies import get_db

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/analyze",
    response_model=TestAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Analyze Python Test Failure (Synchronous)",
    description=(
        "Submit a failing Python test's traceback and source code. "
        "The engine parses the failure, detects the framework and root cause, "
        "and returns ranked Python-only fix suggestions with minimal diffs. "
        "Supports pytest, unittest, Playwright, Selenium, requests, and integration tests. "
        "Never auto-applies changes — all suggestions require user review."
    ),
)
async def analyze_test_failure(
    request: TestFailureRequest,
    db: AsyncSession = Depends(get_db),  # noqa: ARG001 — consistent with project DI pattern
) -> TestAnalysisResponse:
    """
    Synchronous test failure analysis pipeline:

    1. Parse traceback (deterministic, no LLM)
    2. Detect framework + API failure context
    3. Call LLM for root cause + minimal fix suggestions
    4. Return ranked suggestions (user must review before applying)
    """
    from src.core.test_analysis.analyzer import TestFailureAnalyzer

    logger.info(
        "[TestAnalyze] Analyzing failure: test=%s exc_contains=%s",
        request.test_name or "unknown",
        request.traceback[:80].replace("\n", " "),
    )

    analyzer = TestFailureAnalyzer()

    result = await analyzer.analyze(
        traceback=request.traceback,
        test_code=request.test_code,
        test_name=request.test_name,
        framework=request.framework,
        api_response_body=request.api_response_body,
        api_status_code=request.api_status_code,
        api_request_payload=request.api_request_payload,
        api_url=request.api_url,
        extra_context=request.extra_context,
    )

    # Convert suggestion dicts → FixSuggestion Pydantic objects
    suggestions = [
        FixSuggestion(
            title=s["title"],
            root_cause=s["root_cause"],
            fix_description=s["fix_description"],
            code_diff=s["code_diff"],
            confidence=s["confidence"],
            fix_type=s["fix_type"],
            affects_lines=s["affects_lines"],
        )
        for s in result.get("suggestions", [])
    ]

    logger.info(
        "[TestAnalyze] Done: failure_type=%s suggestions=%d api_issue=%s",
        result["failure_type"],
        len(suggestions),
        result["api_issue_detected"],
    )

    return TestAnalysisResponse(
        test_name=result.get("test_name"),
        failure_type=result["failure_type"],
        failure_summary=result["failure_summary"],
        root_cause_analysis=result["root_cause_analysis"],
        suggestions=suggestions,
        framework_detected=result["framework_detected"],
        failed_line=result.get("failed_line"),
        failed_at=result.get("failed_at"),
        api_issue_detected=result["api_issue_detected"],
    )
