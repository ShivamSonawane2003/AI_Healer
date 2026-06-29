"""Snapshot API schemas."""

from __future__ import annotations

import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class SnapshotResponse(BaseModel):
    """Snapshot response schema."""
    id: UUID
    url: str
    source_type: str
    dom_hash: str
    raw_html_path: str
    metadata_json: dict[str, Any]
    created_at: datetime.datetime
    
    model_config = ConfigDict(from_attributes=True)
