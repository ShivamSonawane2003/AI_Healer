"""Selector API schemas."""

from __future__ import annotations

import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class SelectorBase(BaseModel):
    """Base selector schema."""
    name: str
    target_url_pattern: str | None = None
    selector_type: str
    is_active: bool = True


class SelectorResponse(SelectorBase):
    """Selector response schema."""
    id: UUID
    original_selector: str = ""
    status: str = "unknown"
    framework: str | None = None
    created_at: datetime.datetime

    model_config = ConfigDict(from_attributes=True)


class SelectorStateResponse(BaseModel):
    """Selector state response schema."""
    id: UUID
    selector_id: UUID
    snapshot_id: UUID
    value: str
    is_broken: bool
    stability_score: float | None = None
    breakage_probability: float | None = None
    features_json: dict[str, Any]
    created_at: datetime.datetime
    
    model_config = ConfigDict(from_attributes=True)


class PatchResponse(BaseModel):
    """Patch response schema."""
    id: UUID
    selector_id: UUID
    job_id: UUID | None = None
    old_value: str
    new_value: str
    strategy: str
    confidence: float
    status: str
    validation_diff: str | None = None
    created_at: datetime.datetime
    
    model_config = ConfigDict(from_attributes=True)
