"""
Schemas for POST /api/v1/compare/selectors

External user sends two HTML snapshots (previous working + current state)
plus optional explicit selectors. Returns broken selectors with AI-suggested fixes.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


# ── Request ─────────────────────────────────────────────────────────────────

class SelectorToCheck(BaseModel):
    name: str = Field(..., description="Human-readable label, e.g. 'login-button'")
    selector: str = Field(..., description="CSS selector or XPath expression to verify")
    selector_type: Literal["css", "xpath", "text"] = Field(
        "css", description="Type of selector"
    )


class CompareRequest(BaseModel):
    previous_html: str = Field(
        ...,
        description=(
            "Full HTML of the page when selectors were working correctly. "
            "Used as the reference/baseline."
        ),
    )
    current_html: str = Field(
        ...,
        description=(
            "Full HTML of the page in its current (possibly broken) state. "
            "Compared against previous_html to find breakages."
        ),
    )
    selectors: list[SelectorToCheck] = Field(
        default_factory=list,
        description=(
            "Explicit selectors to verify. If empty, the engine auto-discovers "
            "important interactive elements from previous_html."
        ),
    )
    url: Optional[str] = Field(None, description="Page URL for context (optional)")
    framework: Optional[Literal["playwright", "selenium", "cypress", "puppeteer"]] = Field(
        None, description="Test framework (affects selector format hints in response)"
    )
    auto_discover: bool = Field(
        True,
        description=(
            "When True, auto-extract important elements from previous_html "
            "(interactive elements, labeled elements, stable IDs) and check them "
            "even if not listed in selectors[]."
        ),
    )


# ── Response ─────────────────────────────────────────────────────────────────

class BrokenSelectorResult(BaseModel):
    selector_name: Optional[str] = None
    original_selector: str
    is_broken: bool
    breakage_cause: str
    root_cause: Optional[str] = Field(
        None,
        description="Root cause category: id renamed / class changed / element moved / element removed / restructured"
    )
    suggested_selector: Optional[str] = None
    confidence: float = Field(0.0, ge=0.0, le=1.0)

    # Engine-found snippets (found by rule-based matching)
    previous_element_html: Optional[str] = Field(
        None, description="Raw HTML snippet of the element in previous_html"
    )
    current_best_match_html: Optional[str] = Field(
        None, description="Closest matching element found in current_html (rule-based)"
    )

    # LLM-enriched code context
    previous_working_code: Optional[str] = Field(
        None,
        description="Full working HTML element from previous snapshot (LLM-extracted from ML-cleaned DOM)"
    )
    current_broken_code: Optional[str] = Field(
        None,
        description="What the element looks like in current HTML, or 'REMOVED' if gone (LLM-extracted)"
    )
    suggested_code: Optional[str] = Field(
        None,
        description="The recommended target HTML element — what the test should now point to"
    )

    source: Literal["explicit", "auto_discovered"] = "explicit"

    # LLM-generated test diagnostic
    test_diagnostic: Optional[str] = Field(
        None,
        description=(
            "One-paragraph diagnosis for the QA engineer: what the test was targeting, "
            "why it broke, and the exact selector/code change needed to heal it."
        ),
    )
    evidence: Optional[str] = Field(
        None,
        description="Which HTML candidate snippet the AI used to justify its suggested selector.",
    )


class CompareResponse(BaseModel):
    compare_id: Optional[str] = Field(
        None, description="Database ID of this compare run (Job record)"
    )
    url: Optional[str] = None
    framework: Optional[str] = None
    total_checked: int
    broken_count: int
    healthy_count: int
    results: list[BrokenSelectorResult]
    ai_summary: str = Field(
        "", description="AI-generated natural-language summary of what changed and why selectors broke"
    )
    html_change_summary: str = Field(
        "", description="Structural diff summary (elements added/removed/renamed)"
    )


# ── /compare/html — simplified endpoint schemas ───────────────────────────────

class HtmlCompareRequest(BaseModel):
    """
    Send two HTML snapshots and optionally a list of known broken selectors.

    HTML can be provided as:
      - Inline string  → set `previous_html` / `current_html`
      - Server path    → set `previous_html_path` / `current_html_path`
        (paths must be readable by the API server process)

    At least one source per snapshot is required.
    If both inline + path are set, the inline string takes precedence.
    """
    # ── Inline HTML (mutually exclusive with *_path per field) ───────────────
    previous_html: Optional[str] = Field(
        None,
        description=(
            "Full HTML of the page when everything was working correctly. "
            "Reference/baseline. Provide this OR previous_html_path."
        ),
    )
    current_html: Optional[str] = Field(
        None,
        description=(
            "Full HTML of the page in its current (possibly broken) state. "
            "Provide this OR current_html_path."
        ),
    )

    # ── Server-side file paths ────────────────────────────────────────────────
    previous_html_path: Optional[str] = Field(
        None,
        description=(
            "Absolute path to an HTML file on the server. "
            "The API process will read it. Used instead of previous_html."
        ),
    )
    current_html_path: Optional[str] = Field(
        None,
        description=(
            "Absolute path to an HTML file on the server. "
            "Used instead of current_html."
        ),
    )

    # ── Known broken selectors (optional) ────────────────────────────────────
    selectors: list[SelectorToCheck] = Field(
        default_factory=list,
        description=(
            "Optional list of selectors another developer already knows are broken. "
            "These are checked first (before auto-discovery). "
            "Leave empty to let the engine auto-discover everything."
        ),
    )

    url: Optional[str] = Field(None, description="Page URL for context (optional)")
    framework: Optional[Literal["playwright", "selenium", "cypress", "puppeteer"]] = Field(
        None, description="Test framework — affects selector format hints in the response"
    )
    auto_discover: bool = Field(
        True,
        description=(
            "Auto-discover important elements beyond the provided selectors[] list. "
            "Set False to only check the explicit selectors you provided."
        ),
    )


class BrokenElementDetail(BaseModel):
    """One broken selector/element discovered and diagnosed by AI."""
    broken_selector: str = Field(..., description="The CSS selector that is now broken")
    element_label: str = Field(..., description="Clean human-readable label for this element")
    selector_id: str = Field(..., description="Stable deterministic ID for this selector")
    breakage_cause: str = Field(..., description="What changed in the page that caused this selector to stop working")
    suggested_selector: Optional[str] = Field(
        None, description="AI-suggested replacement selector"
    )
    confidence: float = Field(0.0, ge=0.0, le=1.0, description="Confidence score for suggested fix")
    confidence_reason: str = Field(..., description="Why this confidence score was assigned")
    suggested_code: Optional[str] = Field(
        None, description="Full HTML of the element the test should now target"
    )
    diagnostic: Optional[str] = Field(
        None,
        description=(
            "AI-generated paragraph: what the test was targeting, "
            "why it broke, and the exact change needed to heal it."
        ),
    )


class HtmlCompareResponse(BaseModel):
    """Response from POST /api/v1/compare/html"""
    compare_id: Optional[str] = Field(
        None, description="Database ID of this compare run (Job record)"
    )
    total_discovered: int = Field(..., description="Total elements checked (auto-discovered)")
    broken_count: int = Field(..., description="Number of broken elements found")
    broken_elements: list[BrokenElementDetail] = Field(
        ..., description="Only the broken elements with AI diagnosis"
    )
    ai_summary: str = Field(..., description="Concise summary of healed, removed, and validated selectors")
