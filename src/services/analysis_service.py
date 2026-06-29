"""
Analysis Service — runs DOM analysis as an async function.

Can be called directly from ingestion (auto-trigger) or from an API endpoint.
No Celery/Redis required.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("ai_healer.worker.analysis")


async def run_analysis(snapshot_id: str) -> dict[str, Any]:
    """
    Analyse all active selectors against a stored snapshot.

    Steps:
      1. Load snapshot HTML from DB
      2. Test every active Selector with SelectorMatcher
      3. Update each Selector's status (healthy / broken)
      4. Return summary dict
    """
    logger.info(f"[analysis] START run_analysis snapshot={snapshot_id}")

    from src.db.database import async_session_maker
    from src.db.repositories.snapshot_repo import SnapshotRepository
    from src.db.repositories.selector_repo import SelectorRepository
    from src.core.selectors.matcher import SelectorMatcher
    import uuid

    async with async_session_maker() as session:
        snap_repo = SnapshotRepository(session)
        sel_repo  = SelectorRepository(session)
        matcher   = SelectorMatcher()

        snapshot = await snap_repo.get(uuid.UUID(snapshot_id))
        if not snapshot:
            logger.warning(f"[analysis] Snapshot {snapshot_id} not found — skipping")
            return {"status": "skipped", "reason": "snapshot_not_found"}

        html = snapshot.raw_html or ""
        if not html:
            logger.warning(f"[analysis] Snapshot {snapshot_id} has no HTML — skipping")
            return {"status": "skipped", "reason": "no_html"}

        selectors = await sel_repo.get_active()
        broken:  list[str] = []
        healthy: list[str] = []

        for sel in selectors:
            sel_value = sel.original_selector or sel.name
            if not sel_value:
                continue

            result = matcher.test_selector(html, sel_value)
            if result["is_broken"]:
                broken.append(str(sel.id))
                await sel_repo.update(sel.id, status="broken")
                logger.info(f"[analysis] BROKEN selector: {sel_value}")
            else:
                healthy.append(str(sel.id))
                await sel_repo.update(sel.id, status="healthy")
                logger.debug(f"[analysis] OK selector: {sel_value}")

        await session.commit()

    summary = {
        "status": "success",
        "snapshot_id": snapshot_id,
        "selectors_analyzed": len(broken) + len(healthy),
        "broken_count": len(broken),
        "healthy_count": len(healthy),
        "broken_selector_ids": broken,
    }
    logger.info(
        f"[analysis] DONE snapshot={snapshot_id} "
        f"analyzed={len(broken)+len(healthy)} broken={len(broken)} healthy={len(healthy)}"
    )
    return summary
