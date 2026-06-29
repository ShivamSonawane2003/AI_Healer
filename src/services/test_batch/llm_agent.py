"""
LLM Agent — generates fix suggestions for test failures (API 2).

Uses the same active LLM route as the healer pipeline (API 1)
via call_model() from src.agents.base. OpenRouter is active by default.
"""

from __future__ import annotations

import ast
import json
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)


def _build_prompt(
    failure_type: str,
    traceback: str,
    test_code: str,
    playwright_log: str = "",
    network_log: str = "",
    console_log: str = "",
    extra_context: str = "",
) -> str:
    artifacts_block = ""
    if network_log:
        artifacts_block += f"\n## Network Log\n{network_log[:1200]}\n"
    if playwright_log:
        artifacts_block += f"\n## Playwright Log\n{playwright_log[:1200]}\n"
    if console_log:
        artifacts_block += f"\n## Browser Console Log\n{console_log[:800]}\n"
    if extra_context:
        artifacts_block += f"\n## Additional Context\n{extra_context[:400]}\n"

    test_code_block = f"\n## Test Code\n{test_code[:2500]}\n" if test_code and test_code.strip() else ""

    fix_guidance = {
        "assertion_failure": "If test code is provided, update the assertion to match actual output. fix_type='assertion_update'.",
        "timeout": "If test code is provided, add wait_for_selector() before the action. fix_type='timeout_increase'.",
        "selector_broken": "Propose alternative selector from the logs (data-testid, aria-label). fix_type='selector_update'.",
        "backend_api_failure": "Backend issue — do NOT change test code. Set fixed_code_snippet to null.",
        "auth_failure": "Auth/permission issue — do NOT change test code. Set fixed_code_snippet to null.",
        "database_error": "Database issue — do NOT change test code. Set fixed_code_snippet to null.",
    }.get(failure_type, "Provide the minimal code fix if possible. fix_type='code'.")

    return f"""\
You are an expert QA engineer. Diagnose this test failure AND provide a fix if possible.

## Step 1 — DIAGNOSE (required for every test case)
Read every artifact below in priority order: Network Log → Playwright Log → Console Log → Traceback → Test Code.
In root_cause_detail, cite specific evidence: quote HTTP status codes, error messages, log lines, selectors, and line numbers you found in the artifacts.

## Step 2 — FIX (only when test code is provided and failure is fixable in test code)
{fix_guidance}
If no test code is provided or the issue is backend/infra, set fixed_code_snippet to null.

## Failure Type: {failure_type}

## Traceback
{traceback[:2500]}
{test_code_block}{artifacts_block}
## Output (JSON ONLY — no markdown, no text outside the JSON)
{{
  "root_cause_detail": "<2-3 sentences diagnosing WHY the test failed — MUST reference specific log entries, status codes, or error messages from the artifacts above>",
  "fixed_code_snippet": "<minimal changed code lines, or null if not a test code issue or no test code provided>",
  "explanation": "<1 sentence: what the fix does, or null if no fix>",
  "confidence": 0.0,
  "fix_type": "selector_update|assertion_update|import_fix|timeout_increase|code",
  "framework_detected": "<pytest|playwright|selenium|cypress|jest|null>"
}}
"""


class LLMAgent:

    async def generate_fix(
        self,
        failure_type: str,
        traceback: str,
        test_code: str,
        playwright_log: str = "",
        network_log: str = "",
        console_log: str = "",
        extra_context: str = "",
        max_retries: int = 3,
    ) -> dict[str, Any]:
        from src.agents.base import call_model

        prompt = _build_prompt(
            failure_type=failure_type,
            traceback=traceback,
            test_code=test_code,
            playwright_log=playwright_log,
            network_log=network_log,
            console_log=console_log,
            extra_context=extra_context,
        )

        for attempt in range(1, max_retries + 1):
            try:
                raw = await call_model(prompt, temperature=0.1, max_tokens=2048)
                parsed = self._parse(raw)
                if parsed:
                    logger.info("[LLMAgent] Fix generated on attempt %d", attempt)
                    return parsed
                logger.warning("[LLMAgent] Bad JSON on attempt %d, retrying", attempt)
            except Exception as exc:
                logger.warning("[LLMAgent] Attempt %d failed: %s", attempt, exc)

        return {
            "root_cause_detail": None,
            "fixed_code_snippet": None,
            "explanation": None,
            "confidence": 0.0,
            "fix_type": None,
            "framework_detected": None,
        }

    def _parse(self, raw: str) -> dict[str, Any] | None:
        clean = re.sub(r"```(?:json)?|```", "", raw).strip()

        # 1. Direct JSON parse (strict)
        try:
            return json.loads(clean)
        except (json.JSONDecodeError, ValueError):
            pass

        # Extract first {...} block — handles prose before/after the JSON object
        start = clean.find("{")
        end = clean.rfind("}")
        if start >= 0 and end > start:
            chunk = clean[start:end + 1]

            # 2. Strict JSON on extracted chunk
            try:
                return json.loads(chunk)
            except (json.JSONDecodeError, ValueError):
                pass

            # 3. Non-strict JSON — allows literal newlines/tabs inside strings
            #    (model often writes diff fields with unescaped newlines)
            try:
                return json.JSONDecoder(strict=False).decode(chunk)
            except (json.JSONDecodeError, ValueError):
                pass

            # 4. Python-literal fallback — handles None/True/False/single-quotes
            try:
                result = ast.literal_eval(chunk)
                if isinstance(result, dict):
                    return json.loads(json.dumps(result, default=str))
            except (ValueError, SyntaxError):
                pass

        logger.warning("[LLMAgent] Unparseable LLM response. First 300 chars: %.300s", clean)
        return None
