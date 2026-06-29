"""Analysis API schemas."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class AnalyzeRequest(BaseModel):
    """Request to analyze a specific snapshot."""
    snapshot_id: UUID
    detect_dynamic_ids: bool = True
    detect_noise_nodes: bool = True
    predict_stability: bool = True


class AnalyzeResponse(BaseModel):
    """Response from analysis request."""
    job_id: str
    snapshot_id: UUID
    message: str = "Analysis job started"


class AnalysisResult(BaseModel):
    """Detailed result of an analysis job."""
    snapshot_id: UUID
    selectors_detected: int
    unstable_selectors_found: int
    broken_selectors_found: int
    metrics: dict[str, Any]
