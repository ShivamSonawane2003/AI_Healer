"""Analyzes selectors and scores them for stability."""

from __future__ import annotations

import logging
from typing import Any

from src.core.selectors.classifier import SelectorClassifier

logger = logging.getLogger(__name__)


class SelectorAnalyzer:
    """Computes basic features and heuristic stability scores for a selector."""

    def __init__(self) -> None:
        self.classifier = SelectorClassifier()

    def analyze(self, selector: str, dom_context: Any = None) -> dict[str, Any]:
        """
        Analyze a selector and extract structural features.
        If ML layer is available, those models will process these features.
        
        Args:
            selector: The CSS/XPath selector string.
            dom_context: Optional DOM node/tree for context features.
            
        Returns:
            Dictionary of features.
        """
        sel_type = self.classifier.classify(selector)
        
        # Extract heuristic features
        features = {
            "selector_length": len(selector),
            "num_classes": selector.count("."),
            "num_ids": selector.count("#"),
            "num_attributes": selector.count("["),
            "num_pseudo_selectors": selector.count(":"),
            "num_combinators": selector.count(" ") + selector.count(">") + selector.count("+") + selector.count("~"),
            "has_nth_child": ":nth-child" in selector,
            "has_nth_of_type": ":nth-of-type" in selector,
            "uses_data_testid": "data-test" in selector,
            "selector_type": sel_type,
        }
        
        # Calculate heuristic stability score (0.0 to 1.0)
        # 1.0 = rock solid (e.g. data-testid)
        # 0.0 = very fragile (e.g. long nth-child chain)
        
        score = 0.5 # default
        
        if sel_type == "data-testid":
            score = 0.95
        elif sel_type == "id":
            # IDs are good unless they look auto-generated
            import re
            if re.search(r"\d{4,}|[a-f0-9]{8,}", selector):
                score = 0.3 # Looks dynamic
            else:
                score = 0.85
        elif sel_type == "xpath":
            if selector.startswith("/html/body") or features["num_attributes"] > 3:
                score = 0.1 # Absolute or very complex XPath
            else:
                score = 0.4
        elif sel_type == "class":
            if features["num_classes"] > 3:
                score = 0.3
            else:
                score = 0.6
                
        # Penalties
        if features["has_nth_child"] or features["has_nth_of_type"]:
            score -= 0.3
            
        if features["num_combinators"] > 3:
            score -= 0.2
            
        features["heuristic_stability_score"] = max(0.0, min(1.0, score))
        
        return features
