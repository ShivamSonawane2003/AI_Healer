"""
Decision Agent — implements the 9-rule classification spec with strict evidence priority.

Evidence priority (highest wins, overrides lower):
  network_log > playwright_log > console_log > traceback > test_code

Rules evaluated in order; first match wins:
  RULE 1 — BACKEND_API_FAILURE  (network_log 5xx)
  RULE 2 — AUTH_FAILURE         (network_log 401/403)
  RULE 3 — SELECTOR_BROKEN      (playwright_log selector error + no 4xx/5xx)
  RULE 4 — TIMEOUT              (TimeoutError in traceback, no prior rule matched)
  RULE 5 — ASSERTION_FAILURE    (AssertionError, no 4xx/5xx, no locator failure)
  RULE 6 — DATABASE_ERROR       (DB keywords in any artifact)
  RULE 7 — FLAKY_TEST           (non-deterministic, no consistent cause)
  RULE 8 — SYNTAX_OR_IMPORT_ERROR
  RULE 9 — UNKNOWN
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from src.services.test_batch.artifact_parser import ParsedArtifacts

logger = logging.getLogger(__name__)

# ── Failure type constants ────────────────────────────────────────────────────
BACKEND_API_FAILURE  = "backend_api_failure"
AUTH_FAILURE         = "auth_failure"
SELECTOR_BROKEN      = "selector_broken"
TIMEOUT              = "timeout"
ASSERTION_FAILURE    = "assertion_failure"
DATABASE_ERROR       = "database_error"
FLAKY_TEST           = "flaky_test"
SYNTAX_IMPORT_ERROR  = "syntax_import_error"
UNKNOWN              = "unknown"

# Legacy aliases kept for compatibility
API_FAILURE          = BACKEND_API_FAILURE
IMPORT_ERROR         = SYNTAX_IMPORT_ERROR
SYNTAX_ERROR         = SYNTAX_IMPORT_ERROR
ENVIRONMENT          = "environment"

# ── Fix routes ────────────────────────────────────────────────────────────────
ROUTE_HEAL_SELECTOR = "heal_selector"
ROUTE_LLM           = "llm_agent"
ROUTE_VALIDATOR     = "validator_only"
ROUTE_NO_FIX        = "no_fix"


@dataclass
class Classification:
    primary_type: str
    confidence: float
    is_flaky: bool = False
    secondary_types: list[str] = field(default_factory=list)
    rule_matched: str = ""
    rules_evaluated: list[str] = field(default_factory=list)
    backend_involved: bool = False
    selector_involved: bool = False

    def __post_init__(self):
        if self.secondary_types is None:
            self.secondary_types = []
        if self.rules_evaluated is None:
            self.rules_evaluated = []


@dataclass
class DecisionResult:
    route: str
    classification: Classification
    reason: str


class DecisionAgent:
    """
    Classifies test failures using 9 deterministic rules in strict priority order.
    Network log evidence supersedes traceback evidence (per spec).
    """

    def classify(self, traceback: str, parsed: ParsedArtifacts, raw_artifacts: dict | None = None) -> Classification:
        """
        Apply 9 rules in order. First match wins.
        raw_artifacts = {"playwright_log": str, "network_log": str, "console_log": str}
        """
        raw = raw_artifacts or {}
        network_raw   = raw.get("network_log", "") or ""
        playwright_raw = raw.get("playwright_log", "") or ""
        console_raw   = raw.get("console_log", "") or ""
        all_artifacts = f"{network_raw}\n{playwright_raw}\n{console_raw}\n{traceback}"

        evaluated: list[str] = []

        # ── RULE 1 — BACKEND_API_FAILURE ─────────────────────────────────────
        evaluated.append("RULE 1 — BACKEND_API_FAILURE")
        network_statuses = [r["status"] for r in parsed.failed_network_requests]
        has_5xx = any(s >= 500 for s in network_statuses)
        if has_5xx:
            return Classification(
                primary_type=BACKEND_API_FAILURE,
                confidence=0.97,
                rule_matched="RULE 1 — BACKEND_API_FAILURE",
                rules_evaluated=evaluated,
                backend_involved=True,
                selector_involved=False,
            )

        # ── RULE 2 — AUTH_FAILURE ─────────────────────────────────────────────
        evaluated.append("RULE 2 — AUTH_FAILURE")
        has_auth_fail = any(s in (401, 403) for s in network_statuses)
        if has_auth_fail:
            return Classification(
                primary_type=AUTH_FAILURE,
                confidence=0.96,
                rule_matched="RULE 2 — AUTH_FAILURE",
                rules_evaluated=evaluated,
                backend_involved=True,
                selector_involved=False,
            )

        # ── RULE 3 — SELECTOR_BROKEN ──────────────────────────────────────────
        evaluated.append("RULE 3 — SELECTOR_BROKEN")
        _SELECTOR_SIGNALS = re.compile(
            r"waiting for selector|no element matching|"
            r"strict mode violation|ElementNotFound|"
            r"NoSuchElementException|TimeoutError.*selector|selector.*not found",
            re.I,
        )
        has_no_4xx = not any(s >= 400 for s in network_statuses)
        playwright_has_selector_err = bool(playwright_raw and _SELECTOR_SIGNALS.search(playwright_raw))
        # Only trust traceback for selector signals when the exception is NOT an assertion
        is_assertion = bool(re.search(r"Assert(?:ion)?Error", traceback, re.I))
        traceback_has_selector_err = bool(not is_assertion and _SELECTOR_SIGNALS.search(traceback))
        if (playwright_has_selector_err or traceback_has_selector_err) and has_no_4xx:
            conf = 0.92 if playwright_has_selector_err else 0.85
            return Classification(
                primary_type=SELECTOR_BROKEN,
                confidence=conf,
                rule_matched="RULE 3 — SELECTOR_BROKEN",
                rules_evaluated=evaluated,
                backend_involved=False,
                selector_involved=True,
            )

        # ── RULE 4 — TIMEOUT ─────────────────────────────────────────────────
        evaluated.append("RULE 4 — TIMEOUT")
        if re.search(r"TimeoutError|timeout.*exceeded|timed out", traceback, re.I):
            return Classification(
                primary_type=TIMEOUT,
                confidence=0.85,
                rule_matched="RULE 4 — TIMEOUT",
                rules_evaluated=evaluated,
                backend_involved=False,
                selector_involved=bool(parsed.timed_out_selector),
            )

        # ── RULE 5 — ASSERTION_FAILURE ────────────────────────────────────────
        evaluated.append("RULE 5 — ASSERTION_FAILURE")
        has_no_locator_fail = not bool(playwright_raw and _SELECTOR_SIGNALS.search(playwright_raw))
        if re.search(r"AssertionError|assert .+==|assert .+in |to_have_text|to_be_visible", traceback, re.I) \
                and has_no_4xx and has_no_locator_fail:
            return Classification(
                primary_type=ASSERTION_FAILURE,
                confidence=0.88,
                rule_matched="RULE 5 — ASSERTION_FAILURE",
                rules_evaluated=evaluated,
                backend_involved=False,
                selector_involved=False,
            )

        # ── RULE 6 — DATABASE_ERROR ───────────────────────────────────────────
        evaluated.append("RULE 6 — DATABASE_ERROR")
        _DB_SIGNALS = re.compile(
            r"deadlock|connection pool|OperationalError|IntegrityError|"
            r"DB error|database|SQL error|psycopg|pymysql|sqlite",
            re.I,
        )
        if _DB_SIGNALS.search(all_artifacts):
            return Classification(
                primary_type=DATABASE_ERROR,
                confidence=0.90,
                rule_matched="RULE 6 — DATABASE_ERROR",
                rules_evaluated=evaluated,
                backend_involved=True,
                selector_involved=False,
            )

        # ── RULE 7 — FLAKY_TEST ───────────────────────────────────────────────
        evaluated.append("RULE 7 — FLAKY_TEST")
        is_flaky = bool(re.search(r"flak|intermittent|random|race condition|non.?determin", all_artifacts, re.I))
        if is_flaky:
            return Classification(
                primary_type=FLAKY_TEST,
                confidence=0.75,
                is_flaky=True,
                rule_matched="RULE 7 — FLAKY_TEST",
                rules_evaluated=evaluated,
                backend_involved=False,
                selector_involved=False,
            )

        # ── RULE 8 — SYNTAX_OR_IMPORT_ERROR ──────────────────────────────────
        evaluated.append("RULE 8 — SYNTAX_OR_IMPORT_ERROR")
        if re.search(r"SyntaxError|ImportError|ModuleNotFoundError|NameError|IndentationError", traceback, re.I):
            return Classification(
                primary_type=SYNTAX_IMPORT_ERROR,
                confidence=0.98,
                rule_matched="RULE 8 — SYNTAX_OR_IMPORT_ERROR",
                rules_evaluated=evaluated,
                backend_involved=False,
                selector_involved=False,
            )

        # ── RULE 9 — UNKNOWN ──────────────────────────────────────────────────
        evaluated.append("RULE 9 — UNKNOWN")
        return Classification(
            primary_type=UNKNOWN,
            confidence=0.40,
            rule_matched="RULE 9 — UNKNOWN",
            rules_evaluated=evaluated,
            backend_involved=False,
            selector_involved=False,
        )

    def build_evidence_chain(
        self,
        traceback: str,
        parsed: ParsedArtifacts,
        classification: Classification,
        raw_artifacts: dict | None = None,
    ) -> list[dict]:
        """Build a numbered causal evidence chain from all available artifacts."""
        raw = raw_artifacts or {}
        chain: list[dict] = []
        step = 1

        # Network log facts (highest priority)
        if parsed.failed_network_requests:
            for req in parsed.failed_network_requests[:3]:
                chain.append({
                    "step": step,
                    "source": "network_log",
                    "fact": f"{req.get('method','?')} {req.get('url','?')} → HTTP {req.get('status','?')}",
                    "significance": (
                        "5xx = backend failure — test code is not the root cause"
                        if req.get("status", 0) >= 500 else
                        "4xx auth error — session or credentials expired"
                        if req.get("status", 0) in (401, 403) else
                        "Non-2xx response may have caused the test failure"
                    ),
                })
                step += 1
        elif raw.get("network_log"):
            chain.append({
                "step": step,
                "source": "network_log",
                "fact": "Network log present — no failed (4xx/5xx) requests found",
                "significance": "Backend responses were healthy; failure is client-side",
            })
            step += 1
        else:
            chain.append({
                "step": step,
                "source": "artifact absent",
                "fact": "network_log not provided",
                "significance": "Cannot confirm whether backend was healthy; backend_involved confidence reduced",
            })
            step += 1

        # Playwright log facts
        if raw.get("playwright_log"):
            if parsed.timed_out_selector:
                chain.append({
                    "step": step,
                    "source": "playwright_log",
                    "fact": f"Selector timed out: '{parsed.timed_out_selector}'",
                    "significance": "Element not found in DOM within timeout — selector is broken or element removed",
                })
                step += 1
            if parsed.playwright_errors:
                for err in parsed.playwright_errors[:2]:
                    chain.append({
                        "step": step,
                        "source": "playwright_log",
                        "fact": err[:200],
                        "significance": "Browser automation error preceding the traceback exception",
                    })
                    step += 1
        else:
            chain.append({
                "step": step,
                "source": "artifact absent",
                "fact": "playwright_log not provided",
                "significance": "Cannot confirm exact browser action that failed",
            })
            step += 1

        # Console log facts
        if parsed.console_errors:
            for err in parsed.console_errors[:2]:
                chain.append({
                    "step": step,
                    "source": "console_log",
                    "fact": err[:200],
                    "significance": "JavaScript error in browser may have caused the UI to malfunction",
                })
                step += 1
        elif not raw.get("console_log"):
            chain.append({
                "step": step,
                "source": "artifact absent",
                "fact": "console_log not provided",
                "significance": "Cannot confirm browser-side JS errors",
            })
            step += 1

        # Traceback facts (always present)
        chain.append({
            "step": step,
            "source": "traceback",
            "fact": f"{parsed.exception_type}: {parsed.exception_message}" if parsed.exception_type else traceback[:200],
            "significance": f"Terminal exception — classified as {classification.primary_type} via {classification.rule_matched}",
        })
        step += 1

        return chain

    def decide(
        self,
        classification: Classification,
        parsed: ParsedArtifacts,
        heal_selectors: bool = True,
        generate_fix: bool = True,
    ) -> DecisionResult:
        ftype = classification.primary_type

        if not generate_fix:
            return DecisionResult(ROUTE_NO_FIX, classification, "generate_fix=false")

        if ftype == SELECTOR_BROKEN:
            if heal_selectors:
                return DecisionResult(ROUTE_HEAL_SELECTOR, classification, "Selector failure → API 1 healing pipeline")
            return DecisionResult(ROUTE_LLM, classification, "Selector failure — heal_selectors=false → LLM")

        if ftype == SYNTAX_IMPORT_ERROR:
            return DecisionResult(ROUTE_VALIDATOR, classification, "Syntax/import — deterministic fix, no LLM")

        if ftype in (BACKEND_API_FAILURE, AUTH_FAILURE, DATABASE_ERROR, ENVIRONMENT):
            return DecisionResult(ROUTE_NO_FIX, classification, f"{ftype} — backend/env issue, do not change test code")

        if ftype == FLAKY_TEST or classification.is_flaky:
            return DecisionResult(ROUTE_NO_FIX, classification, "Flaky — no deterministic fix")

        # ASSERTION_FAILURE, TIMEOUT, UNKNOWN → LLM
        return DecisionResult(ROUTE_LLM, classification, f"{ftype} → LLM Agent")
