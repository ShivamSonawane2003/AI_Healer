"""
Pydantic schemas for the synchronous heal endpoint.
"""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field


class SelectorHealRequest(BaseModel):
    """Single selector to be healed."""
    selector: str = Field(..., description="The broken CSS/XPath selector")
    framework: str = Field("auto", description="Test framework (playwright, selenium, cypress, etc.)")
    selector_type: str = Field("auto", description="css | xpath | id | name | testid | auto")


class SyncHealRequest(BaseModel):
    """
    Synchronous healing request.
    Submit the latest HTML + list of broken selectors.
    Returns healed selectors immediately (no async job needed).
    """
    html: str = Field(..., description="The latest full HTML content of the page")
    url: str = Field("unknown", description="Source URL (for context and logging)")
    selectors: list[SelectorHealRequest] = Field(
        ...,
        description="List of broken selectors to heal",
        min_length=1,
    )
    apply_to_file: str | None = Field(
        None,
        description="Optional: absolute path to source file — healed selectors will be written back"
    )


class HealedSelector(BaseModel):
    """Result for a single healed selector."""
    original_selector: str
    new_selector: str | None
    confidence: float
    strategy: str
    selector_type: str
    is_broken: bool
    was_healed: bool
    reasoning: str = ""


class SyncHealResponse(BaseModel):
    """Response from the synchronous heal endpoint."""
    url: str
    selectors_analyzed: int
    selectors_healed: int
    selectors_failed: int
    results: list[HealedSelector]
    file_patch_applied: bool = False
    file_patch_diff: str = ""
