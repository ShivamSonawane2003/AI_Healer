"""Analysis tasks — plain async functions, no Celery."""

from __future__ import annotations

import logging
import uuid

logger = logging.getLogger("ai_healer.worker.analysis")


async def analyze_snapshot(snapshot_id: str) -> dict:
    """
    Full analysis of a snapshot:
      - Loads snapshot HTML from DB
      - Runs SelectorMatcher for every tracked active selector
      - Marks each as healthy / broken in the DB
    """
    logger.info("[TASK] analyze_snapshot: %s", snapshot_id)

    snapshot_uuid = uuid.UUID(snapshot_id)

    from src.db.database import async_session_maker
    from src.db.repositories.snapshot_repo import SnapshotRepository
    from src.db.repositories.selector_repo import SelectorRepository
    from src.core.selectors.matcher import SelectorMatcher

    async with async_session_maker() as session:
        snap_repo = SnapshotRepository(session)
        sel_repo = SelectorRepository(session)
        matcher = SelectorMatcher()

        snapshot = await snap_repo.get(snapshot_uuid)
        if not snapshot:
            raise ValueError(f"Snapshot {snapshot_id} not found")

        html_content = snapshot.raw_html or ""
        if not html_content:
            logger.warning("Snapshot %s has no HTML content — skipping.", snapshot_id)
            return {"status": "skipped", "reason": "no html", "snapshot_id": snapshot_id}

        selectors = await sel_repo.get_active()
        broken: list[str] = []
        healthy: list[str] = []

        for sel in selectors:
            sel_value = sel.original_selector or sel.name
            if not sel_value:
                continue
            result = matcher.test_selector(html_content, sel_value)
            if result["is_broken"]:
                broken.append(str(sel.id))
                await sel_repo.update(sel.id, status="broken")
            else:
                healthy.append(str(sel.id))
                await sel_repo.update(sel.id, status="healthy")

        await session.commit()

    return {
        "status": "success",
        "snapshot_id": snapshot_id,
        "selectors_analyzed": len(broken) + len(healthy),
        "broken_count": len(broken),
        "healthy_count": len(healthy),
        "broken_selector_ids": broken,
    }


async def detect_broken_selectors(snapshot_id: str) -> dict:
    """Alias for analyze_snapshot."""
    return await analyze_snapshot(snapshot_id)
