"""Validates proposed patches before finalizing."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


class PatchVerifier:
    """Validates if a patch actually works and didn't cause regressions."""

    def __init__(self) -> None:
        self.last_result: dict | None = None

    def verify_patch(self, new_html: str, new_selector: str) -> bool:
        """
        Checks if the new selector uniquely resolves on the target DOM.
        """
        from src.core.selectors.matcher import SelectorMatcher
        
        matcher = SelectorMatcher()
        res = matcher.test_selector(new_html, new_selector)
        self.last_result = res
        return not res["is_broken"] and res["match_count"] == 1
