"""Ranks healing candidates."""

from __future__ import annotations

import logging
from typing import Any

from src.ml.ranker import SelectorRanker

logger = logging.getLogger(__name__)


class CandidateRanker:
    """Scores and ranks generated selector candidates."""

    def __init__(self) -> None:
        self.ranker = SelectorRanker()

    def rank(self, candidates: list[dict[str, Any]], dom_html: str) -> list[dict[str, Any]]:
        """
        Rank candidates based on stability, match count (ideally 1), and confidence.
        
        Args:
            candidates: List of generated candidates.
            dom_html: The current (new) HTML structure to validate against.
            
        Returns:
            Sorted list of candidates.
        """
        from src.core.selectors.matcher import SelectorMatcher
        matcher = SelectorMatcher()

        scored = []
        for cand in candidates:
            new_sel = cand.get("new_selector") or cand.get("selector")
            if not new_sel:
                continue
            match_res = matcher.test_selector(dom_html, new_sel)
            
            # If it doesn't match exactly 1 element, heavily penalize it
            # (Assuming we want unique selectors, which is usually the case)
            match_count = match_res["match_count"]
            
            if match_count == 0:
                continue
            enriched = dict(cand)
            enriched["new_selector"] = new_sel
            enriched["match_count"] = match_count
            scored.append(enriched)

        return self.ranker.rank(scored, dom_html)
