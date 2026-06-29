"""
Validator — checks whether a generated fix is syntactically valid.

For selector fixes: delegates to the existing SelectorMatcher.
For code fixes: checks Python syntax via compile().
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class ValidationResult:
    is_valid: bool
    reason: str = ""


class FixValidator:

    def validate_python(self, code: str) -> ValidationResult:
        """Check that a code snippet is valid Python syntax."""
        if not code or not code.strip():
            return ValidationResult(False, "Empty code snippet")
        try:
            compile(code, "<fix>", "exec")
            return ValidationResult(True, "Syntax OK")
        except SyntaxError as exc:
            return ValidationResult(False, f"SyntaxError: {exc}")

    def validate_selector(self, selector: str, html: str) -> ValidationResult:
        """Check that a CSS selector matches at least one element in the HTML."""
        if not selector or not selector.strip():
            return ValidationResult(False, "Empty selector")
        try:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(html, "lxml")
            matches = soup.select(selector)
            if matches:
                return ValidationResult(True, f"Matched {len(matches)} element(s)")
            return ValidationResult(False, "Selector matches 0 elements")
        except Exception as exc:
            return ValidationResult(False, f"Selector error: {exc}")

    def validate_fix(self, fix_type: str, snippet: str, html: str = "") -> ValidationResult:
        if fix_type == "selector_update" and html:
            return self.validate_selector(snippet, html)
        return self.validate_python(snippet)
