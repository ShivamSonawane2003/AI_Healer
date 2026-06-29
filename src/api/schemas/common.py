"""Common Pydantic schemas."""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class APIResponse(BaseModel, Generic[T]):
    """Standard API response wrapper."""
    success: bool
    data: T | None = None
    error: str | None = None
    meta: dict[str, Any] | None = None


class PaginationParams(BaseModel):
    """Pagination query parameters."""
    skip: int = 0
    limit: int = 100


class PaginatedResponse(BaseModel, Generic[T]):
    """Paginated API response."""
    items: list[T]
    total: int
    skip: int
    limit: int
