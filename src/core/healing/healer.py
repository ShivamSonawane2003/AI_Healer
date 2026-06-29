"""Main healing orchestrator."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.core.healing.candidate_ranker import CandidateRanker
from src.core.healing.llm_healer import LLMHealer
from src.core.healing.ml_healer import MLHealer
from src.core.healing.patch_generator import PatchGenerator
from src.core.healing.rule_healer import RuleHealer
from src.core.healing.strategy_selector import StrategySelector

logger = logging.getLogger(__name__)


class HealerOrchestrator:
    """Orchestrates the entire healing pipeline."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.settings = get_settings()
        self.strategy_selector = StrategySelector()
        self.rule_healer = RuleHealer()
        self.ml_healer = MLHealer()
        self.llm_healer = LLMHealer()
        self.ranker = CandidateRanker()
        self.patch_gen = PatchGenerator(session)

    async def heal_selector(
        self,
        selector_id: UUID,
        job_id: UUID,
        old_selector: str,
        broken_html: str,
        new_html: str
    ) -> dict[str, Any] | None:
        """
        End-to-end healing for a single broken selector.
        """
        logger.info(f"Starting healing for {old_selector}")
        
        # 1. Determine strategies
        strategies = self.strategy_selector.determine_strategy(old_selector, {})
        
        candidates = []
        
        # 2. Execute strategies
        if "rule" in strategies:
            candidates.extend(self.rule_healer.generate_candidates(old_selector))
            
        if "ml" in strategies:
            candidates.extend(self.ml_healer.generate_candidates(old_selector))
            
        if "llm" in strategies:
            llm_cands = await self.llm_healer.generate_candidates_async(
                old_selector, broken_html, new_html
            )
            candidates.extend(llm_cands)
            
        if not candidates:
            logger.warning(f"No candidates generated for {old_selector}")
            return None
            
        # 3. Rank candidates
        ranked = self.ranker.rank(candidates, new_html)
        
        if not ranked:
            logger.warning(f"All candidates for {old_selector} failed validation.")
            return None
            
        best = ranked[0]
        
        if best["final_score"] < self.settings.HEAL_CONFIDENCE_THRESHOLD:
            logger.warning(f"Best candidate for {old_selector} below threshold ({best['final_score']})")
            # Might still save it as 'proposed' but not auto-apply
            
        # 4. Generate Patch record
        patch = await self.patch_gen.create_patch(selector_id, job_id, old_selector, best)
        
        return {
            "patch_id": patch.id,
            "old_selector": old_selector,
            "new_selector": best["new_selector"],
            "confidence": best["final_score"],
            "strategy": best["strategy"]
        }
