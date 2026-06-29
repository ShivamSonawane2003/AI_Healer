"""
Pure-stdlib Python traceback parser.

Extracts structured facts from a raw Python traceback string:
  - Exception type and message
  - Stack frames (file, line number, function name, code snippet)
  - Failed line (last user-code frame)
  - Detected framework (pytest / unittest / playwright / selenium / requests)
  - Whether an HTTP/API failure is present

No external dependencies. No LLM calls.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class StackFrame:
    file_path: str
    line_number: int
    function_name: str
    code_snippet: str = ""


@dataclass
class ParsedTraceback:
    raw: str
    exception_type: str = "Exception"
    exception_message: str = ""
    frames: list[StackFrame] = field(default_factory=list)
    # Last non-library frame (most relevant user code)
    failed_line: str = ""
    failed_at: str = ""          # "path/to/file.py:42"
    framework_detected: str = "unknown"
    api_issue_detected: bool = False
    http_status_code: int | None = None


# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------

_RE_FRAME = re.compile(
    r'File ["\']([^"\']+)["\'],\s+line (\d+),\s+in (\w+)',
)
_RE_EXCEPTION = re.compile(
    r'^([A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception|Warning|Fault|Failure|Timeout|Interrupt|'
    r'StopIteration|GeneratorExit|KeyboardInterrupt|SystemExit|AssertionError|BaseException|'
    r'BrokenPipeError|BufferError|ArithmeticError|LookupError|EnvironmentError|OSError|'
    r'ConnectionError|TimeoutError|HTTPError|JSONDecodeError|[A-Z][a-z]+Error))'
    r'(?::\s*(.*))?$',
    re.MULTILINE,
)
_RE_HTTP_STATUS = re.compile(r'\b([3-5]\d{2})\b')

_FRAMEWORK_SIGNALS: dict[str, list[str]] = {
    "pytest":     ["_pytest", "pytest", "conftest"],
    "unittest":   ["unittest", "TestCase"],
    "playwright": ["playwright", "async_playwright", "Page."],
    "selenium":   ["selenium", "webdriver", "WebDriver"],
    "requests":   ["requests.exceptions", "HTTPError", "ConnectionError", "requests.get", "requests.post"],
}

_STDLIB_PREFIXES = (
    "site-packages",
    "/lib/python",
    "\\lib\\python",
    "asyncio",
    "concurrent",
    "importlib",
)


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

class TracebackParser:
    """Parses a raw Python traceback into structured data."""

    def parse(self, raw: str) -> ParsedTraceback:
        result = ParsedTraceback(raw=raw)

        # 1. Extract exception type + message (last line(s) of traceback)
        self._parse_exception(raw, result)

        # 2. Extract stack frames
        lines = raw.splitlines()
        frames: list[StackFrame] = []
        for i, line in enumerate(lines):
            m = _RE_FRAME.search(line)
            if m:
                snippet = lines[i + 1].strip() if i + 1 < len(lines) else ""
                frames.append(StackFrame(
                    file_path=m.group(1),
                    line_number=int(m.group(2)),
                    function_name=m.group(3),
                    code_snippet=snippet,
                ))
        result.frames = frames

        # 3. Find last user-code frame (not stdlib/site-packages)
        user_frames = [f for f in frames if not any(p in f.file_path for p in _STDLIB_PREFIXES)]
        if user_frames:
            last = user_frames[-1]
            result.failed_line = last.code_snippet
            result.failed_at = f"{last.file_path}:{last.line_number}"
        elif frames:
            last = frames[-1]
            result.failed_line = last.code_snippet
            result.failed_at = f"{last.file_path}:{last.line_number}"

        # 4. Detect framework from frame paths + exception text
        result.framework_detected = self._detect_framework(raw, frames)

        # 5. Detect API/HTTP issues
        result.api_issue_detected = self._detect_api_issue(raw, result.exception_type)
        if result.api_issue_detected:
            m = _RE_HTTP_STATUS.search(raw)
            if m:
                result.http_status_code = int(m.group(1))

        return result

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_exception(raw: str, result: ParsedTraceback) -> None:
        """Extract last exception type + message from the traceback tail."""
        # Tracebacks end with ExceptionType: message
        tail = raw.strip().splitlines()
        for line in reversed(tail):
            line = line.strip()
            m = _RE_EXCEPTION.match(line)
            if m:
                result.exception_type = m.group(1)
                result.exception_message = (m.group(2) or "").strip()
                return
        # Fallback: look anywhere
        m = _RE_EXCEPTION.search(raw)
        if m:
            result.exception_type = m.group(1)
            result.exception_message = (m.group(2) or "").strip()

    @staticmethod
    def _detect_framework(raw: str, frames: list[StackFrame]) -> str:
        all_text = raw + " ".join(f.file_path + " " + f.function_name for f in frames)
        for framework, signals in _FRAMEWORK_SIGNALS.items():
            if any(sig in all_text for sig in signals):
                return framework
        return "unknown"

    @staticmethod
    def _detect_api_issue(raw: str, exc_type: str) -> bool:
        api_exc_types = {
            "HTTPError", "ConnectionError", "Timeout", "TimeoutError",
            "JSONDecodeError", "requests.exceptions.HTTPError",
            "requests.exceptions.ConnectionError",
            "urllib.error.HTTPError",
        }
        if exc_type in api_exc_types:
            return True
        api_keywords = ["status_code", "response.json()", "HTTPError", "404", "500", "403",
                        "requests.get", "requests.post", "httpx.get", "httpx.post",
                        "assert.*status", "assert.*200"]
        return any(kw in raw for kw in api_keywords)
