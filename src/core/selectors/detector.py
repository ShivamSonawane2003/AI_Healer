"""Detects and extracts selectors from codebase."""

from __future__ import annotations

import logging
from typing import Any

import tree_sitter

from src.core.processing.ast_parser import ASTParser

logger = logging.getLogger(__name__)


class SelectorDetector:
    """Extracts UI locators (CSS/XPath) from source code."""

    def __init__(self) -> None:
        self.parser = ASTParser()

    def detect_playwright_locators(self, code: str, language: str = "tsx") -> list[dict[str, Any]]:
        """
        Detect page.locator(), page.click(), etc.
        Returns a list of detected selectors.
        """
        tree = self.parser.parse(code, language)
        if not tree:
            return []
            
        # Simplified tree-sitter query for `page.locator("...")`
        # This requires javascript/typescript grammars
        query_str = """
        (call_expression
            function: (member_expression
                property: (property_identifier) @method
                (#match? @method "^(locator|click|fill|waitForSelector)$")
            )
            arguments: (arguments (string (string_fragment) @selector))
        )
        """
        try:
            nodes = self.parser.query(tree, query_str, language)
            
            selectors = []
            for node in nodes:
                if node.type == "string_fragment":
                    # Older API mapping
                    selectors.append({
                        "value": node.text.decode("utf-8"),
                        "start": node.start_point,
                        "end": node.end_point,
                    })
            return selectors
        except Exception as e:
            logger.warning(f"Failed to query AST for locators: {e}")
            return []

    def detect_selenium_locators(self, code: str, language: str = "tsx") -> list[dict[str, Any]]:
        """Placeholder for Selenium By.CSS_SELECTOR / By.XPATH detection."""
        return []

    def detect_all(self, code: str, language: str = "tsx") -> list[dict[str, Any]]:
        """Detect all types of locators in the given code."""
        return self.detect_playwright_locators(code, language) + self.detect_selenium_locators(code, language)
