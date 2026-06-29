"""
Batch Analysis Service — orchestrates the full API 2 pipeline.

For each test case:
  1. Parse artifacts
  2. Decision Agent classifies (9 rules, evidence priority) + routes
  3. Build evidence chain
  4. LLM Agent or healing pipeline generates the fix
  5. Validator confirms the fix
  6. Assemble result + batch summary
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

from src.api.schemas.test_batch import (
    BatchOptions,
    Evidence,
    TestBatchResponse,
    TestCaseInput,
    TestCaseResult,
)
from src.services.test_batch.artifact_parser import ArtifactParser
from src.services.test_batch.decision_agent import (
    ROUTE_HEAL_SELECTOR,
    ROUTE_LLM,
    ROUTE_NO_FIX,
    ROUTE_VALIDATOR,
    DecisionAgent,
)
from src.services.test_batch.llm_agent import LLMAgent
from src.services.test_batch.validator import FixValidator

logger = logging.getLogger(__name__)


class BatchAnalysisService:

    def __init__(self) -> None:
        self.parser = ArtifactParser()
        self.decision_agent = DecisionAgent()
        self.llm_agent = LLMAgent()
        self.validator = FixValidator()

    async def process(
        self,
        batch_id: str | None,
        test_cases: list[TestCaseInput],
        options: BatchOptions,
    ) -> TestBatchResponse:
        batch_id = batch_id or str(uuid.uuid4())

        results = await asyncio.gather(
            *[self._analyze_case(tc, options) for tc in test_cases],
            return_exceptions=False,
        )

        return TestBatchResponse(
            batch_id=batch_id,
            total_cases=len(test_cases),
            results=list(results),
        )

    async def _analyze_case(
        self,
        tc: TestCaseInput,
        options: BatchOptions,
    ) -> TestCaseResult:
        case_id = tc.test_case_id or str(uuid.uuid4())

        try:
            return await self._run_pipeline(case_id, tc, options)
        except Exception as exc:
            logger.error("[BatchService] Case %s failed: %s", case_id, exc, exc_info=True)
            return TestCaseResult(
                test_case_id=case_id,
                test_name=tc.test_name,
                error=str(exc),
            )

    async def _run_pipeline(
        self,
        case_id: str,
        tc: TestCaseInput,
        options: BatchOptions,
    ) -> TestCaseResult:
        # Step 1 — Parse artifacts
        raw_artifacts = {
            "playwright_log": tc.artifacts.playwright_log or "",
            "network_log": tc.artifacts.network_log or "",
            "console_log": tc.artifacts.console_log or "",
        }
        parsed = self.parser.parse(
            traceback=tc.traceback,
            test_code=tc.test_code,
            playwright_log=tc.artifacts.playwright_log,
            network_log=tc.artifacts.network_log,
            console_log=tc.artifacts.console_log,
        )

        # Step 2 — Decision Agent: classify (9 rules) + route
        classification = self.decision_agent.classify(tc.traceback, parsed, raw_artifacts)
        decision = self.decision_agent.decide(
            classification=classification,
            parsed=parsed,
            heal_selectors=options.heal_selectors,
            generate_fix=options.generate_fix,
        )

        logger.info(
            "[Pipeline] case=%s type=%s rule=%s route=%s",
            case_id, classification.primary_type, classification.rule_matched, decision.route,
        )

        # Step 3 — Evidence (flat: source + fact only)
        raw_evidence = self.decision_agent.build_evidence_chain(
            traceback=tc.traceback,
            parsed=parsed,
            classification=classification,
            raw_artifacts=raw_artifacts,
        )
        evidence = [
            Evidence(source=e["source"], fact=e["fact"])
            for e in raw_evidence
            if e.get("source") != "artifact absent"
        ]

        # Step 4 — LLM diagnostic (always runs)
        diagnostic = await self._get_llm_diagnostic(
            tc, parsed, classification, raw_artifacts,
        )

        # Step 5 — Fix (route-dependent)
        fix_status, fixed_code, fix_explanation = await self._generate_fix(
            decision.route, tc, parsed, raw_artifacts, options, diagnostic,
        )

        # Step 6 — Recommendation
        recommendation = self._build_recommendation(classification, parsed)

        return TestCaseResult(
            test_case_id=case_id,
            test_name=tc.test_name,
            failure_type=classification.primary_type,
            confidence=classification.confidence,
            is_flaky=True if classification.is_flaky else None,
            backend_involved=True if classification.backend_involved else None,
            selector_involved=True if classification.selector_involved else None,
            root_cause=diagnostic.get("root_cause_detail") or f"{classification.primary_type.replace('_', ' ').title()}: {parsed.exception_message or tc.traceback[:120]}",
            evidence=evidence,
            fix_status=fix_status,
            fixed_code=fixed_code,
            fix_explanation=fix_explanation,
            recommendation=recommendation,
        )

    async def _generate_fix(
        self,
        route: str,
        tc: TestCaseInput,
        parsed: Any,
        raw_artifacts: dict,
        options: BatchOptions,
        diagnostic: dict | None = None,
    ) -> tuple[str, str | None, str | None]:
        """Returns (fix_status, fixed_code, fix_explanation)."""
        diag = diagnostic or {}

        if route == ROUTE_NO_FIX:
            return "not_applicable", None, None

        if route == ROUTE_HEAL_SELECTOR:
            heal_result = await self._call_healing_pipeline(tc, parsed)
            if heal_result:
                return "generated", heal_result.get("suggested_selector"), heal_result.get("test_diagnostic")
            return "needs_html", None, "Selector fix needs current page HTML. Use /api/v1/compare/html/."

        if route == ROUTE_VALIDATOR:
            snippet = self._deterministic_fix(tc.traceback, parsed)
            if snippet:
                validation = self.validator.validate_python(snippet)
                if validation.is_valid:
                    return "generated", snippet, "Deterministic fix based on error pattern."
            return "failed", None, None

        if route == ROUTE_LLM:
            snippet = diag.get("fixed_code_snippet")
            if snippet:
                py_validation = self.validator.validate_python(snippet)
                if not py_validation.is_valid:
                    logger.warning("[Pipeline] LLM fix failed syntax validation: %s", py_validation.reason)
                    snippet = None
            return ("generated" if snippet else "no_fix"), snippet, diag.get("explanation")

        return "failed", None, None

    async def _call_healing_pipeline(
        self, tc: TestCaseInput, parsed: Any
    ) -> dict | None:
        """
        Selector healing requires two HTML snapshots (previous + current page).
        Batch mode only receives traceback + test code — no HTML is available,
        so healing is always deferred to API 1 (/compare/html/).
        """
        return None

    def _deterministic_fix(self, traceback: str, parsed: Any) -> str | None:
        import re
        m = re.search(r"No module named '([^']+)'", traceback)
        if m:
            module = m.group(1)
            return f"# Run: pip install {module}\nimport {module}"
        return None

    async def _get_llm_diagnostic(
        self,
        tc: TestCaseInput,
        parsed: Any,
        classification: Any,
        raw_artifacts: dict,
        max_retries: int = 2,
    ) -> dict:
        """Call LLM for diagnostic on every test case. Validate and retry if empty."""
        extra_parts = []
        if parsed.failed_network_requests:
            extra_parts.append(f"Failed API calls: {parsed.failed_network_requests}")
        if tc.api_context and tc.api_context.response_body:
            extra_parts.append(f"API response: {tc.api_context.response_body[:200]}")
        extra_parts.append(f"Classification: {classification.primary_type} ({classification.rule_matched})")
        if classification.backend_involved:
            extra_parts.append("IMPORTANT: This is a backend/infrastructure issue. Do NOT suggest test code changes. Explain what went wrong on the server side.")

        for attempt in range(1, max_retries + 1):
            try:
                result = await self.llm_agent.generate_fix(
                    failure_type=classification.primary_type,
                    traceback=tc.traceback,
                    test_code=tc.test_code or "",
                    playwright_log=raw_artifacts.get("playwright_log", ""),
                    network_log=raw_artifacts.get("network_log", ""),
                    console_log=raw_artifacts.get("console_log", ""),
                    extra_context="\n".join(extra_parts),
                )
                # Validate: root_cause_detail must be non-empty and specific
                detail = (result.get("root_cause_detail") or "").strip()
                if detail and len(detail) > 15 and "could not" not in detail.lower():
                    logger.info("[Diagnostic] Valid diagnostic on attempt %d for %s", attempt, tc.test_case_id)
                    return result
                logger.warning("[Diagnostic] Empty/generic diagnostic on attempt %d for %s, retrying", attempt, tc.test_case_id)
            except Exception as exc:
                logger.warning("[Diagnostic] Attempt %d failed for %s: %s", attempt, tc.test_case_id, exc)

        return {}

    def _build_recommendation(self, classification: Any, parsed: Any) -> str | None:
        ftype = classification.primary_type
        parts: list[str] = []

        if ftype == "selector_broken":
            sel = parsed.timed_out_selector
            parts.append(f"Selector '{sel}' is broken." if sel else "A selector is broken.")
            parts.append("Use data-testid attributes for stability. Call /api/v1/compare/html/ with the page HTML to auto-heal.")
        elif ftype == "timeout":
            parts.append("Add page.wait_for_selector() before page.click() to handle slow loads.")
        elif ftype == "backend_api_failure":
            urls = [r.get("url", "") for r in parsed.failed_network_requests[:2]]
            parts.append(f"Backend returned 5xx on {urls[0]}." if urls else "Backend returned 5xx.")
            parts.append("Do NOT change test code — investigate backend service logs.")
        elif ftype == "auth_failure":
            parts.append("401/403 response — credentials expired or missing. Refresh tokens in test setup or mock the auth endpoint.")
        elif ftype == "assertion_failure":
            parts.append("Verify expected values match current production behaviour. Update assertion if the API or UI changed.")
        elif ftype == "database_error":
            parts.append("Database error detected — check for deadlocks, connection pool exhaustion, or migration issues.")
        elif ftype == "flaky_test":
            parts.append("Add retry logic or explicit waits. Check for JavaScript race conditions.")
        elif ftype == "syntax_import_error":
            parts.append("Fix the import or syntax error. Install missing packages.")

        if parsed.console_errors and ftype != "flaky_test":
            parts.append(f"Browser console has {len(parsed.console_errors)} error(s) — may cause intermittent failures.")

        return " ".join(parts) if parts else None
