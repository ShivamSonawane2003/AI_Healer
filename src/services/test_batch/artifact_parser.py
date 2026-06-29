"""
Artifact Parser — extracts structured data from raw test failure artifacts.

Handles: traceback, test_code, playwright_log, network_log, console_log.
No AI used here — pure text parsing.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

_REDACT_PATTERNS = [
    (re.compile(r'(api[_-]?key\s*[=:]\s*)[^\s\'"&,]+', re.I), r'\1[REDACTED]'),
    (re.compile(r'(password\s*[=:]\s*)[^\s\'"&,]+', re.I), r'\1[REDACTED]'),
    (re.compile(r'(token\s*[=:]\s*)[^\s\'"&,]+', re.I), r'\1[REDACTED]'),
    (re.compile(r'Bearer\s+[A-Za-z0-9\-._~+/]+=*', re.I), 'Bearer [REDACTED]'),
]


@dataclass
class ParsedArtifacts:
    # From traceback
    exception_type: str = ""
    exception_message: str = ""
    failed_file: str = ""
    failed_line_number: int | None = None
    failed_code_snippet: str = ""

    # From logs
    timed_out_selector: str | None = None
    failed_network_requests: list[dict] = field(default_factory=list)
    console_errors: list[str] = field(default_factory=list)
    playwright_errors: list[str] = field(default_factory=list)

    # Summary of what was used
    artifacts_used: list[str] = field(default_factory=list)


def _redact(text: str) -> str:
    for pattern, replacement in _REDACT_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class ArtifactParser:

    def parse(
        self,
        traceback: str,
        test_code: str,
        playwright_log: str | None = None,
        network_log: str | None = None,
        console_log: str | None = None,
    ) -> ParsedArtifacts:
        result = ParsedArtifacts()

        if traceback:
            self._parse_traceback(traceback, result)
            result.artifacts_used.append("traceback")

        if test_code:
            result.artifacts_used.append("test_code")

        if playwright_log:
            self._parse_playwright_log(playwright_log, result)
            result.artifacts_used.append("playwright_log")

        if network_log:
            self._parse_network_log(network_log, result)
            result.artifacts_used.append("network_log")

        if console_log:
            self._parse_console_log(console_log, result)
            result.artifacts_used.append("console_log")

        return result

    def _parse_traceback(self, tb: str, result: ParsedArtifacts) -> None:
        # Prefer "E  ExceptionType: message" lines (pytest/playwright format)
        # e.g. "E  playwright._impl._errors.TimeoutError: Timeout 30000ms exceeded."
        # e.g. "E  AssertionError: assert 'X' in 'Y'"
        exc_line = re.search(
            r'^E\s+([\w.]*(?:Error|Exception|Warning|Failure|Interrupt))\s*:\s*(.*)',
            tb, re.MULTILINE,
        )
        if exc_line:
            # Take only the short class name (last dotted segment)
            result.exception_type = exc_line.group(1).split(".")[-1]
            result.exception_message = exc_line.group(2).strip()
        else:
            # Fallback: parse last line, but handle "file:line: ExcType" pattern
            last_line = tb.strip().splitlines()[-1] if tb.strip() else ""
            # "tests/foo.py:18: TimeoutError" → type=TimeoutError, skip file/line prefix
            file_line_exc = re.match(r'.+:\d+:\s*(\w+)\s*$', last_line)
            if file_line_exc:
                result.exception_type = file_line_exc.group(1).strip()
            elif ":" in last_line:
                parts = last_line.split(":", 1)
                result.exception_type = parts[0].strip()
                result.exception_message = parts[1].strip()
            else:
                result.exception_type = last_line.strip()

        # File + line from traceback frames
        file_line = re.search(r'File "([^"]+)", line (\d+)', tb)
        if file_line:
            result.failed_file = file_line.group(1)
            result.failed_line_number = int(file_line.group(2))

        # Code snippet from traceback
        snippet_match = re.search(r'^\s{4}(.+)$', tb, re.MULTILINE)
        if snippet_match:
            result.failed_code_snippet = snippet_match.group(1).strip()

        # Selector from timeout errors
        sel_match = re.search(r"waiting for selector ['\"]([^'\"]+)['\"]", tb, re.I)
        if sel_match:
            result.timed_out_selector = sel_match.group(1)

    def _parse_playwright_log(self, log: str, result: ParsedArtifacts) -> None:
        for line in log.splitlines():
            low = line.lower()
            if "not found" in low or "timeout" in low or "waiting for" in low:
                result.playwright_errors.append(line.strip())
            # Extract selector from log lines
            sel = re.search(r"selector ['\"]([^'\"]+)['\"]", line, re.I)
            if sel and not result.timed_out_selector:
                result.timed_out_selector = sel.group(1)

    def _parse_network_log(self, log: str, result: ParsedArtifacts) -> None:
        try:
            entries = json.loads(log)
            if isinstance(entries, list):
                for entry in entries:
                    if isinstance(entry, dict):
                        status = entry.get("status", 0)
                        if isinstance(status, int) and status >= 400:
                            result.failed_network_requests.append({
                                "url": entry.get("url", ""),
                                "method": entry.get("method", ""),
                                "status": status,
                            })
                return
        except (json.JSONDecodeError, TypeError):
            pass

        # Plain-text network log — handle common formats:
        #   "POST /api/orders => 500 Internal Server Error"
        #   "GET /api/profile => 401 Unauthorized"
        #   "POST /api/orders 500"
        #   "POST /api/orders: 500"
        #   "[POST] /api/orders - 500"
        _NET_LINE_RE = re.compile(
            r'(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(\S+)\s*(?:=>|->|:|[-–]|\s)\s*(\d{3})',
            re.I,
        )
        for line in log.splitlines():
            m = _NET_LINE_RE.search(line)
            if m and int(m.group(3)) >= 400:
                result.failed_network_requests.append({
                    "method": m.group(1).upper(),
                    "url": m.group(2),
                    "status": int(m.group(3)),
                })

    def _parse_console_log(self, log: str, result: ParsedArtifacts) -> None:
        for line in log.splitlines():
            low = line.lower()
            if "error" in low or "exception" in low or "uncaught" in low:
                result.console_errors.append(line.strip())
