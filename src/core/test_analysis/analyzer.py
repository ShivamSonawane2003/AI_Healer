"""
Test failure analyzer orchestrator.

Mirrors the HealerOrchestrator pattern:
  1. Parse traceback (TracebackParser — deterministic, fast)
  2. Detect framework, failed line, API issues
  3. Call LLM for root cause + fix suggestions (TestFixGenerator)
  4. Merge structured output into TestAnalysisResponse-compatible dict

Pure async — no DB writes. Designed for the synchronous /test/analyze endpoint.
"""

from __future__ import annotations

import logging
from typing import Any

from src.core.test_analysis.traceback_parser import TracebackParser
from src.core.test_analysis.fix_generator import TestFixGenerator

logger = logging.getLogger(__name__)


class TestFailureAnalyzer:
    """
    Orchestrates test failure analysis.

    Usage:
        analyzer = TestFailureAnalyzer()
        result = await analyzer.analyze(request_dict)
    """

    def __init__(self) -> None:
        self.tb_parser = TracebackParser()
        self.fix_gen = TestFixGenerator()

    async def analyze(
        self,
        *,
        traceback: str,
        test_code: str,
        test_name: str | None = None,
        framework: str = "auto",
        api_response_body: str | None = None,
        api_status_code: int | None = None,
        api_request_payload: str | None = None,
        api_url: str | None = None,
        extra_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Full analysis pipeline.

        Returns:
            Dict compatible with TestAnalysisResponse schema.
        """
        # Step 1: Deterministic traceback parsing (no LLM)
        parsed_tb = self.tb_parser.parse(traceback)
        logger.info(
            "[TestAnalyzer] Parsed traceback: exc=%s framework=%s api_issue=%s",
            parsed_tb.exception_type,
            parsed_tb.framework_detected,
            parsed_tb.api_issue_detected,
        )

        # Step 2: Resolve framework (request overrides auto-detection)
        resolved_framework = (
            framework
            if framework not in ("auto", "unknown", "")
            else parsed_tb.framework_detected
        )

        # Step 3: Merge API context — prefer explicit request values over traceback-detected
        resolved_status = api_status_code or parsed_tb.http_status_code
        api_issue = parsed_tb.api_issue_detected or bool(api_status_code or api_response_body)

        # Step 4: LLM analysis
        llm_result = await self.fix_gen.generate(
            test_code=test_code,
            traceback=traceback,
            exception_type=parsed_tb.exception_type,
            exception_message=parsed_tb.exception_message,
            failed_at=parsed_tb.failed_at,
            failed_line=parsed_tb.failed_line,
            framework=resolved_framework,
            api_url=api_url,
            api_status_code=resolved_status,
            api_request_payload=api_request_payload,
            api_response_body=api_response_body,
        )

        # Step 5: Merge into response dict
        # LLM-determined failed_line takes precedence if non-empty, else fall back to parser
        final_failed_line = llm_result.get("failed_line") or parsed_tb.failed_line

        return {
            "test_name": test_name,
            "failure_type": llm_result["failure_type"],
            "failure_summary": llm_result["failure_summary"],
            "root_cause_analysis": llm_result["root_cause_analysis"],
            "suggestions": llm_result["suggestions"],
            "framework_detected": resolved_framework,
            "failed_line": final_failed_line or None,
            "failed_at": parsed_tb.failed_at or None,
            "api_issue_detected": api_issue,
        }
