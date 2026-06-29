"""Selects the best healing strategy."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


class StrategySelector:
    """Decides whether to use Rules, ML, or LLM for healing based on complexity."""

    def __init__(self) -> None:
        self.default_order = ["rule", "ml", "llm"]

    def determine_strategy(self, selector: str, breakage_features: dict) -> list[str]:
        """
        Returns a list of strategies to try, ordered by priority/cost.
        
        Args:
            selector: The broken selector.
            breakage_features: Context about why/how it broke.
            
        Returns:
            List of strings like ["rule", "ml", "llm"]
        """
        strategies = self.default_order.copy()
        if breakage_features.get("prefer_llm"):
            strategies = ["rule", "llm", "ml"]
        return strategies
