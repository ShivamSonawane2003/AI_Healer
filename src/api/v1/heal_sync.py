"""
/heal/sync — Synchronous self-healing endpoint.

This is the PRIMARY product delivery endpoint.

Flow:
  1. Accept the latest HTML + list of broken selectors
  2. Normalize + preprocess the DOM
  3. Test every selector against the DOM (detect broken ones)
  4. For each broken selector: Rule → ML → LLM healing
  5. Validate the winning candidate against the DOM
  6. (Optional) Write healed selectors back into the source file
  7. Return a complete healing report immediately

No async jobs — everything runs synchronously within the request.
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.schemas.heal_sync import (
    HealedSelector,
    SyncHealRequest,
    SyncHealResponse,
)
from src.dependencies import get_db

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/sync",
    response_model=SyncHealResponse,
    status_code=status.HTTP_200_OK,
    summary="Self-Heal Broken Selectors (Synchronous)",
    description=(
        "Submit the latest page HTML and a list of broken selectors. "
        "The engine preprocesses the DOM, analyzes differences, and returns "
        "healed stable selectors immediately — no async job needed."
    ),
)
async def heal_selectors_sync(
    request: SyncHealRequest,
    db: AsyncSession = Depends(get_db),
) -> SyncHealResponse:
    """
    Core self-healing pipeline (synchronous):

    1. Normalize the incoming HTML
    2. Test each selector → detect which are actually broken
    3. For each broken selector run: Rule-based → ML → LLM healing
    4. Rank and validate the winning candidate against the DOM
    5. Optionally patch the source file on disk
    6. Return full healing report
    """
    from src.core.processing.normalizer import Normalizer
    from src.core.selectors.matcher import SelectorMatcher
    from src.core.healing.rule_healer import RuleHealer
    from src.core.healing.llm_healer import LLMHealer
    from src.core.healing.candidate_ranker import CandidateRanker
    from src.core.healing.strategy_selector import StrategySelector

    # ── 1. Preprocess HTML ──────────────────────────────────────────────────
    normalizer = Normalizer()
    normalized_html = normalizer.normalize_with_ml(request.html, file_type="html")
    logger.info(
        f"[HealSync] Processing {len(request.selectors)} selectors "
        f"for URL: {request.url} | HTML: {len(normalized_html)} chars"
    )

    # ── 2. Initialize engines ───────────────────────────────────────────────
    matcher = SelectorMatcher()
    rule_healer = RuleHealer()
    llm_healer = LLMHealer()
    ranker = CandidateRanker()
    strategy_selector = StrategySelector()

    results: list[HealedSelector] = []

    # ── 3. Process each selector ────────────────────────────────────────────
    for sel_req in request.selectors:
        selector_val = sel_req.selector

        # Step A: Test if selector is actually broken in this DOM
        match_result = matcher.test_selector(normalized_html, selector_val)
        is_broken = match_result["is_broken"]

        if not is_broken:
            # Still healthy — return as-is
            results.append(HealedSelector(
                original_selector=selector_val,
                new_selector=selector_val,
                confidence=1.0,
                strategy="no_healing_needed",
                selector_type=sel_req.selector_type,
                is_broken=False,
                was_healed=False,
                reasoning="Selector still matches the DOM",
            ))
            continue

        logger.info(f"[HealSync] BROKEN: {selector_val}")

        # Step B: Extract context for LLM
        dom_context = _extract_context(normalized_html, selector_val)

        # Step C: Determine strategies to apply
        strategies = strategy_selector.determine_strategy(selector_val, {})
        candidates: list[dict] = []

        # Step D: Rule-based healing (fast, free)
        if "rule" in strategies:
            rule_cands = rule_healer.generate_candidates(selector_val, dom_context)
            candidates.extend(rule_cands)
            logger.debug(f"[HealSync] Rule candidates: {len(rule_cands)}")

        # Step E: LLM healing (semantic understanding)
        if "llm" in strategies or not candidates:
            try:
                llm_cands = await llm_healer.generate_candidates_async(
                    old_selector=selector_val,
                    broken_html_context=dom_context[:1500],
                    new_html_context=normalized_html[:3000],
                )
                candidates.extend(llm_cands)
                logger.debug(f"[HealSync] LLM candidates: {len(llm_cands)}")
            except Exception as e:
                logger.warning(f"[HealSync] LLM healing failed for {selector_val}: {e}")

        # Step F: Rank + validate candidates
        if candidates:
            ranked = ranker.rank(candidates, normalized_html)

            if ranked:
                best = ranked[0]
                # Validate the winner actually matches the DOM
                validation = matcher.test_selector(normalized_html, best["new_selector"])

                results.append(HealedSelector(
                    original_selector=selector_val,
                    new_selector=best["new_selector"],
                    confidence=best.get("final_score", best.get("confidence", 0.5)),
                    strategy=best.get("strategy", "unknown"),
                    selector_type=sel_req.selector_type,
                    is_broken=True,
                    was_healed=not validation["is_broken"],
                    reasoning=best.get("reasoning", ""),
                ))
                logger.info(
                    f"[HealSync] HEALED: {selector_val} → {best['new_selector']} "
                    f"(confidence: {best.get('final_score', 0):.2f})"
                )
                continue

        # No candidates found
        results.append(HealedSelector(
            original_selector=selector_val,
            new_selector=None,
            confidence=0.0,
            strategy="failed",
            selector_type=sel_req.selector_type,
            is_broken=True,
            was_healed=False,
            reasoning="No viable candidate generated by any healing strategy",
        ))
        logger.warning(f"[HealSync] HEAL FAILED: {selector_val}")

    # ── 4. Optional: Apply healed selectors back to source file ────────────
    file_patch_applied = False
    file_patch_diff = ""

    if request.apply_to_file:
        diff_parts: list[str] = []
        file_path = Path(request.apply_to_file)

        if not file_path.exists():
            logger.warning(f"[HealSync] Target file not found: {file_path}")
        else:
            from src.core.patching.applier import PatchApplier
            from src.db.models import Patch as PatchModel

            applier = PatchApplier()
            for result in results:
                if result.was_healed and result.new_selector:
                    # Build a minimal Patch object for the applier
                    mock_patch = PatchModel()
                    mock_patch.old_value = result.original_selector
                    mock_patch.new_value = result.new_selector

                    patch_result = applier.apply_patch_to_file(mock_patch, file_path)
                    if patch_result.get("success"):
                        diff_parts.append(patch_result.get("diff", ""))
                        file_patch_applied = True

            file_patch_diff = "\n".join(diff_parts)
            if file_patch_applied:
                logger.info(f"[HealSync] Patches applied to {file_path}")

    # ── 5. Build response ───────────────────────────────────────────────────
    healed_count = sum(1 for r in results if r.was_healed)
    failed_count = sum(1 for r in results if r.is_broken and not r.was_healed)

    return SyncHealResponse(
        url=request.url,
        selectors_analyzed=len(results),
        selectors_healed=healed_count,
        selectors_failed=failed_count,
        results=results,
        file_patch_applied=file_patch_applied,
        file_patch_diff=file_patch_diff,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _extract_context(html: str, selector: str, max_chars: int = 2000) -> str:
    """Extract relevant DOM context around a selector's expected location."""
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "lxml")

        try:
            el = soup.select_one(selector)
            if el:
                # Go 2 levels up for context
                ctx = el
                for _ in range(2):
                    if ctx.parent and ctx.parent.name not in ("[document]", None):
                        ctx = ctx.parent
                return str(ctx)[:max_chars]
        except Exception as exc:
            logger.debug("[HealSync] Context selector lookup failed for %s: %s", selector, exc)

        # Fallback: return first max_chars of body
        body = soup.find("body")
        return str(body)[:max_chars] if body else html[:max_chars]

    except Exception:
        return html[:max_chars]
