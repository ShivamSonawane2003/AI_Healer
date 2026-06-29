"""Matches selectors against DOM Snapshots."""

from __future__ import annotations

import logging
from typing import Any

from bs4 import Tag

from src.core.processing.html_parser import HTMLParser

logger = logging.getLogger(__name__)


class SelectorMatcher:
    """Matches CSS/XPath selectors against DOM trees to check if they are broken."""

    def __init__(self) -> None:
        self.parser = HTMLParser()

    def test_selector(self, html_content: str, selector: str) -> dict[str, Any]:
        """
        Test if a selector matches elements in the HTML.
        
        Args:
            html_content: The DOM HTML string.
            selector: The CSS selector (XPath partially supported via fallback).
            
        Returns:
            Match results containing count and matched node info.
        """
        soup = self.parser.parse(html_content)
        
        # bs4 natively supports CSS. XPath requires lxml tree.
        # HTMLParser abstracts this.
        elements = self.parser.find_by_selector(soup, selector)
        
        is_broken = len(elements) == 0
        
        matched_info = []
        if not is_broken:
            for el in elements[:3]: # Store up to 3 matches
                if isinstance(el, Tag):
                    matched_info.append({
                        "tag": el.name,
                        "text": self.parser.extract_text(el)[:100],
                        "dom_path": self.parser.get_dom_path(el)
                    })
                    
        return {
            "selector": selector,
            "is_broken": is_broken,
            "match_count": len(elements),
            "matched_elements": matched_info
        }
