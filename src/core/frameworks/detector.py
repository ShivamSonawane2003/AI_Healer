"""
Multi-Framework Selector Detector.

Scans any source code file (Playwright, Selenium, Cypress, WebdriverIO,
Puppeteer, TestCafe, Robot Framework) and extracts all automation selectors
with their line numbers, framework, method, and selector type.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from src.core.frameworks.frameworks import FRAMEWORK_PATTERNS, FrameworkPattern

logger = logging.getLogger(__name__)


class FoundSelector:
    """A selector extracted from source code."""

    __slots__ = (
        "value", "framework", "method", "selector_type",
        "line_number", "line_content", "file_path"
    )

    def __init__(
        self,
        value: str,
        framework: str,
        method: str,
        selector_type: str,
        line_number: int,
        line_content: str,
        file_path: str = "",
    ) -> None:
        self.value = value
        self.framework = framework
        self.method = method
        self.selector_type = selector_type
        self.line_number = line_number
        self.line_content = line_content.strip()
        self.file_path = file_path

    def to_dict(self) -> dict[str, Any]:
        return {
            "selector": self.value,
            "framework": self.framework,
            "method": self.method,
            "selector_type": self.selector_type,
            "line_number": self.line_number,
            "line_content": self.line_content,
            "file_path": self.file_path,
        }

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<FoundSelector {self.framework}/{self.method} "
            f"'{self.value}' L{self.line_number}>"
        )


class MultiFrameworkDetector:
    """
    Scans source code line-by-line and extracts automation selectors
    for every supported test framework.
    """

    def __init__(self, patterns: list[FrameworkPattern] | None = None) -> None:
        self.patterns = patterns or FRAMEWORK_PATTERNS

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def scan_code(self, code: str, file_path: str = "") -> list[FoundSelector]:
        """
        Scan source code string and return all detected selectors.

        Args:
            code: Raw source code (any supported language/framework).
            file_path: Optional path label for reporting.

        Returns:
            List of FoundSelector objects.
        """
        found: list[FoundSelector] = []
        lines = code.splitlines()

        for line_no, line in enumerate(lines, start=1):
            for pat in self.patterns:
                match = pat.pattern.search(line)
                if match:
                    selector_val = match.group("selector").strip()
                    if selector_val:
                        found.append(FoundSelector(
                            value=selector_val,
                            framework=pat.framework,
                            method=pat.method,
                            selector_type=pat.selector_type,
                            line_number=line_no,
                            line_content=line,
                            file_path=file_path,
                        ))

        logger.debug(
            f"[Detector] {file_path or 'code'}: found {len(found)} selectors "
            f"across {len({f.framework for f in found})} frameworks"
        )
        return found

    def scan_file(self, file_path: str | Path) -> list[FoundSelector]:
        """
        Scan a single source file.

        Args:
            file_path: Path to the test script / automation file.

        Returns:
            List of FoundSelector objects.
        """
        path = Path(file_path)
        if not path.exists() or not path.is_file():
            logger.warning(f"[Detector] File not found: {path}")
            return []

        try:
            code = path.read_text(encoding="utf-8", errors="ignore")
        except Exception as exc:
            logger.error(f"[Detector] Failed to read {path}: {exc}")
            return []

        return self.scan_code(code, str(path))

    def scan_directory(
        self,
        directory: str | Path,
        extensions: list[str] | None = None,
        recursive: bool = True,
    ) -> list[FoundSelector]:
        """
        Scan an entire directory for selectors.

        Args:
            directory: Root directory to scan.
            extensions: File extensions to include (default: common test exts).
            recursive: Whether to recurse into subdirectories.

        Returns:
            Combined list of all found selectors across all files.
        """
        root = Path(directory)
        if not root.exists() or not root.is_dir():
            logger.warning(f"[Detector] Directory not found: {root}")
            return []

        exts = set(extensions or [
            ".ts", ".tsx", ".js", ".jsx", ".mjs",
            ".py", ".java", ".rb",           # Selenium/Robot/Capybara
            ".feature",                       # Gherkin/Cucumber
            ".robot",                         # Robot Framework
        ])

        results: list[FoundSelector] = []
        glob = root.rglob("*") if recursive else root.glob("*")

        for file in glob:
            if file.is_file() and file.suffix.lower() in exts:
                # Skip node_modules, .git, build dirs
                parts = set(file.parts)
                if parts & {"node_modules", ".git", "dist", "build", "__pycache__"}:
                    continue
                results.extend(self.scan_file(file))

        logger.info(
            f"[Detector] Scanned {root}: {len(results)} selectors found"
        )
        return results

    def detect_framework(self, code: str) -> str | None:
        """
        Auto-detect the dominant test framework in source code.

        Returns framework name or None.
        """
        counts: dict[str, int] = {}
        for sel in self.scan_code(code):
            counts[sel.framework] = counts.get(sel.framework, 0) + 1

        if not counts:
            return None
        return max(counts, key=lambda k: counts[k])
