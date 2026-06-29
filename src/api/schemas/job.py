"""Job tracking API schemas."""

from __future__ import annotations

import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class JobResponse(BaseModel):
    """Job tracking response schema."""
    id: UUID
    job_type: str
    status: str
    target_id: str | None = None
    result_json: dict[str, Any] | None = None
    error_message: str | None = None
    created_at: datetime.datetime
    updated_at: datetime.datetime
    
    model_config = ConfigDict(from_attributes=True)
