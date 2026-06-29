"""Classifies the type of a given selector."""

from __future__ import annotations

import re


class SelectorClassifier:
    """Classifies selector strings into categories (CSS, XPath, ID, Data-*)."""

    def __init__(self) -> None:
        self.xpath_regex = re.compile(r"^\.?//|^\(")
        self.id_regex = re.compile(r"^#[a-zA-Z0-9_-]+$")
        self.class_regex = re.compile(r"^\.[a-zA-Z0-9_-]+$")
        self.data_test_regex = re.compile(r"\[data-test(?:id)?=.*?\]")

    def classify(self, selector: str) -> str:
        """
        Determine the type of selector.
        
        Returns:
            'xpath', 'id', 'class', 'data-testid', 'css', or 'unknown'
        """
        selector = selector.strip()
        
        if self.xpath_regex.match(selector):
            return "xpath"
            
        if self.id_regex.match(selector):
            return "id"
            
        if self.class_regex.match(selector):
            return "class"
            
        if self.data_test_regex.search(selector):
            if selector.startswith("[data-test"):
                return "data-testid"
            return "css_with_data"
            
        # By default, assume standard CSS
        return "css"
