"""Chunk API schemas."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ChunkResponse(BaseModel):
    """Chunk response schema."""
    id: UUID
    snapshot_id: UUID
    chunk_index: int
    text_content: str
    html_content: str
    tokens: int
    node_type: str | None = None
    
    model_config = ConfigDict(from_attributes=True)
