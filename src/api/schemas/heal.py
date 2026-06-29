"""Healing API schemas."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field


class HealRequest(BaseModel):
    """Request to heal broken selectors in a snapshot."""
    snapshot_id: UUID | None = None
    target_selector_ids: list[UUID] | None = Field(
        None, description="Optional specific selectors to heal. If null, heals all broken selectors."
    )
    broken_selector: str | None = Field(None, description="Broken selector from a test hook.")
    page_html: str | None = Field(None, description="Latest page HTML from a test hook.")
    test_name: str | None = Field(None, description="Name of the failing test.")
    strategies: list[str] = Field(
        default=["ml", "llm", "rule"], 
        description="Allowed healing strategies in order of preference."
    )


class HealResponse(BaseModel):
    """Response from healing request."""
    job_id: str
    snapshot_id: UUID | None = None
    run_id: str | None = None
    message: str = "Healing job started"


class PatchValidationRequest(BaseModel):
    """Request to validate a generated patch."""
    patch_id: UUID


class PatchValidationResponse(BaseModel):
    """Response from patch validation."""
    job_id: str
    patch_id: UUID
    message: str = "Validation job started"
