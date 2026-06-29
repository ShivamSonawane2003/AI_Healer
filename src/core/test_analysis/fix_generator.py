"""
LLM-powered Python fix suggestion generator.

Builds a structured prompt from parsed traceback + test code + optional
API response context, calls the configured LLM (same fallback chain as
the selector healer), and parses the structured JSON response.

Rules enforced in prompt:
  - Python-only fixes
  - Minimal diffs (never rewrite entire files)
  - No changes to unrelated logic
  - Suggestions ranked by confidence (highest first)
"""

from __future__ import annotations

import logging
from typing import Any

from src.llm.router import get_llm_provider
from src.llm.parser import LLMParser

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Prompt template
# ---------------------------------------------------------------------------

_FIX_PROMPT_TEMPLATE = """\
You are an expert Python test engineer and debugger.

## Task
A Python test has failed. Analyze the failure and produce concrete, minimal fix suggestions.
Do NOT rewrite the entire test. Do NOT change unrelated logic. Generate Python-only fixes.

## Failed Test Code
```python
{test_code}
```

## Traceback
```
{traceback}
```

## Failure Context
- Exception type  : {exception_type}
- Exception message: {exception_message}
- Failed at       : {failed_at}
- Failed line     : {failed_line}
- Framework       : {framework}
{api_context}

## Analysis Rules
1. Find the ROOT CAUSE — not just the symptom.
2. Produce MINIMAL diffs — only the lines that must change.
3. If an API response is provided, check for schema/status mismatches.
4. Never suggest imports that are already present.
5. Explain WHY the fix resolves the failure, not just what changes.
6. Assign honest confidence scores (0.0–1.0).

## Output Format
Respond ONLY with valid JSON matching this schema:
```json
{{
  "failure_type": "AssertionError|TimeoutError|HTTPError|...",
  "failure_summary": "One-line summary of what went wrong",
  "root_cause_analysis": "Detailed explanation of the root cause",
  "failed_line": "exact line of code that failed",
  "suggestions": [
    {{
      "title": "Short title of fix",
      "root_cause": "Why this specific failure occurred",
      "fix_description": "What to change and why",
      "code_diff": "--- a/test_file.py\\n+++ b/test_file.py\\n@@ ... @@\\n-old line\\n+new line",
      "confidence": 0.0,
      "fix_type": "code|assertion|import|config|environment|api_contract",
      "affects_lines": [42]
    }}
  ]
}}
```
Rank suggestions by confidence descending. Do not include text outside the JSON block.
"""

_API_CONTEXT_TEMPLATE = """\
- API URL         : {api_url}
- HTTP Status     : {api_status_code}
- Request Payload : {api_request_payload}
- Response Body   : {api_response_body}"""


# ---------------------------------------------------------------------------
# Generator
# ---------------------------------------------------------------------------

class TestFixGenerator:
    """Generates fix suggestions for a failing Python test via LLM."""

    def __init__(self) -> None:
        self.parser = LLMParser()

    async def generate(
        self,
        *,
        test_code: str,
        traceback: str,
        exception_type: str,
        exception_message: str,
        failed_at: str,
        failed_line: str,
        framework: str,
        api_url: str | None = None,
        api_status_code: int | None = None,
        api_request_payload: str | None = None,
        api_response_body: str | None = None,
    ) -> dict[str, Any]:
        """
        Call LLM and return parsed analysis dict.

        Returns dict with keys:
          failure_type, failure_summary, root_cause_analysis,
          failed_line, suggestions (list)
        """
        api_context = ""
        if api_url or api_status_code or api_response_body:
            api_context = _API_CONTEXT_TEMPLATE.format(
                api_url=api_url or "N/A",
                api_status_code=api_status_code or "N/A",
                api_request_payload=(api_request_payload or "N/A")[:800],
                api_response_body=(api_response_body or "N/A")[:1200],
            )

        prompt = _FIX_PROMPT_TEMPLATE.format(
            test_code=test_code[:3000],
            traceback=traceback[:2000],
            exception_type=exception_type,
            exception_message=exception_message[:300],
            failed_at=failed_at or "unknown",
            failed_line=failed_line or "unknown",
            framework=framework,
            api_context=api_context,
        )

        try:
            provider = get_llm_provider()
            raw_response = await provider.generate_completion(prompt)
        except Exception as exc:
            logger.error("[TestFixGenerator] LLM call failed: %s", exc)
            return self._fallback_response(exception_type, exception_message, str(exc))

        parsed = self.parser.extract_json(raw_response)
        if not parsed:
            logger.warning("[TestFixGenerator] LLM returned unparseable JSON, using fallback")
            return self._fallback_response(
                exception_type, exception_message,
                "LLM response could not be parsed as JSON",
            )

        # Normalize and validate
        return self._normalize(parsed, exception_type)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize(data: dict[str, Any], default_exc_type: str) -> dict[str, Any]:
        """Ensure all required keys exist with correct types."""
        suggestions_raw = data.get("suggestions", [])
        suggestions = []
        for s in suggestions_raw:
            if not isinstance(s, dict):
                continue
            suggestions.append({
                "title": str(s.get("title", "Fix suggestion")),
                "root_cause": str(s.get("root_cause", "")),
                "fix_description": str(s.get("fix_description", "")),
                "code_diff": str(s.get("code_diff", "")),
                "confidence": float(s.get("confidence", 0.5)),
                "fix_type": str(s.get("fix_type", "code")),
                "affects_lines": [int(x) for x in s.get("affects_lines", []) if str(x).isdigit()],
            })

        # Sort by confidence descending
        suggestions.sort(key=lambda x: x["confidence"], reverse=True)

        return {
            "failure_type": str(data.get("failure_type", default_exc_type)),
            "failure_summary": str(data.get("failure_summary", "Test failed")),
            "root_cause_analysis": str(data.get("root_cause_analysis", "")),
            "failed_line": str(data.get("failed_line", "")),
            "suggestions": suggestions,
        }

    @staticmethod
    def _fallback_response(exc_type: str, exc_message: str, reason: str) -> dict[str, Any]:
        """Minimal response when LLM is unavailable."""
        return {
            "failure_type": exc_type,
            "failure_summary": f"{exc_type}: {exc_message[:120]}",
            "root_cause_analysis": (
                f"LLM analysis unavailable ({reason}). "
                f"Exception: {exc_type} — {exc_message}"
            ),
            "failed_line": "",
            "suggestions": [],
        }
