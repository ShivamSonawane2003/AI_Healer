"""Deterministic rule-based healing strategies."""

from __future__ import annotations

import logging
from typing import Any

from src.core.selectors.classifier import SelectorClassifier

logger = logging.getLogger(__name__)


class RuleHealer:
    """Generates healed selectors using deterministic rules."""

    def __init__(self) -> None:
        self.classifier = SelectorClassifier()

    def generate_candidates(self, old_selector: str, dom_context: Any = None) -> list[dict[str, Any]]:
        """
        Generate candidate patches based on simple heuristic rules.
        
        Args:
            old_selector: The broken selector.
            dom_context: Optional DOM context.
            
        Returns:
            List of patch candidates with confidence scores.
        """
        candidates = []
        sel_type = self.classifier.classify(old_selector)
        
        # 1. Rule: Relax nth-child constraints
        if ":nth-child" in old_selector or ":nth-of-type" in old_selector:
            import re
            relaxed = re.sub(r":nth-child\(\d+\)", "", old_selector)
            relaxed = re.sub(r":nth-of-type\(\d+\)", "", relaxed)
            if relaxed != old_selector and relaxed.strip():
                candidates.append({
                    "new_selector": relaxed,
                    "strategy": "rule_relax_nth",
                    "confidence": 0.5
                })
                
        # 2. Rule: Drop volatile layout classes
        if sel_type == "css" or sel_type == "class":
            parts = old_selector.split(".")
            if len(parts) > 2:
                # Keep tag and first class
                relaxed = parts[0] + "." + parts[1]
                if relaxed != old_selector and relaxed.strip() and relaxed != ".":
                    candidates.append({
                        "new_selector": relaxed,
                        "strategy": "rule_relax_classes",
                        "confidence": 0.4
                    })
                    
        # 3. Rule: If ID looks dynamic, fallback to nearby stable attributes if available in DOM context
        # (Requires DOM context to be truly effective)
        
        return candidates
