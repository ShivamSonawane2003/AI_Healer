"""Pydantic schemas for the batch test failure analysis endpoint."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, ConfigDict, Field


class _SlimBase(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"additionalProperties": False},
    )

    def model_dump(self, **kwargs):
        kwargs.setdefault("exclude_none", True)
        kwargs.setdefault("exclude_defaults", False)
        return super().model_dump(**kwargs)


# ---------------------------------------------------------------------------
# Request
# ---------------------------------------------------------------------------

class ArtifactsInput(BaseModel):
    playwright_log: str | None = Field(None)
    network_log: str | None = Field(None)
    console_log: str | None = Field(None)
    playwright_trace_path: str | None = Field(None)
    screenshot_path: str | None = Field(None)
    extra_context: dict[str, Any] = Field(default_factory=dict)


class ApiContext(BaseModel):
    response_body: str | None = None
    status_code: int | None = None
    request_url: str | None = None
    request_payload: str | None = None


class TestCaseInput(BaseModel):
    test_case_id: str | None = Field(None)
    test_name: str | None = Field(None)
    file_path: str | None = Field(None)
    traceback: str = Field(...)
    test_code: str | None = Field(None)
    framework: str = Field("auto")
    artifacts: ArtifactsInput = Field(default_factory=ArtifactsInput)
    api_context: ApiContext | None = None


class BatchOptions(BaseModel):
    generate_fix: bool = Field(True)
    heal_selectors: bool = Field(True)
    timeout_per_case_seconds: int = Field(60)
    priority: str = Field("normal")


class TestBatchRequest(BaseModel):
    batch_id: str | None = Field(None)
    test_cases: list[TestCaseInput] = Field(..., min_length=1)
    options: BatchOptions = Field(default_factory=BatchOptions)


# ---------------------------------------------------------------------------
# Response — flat per test case, no nested objects
# ---------------------------------------------------------------------------

class Evidence(_SlimBase):
    source: str
    fact: str


class TestCaseResult(_SlimBase):
    test_case_id: str
    test_name: str | None = None
    failure_type: str | None = None
    confidence: float | None = None
    is_flaky: bool | None = None
    backend_involved: bool | None = None
    selector_involved: bool | None = None
    root_cause: str | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    fix_status: str | None = None
    fixed_code: str | None = None
    fix_explanation: str | None = None
    recommendation: str | None = None
    error: str | None = None


class TestBatchResponse(_SlimBase):
    batch_id: str
    total_cases: int
    results: list[TestCaseResult] = Field(default_factory=list)
