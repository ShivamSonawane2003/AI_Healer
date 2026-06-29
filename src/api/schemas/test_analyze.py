"""Pydantic schemas for the test failure analysis endpoint."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class TestFailureRequest(BaseModel):
    """
    A failed Python test case submitted for AI analysis.

    Supports pytest, unittest, requests-based, Playwright, Selenium,
    and integration test failures.
    """

    # --- Required ---
    traceback: str = Field(
        ...,
        description="Full Python traceback string (from pytest output or sys.exc_info).",
    )
    test_code: str = Field(
        ...,
        description="Source code of the failing test function or class.",
    )

    # --- Optional context ---
    test_file_path: str | None = Field(
        None,
        description="Relative or absolute path to the test file (for diff context).",
    )
    test_name: str | None = Field(
        None,
        description="Name of the failing test (e.g. 'test_login_flow').",
    )
    framework: str = Field(
        "auto",
        description="Test framework: pytest | unittest | playwright | selenium | requests | auto",
    )

    # --- API failure context ---
    api_response_body: str | None = Field(
        None,
        description="Raw response body from an API call that failed (JSON or text).",
    )
    api_status_code: int | None = Field(
        None,
        description="HTTP status code of the failed API response.",
    )
    api_request_payload: str | None = Field(
        None,
        description="Request payload sent to the API (for request/response mismatch analysis).",
    )
    api_url: str | None = Field(
        None,
        description="URL of the API endpoint that returned an error.",
    )

    # --- Additional context ---
    extra_context: dict[str, Any] = Field(
        default_factory=dict,
        description="Any additional context (environment vars, config values, etc.).",
    )


class FixSuggestion(BaseModel):
    """A single Python fix suggestion with minimal diff."""

    title: str = Field(..., description="Short title of the fix (e.g. 'Add None guard before .get()').")
    root_cause: str = Field(..., description="Why this specific failure occurred.")
    fix_description: str = Field(..., description="Plain-English explanation of what to change.")
    code_diff: str = Field(
        "",
        description="Minimal unified diff showing only the changed lines.",
    )
    confidence: float = Field(
        0.0,
        ge=0.0,
        le=1.0,
        description="Confidence score 0.0–1.0. Higher = more certain fix resolves the failure.",
    )
    fix_type: str = Field(
        "code",
        description="Type: code | assertion | import | config | environment | api_contract",
    )
    affects_lines: list[int] = Field(
        default_factory=list,
        description="Line numbers in the test file that need to change.",
    )


class TestAnalysisResponse(BaseModel):
    """Response from the test failure analysis endpoint."""

    test_name: str | None = None
    failure_type: str = Field(
        ...,
        description="Classified failure type: AssertionError | TimeoutError | HTTPError | etc.",
    )
    failure_summary: str = Field(
        ...,
        description="One-line human-readable description of what went wrong.",
    )
    root_cause_analysis: str = Field(
        ...,
        description="Detailed explanation of the root cause.",
    )
    suggestions: list[FixSuggestion] = Field(
        default_factory=list,
        description="Ranked fix suggestions (highest confidence first). Python-only, minimal diffs.",
    )
    framework_detected: str = Field(
        "unknown",
        description="Test framework detected from traceback/code.",
    )
    failed_line: str | None = Field(
        None,
        description="The exact line of code that raised the exception.",
    )
    failed_at: str | None = Field(
        None,
        description="file:line where the exception originated.",
    )
    api_issue_detected: bool = Field(
        False,
        description="True when an API/HTTP failure contributed to the test failure.",
    )
