"""Healing tasks — plain Python functions, no Celery."""

from __future__ import annotations

import json
import logging
from uuid import UUID

logger = logging.getLogger("ai_healer.worker.healing")


def _emit_heal_result(run_id: str, result: dict) -> None:
    """Publish a healing result to Redis for polling clients."""
    from src.config import get_settings

    payload = json.dumps(result, default=str)
    try:
        import redis
        client = redis.Redis.from_url(get_settings().REDIS_URL, decode_responses=True)
        client.setex(f"heal_result:{run_id}", 3600, payload)
        client.publish(f"heal:{run_id}", payload)
    except Exception as exc:
        logger.warning("[TASK] Redis emit failed for heal:%s: %s", run_id, exc)


def heal_selector_payload(
    run_id: str,
    broken_selector: str,
    page_html: str,
    test_name: str = "",
) -> dict:
    """Heal a raw selector failure payload and emit the result to Redis."""
    try:
        from bs4 import BeautifulSoup
        from src.core.processing.normalizer import Normalizer
        from src.core.healing.candidate_ranker import CandidateRanker

        normalized_html = Normalizer().normalize_with_ml(page_html, file_type="html")
        soup = BeautifulSoup(normalized_html, "lxml")
        candidates: list[dict] = []
        for tag in soup.find_all(True):
            for attr in ("data-testid", "data-test", "data-cy", "aria-label", "name", "role"):
                value = tag.get(attr)
                if value:
                    candidates.append({
                        "new_selector": f'{tag.name}[{attr}="{value}"]',
                        "strategy": "payload_dom",
                        "confidence": 0.7,
                        "reasoning": f"Stable {attr} attribute found in failed page",
                    })
        ranked = CandidateRanker().rank(candidates, normalized_html)
        best = ranked[0] if ranked else {}
        result = {
            "run_id": run_id,
            "status": "success" if best else "failed",
            "test_name": test_name,
            "broken_selector": broken_selector,
            "healed_selector": best.get("new_selector"),
            "confidence": best.get("final_score", 0.0),
            "candidates": ranked[:5],
        }
        _emit_heal_result(run_id, result)
        return result
    except Exception as exc:
        result = {
            "run_id": run_id,
            "status": "failed",
            "test_name": test_name,
            "broken_selector": broken_selector,
            "healed_selector": None,
            "confidence": 0.0,
            "error": str(exc),
        }
        _emit_heal_result(run_id, result)
        return result


async def heal_selector(
    selector_id: str,
    snapshot_id: str | None = None,
    job_id: str = "auto",
) -> dict:
    """Run the full healing pipeline for a single broken selector."""
    logger.info("[TASK] Healing selector: %s, snapshot: %s", selector_id, snapshot_id)

    try:
        selector_uuid = UUID(selector_id)
        job_uuid = UUID(job_id) if job_id != "auto" else UUID(int=0)

        from src.db.database import get_sync_session
        from src.db.repositories.selector_repo import SelectorRepository
        from src.db.repositories.snapshot_repo import SnapshotRepository
        from src.core.healing.healer import HealerOrchestrator

        async with get_sync_session() as session:
            sel_repo = SelectorRepository(session)
            snap_repo = SnapshotRepository(session)

            selector = await sel_repo.get(selector_uuid)
            if not selector:
                raise ValueError(f"Selector {selector_id} not found")

            new_html = ""
            if snapshot_id and snapshot_id != "auto":
                snap = await snap_repo.get(UUID(snapshot_id))
                if snap:
                    new_html = snap.raw_html or ""

            if not new_html:
                snaps = await snap_repo.list_by_url(selector.target_url_pattern or "")
                if snaps:
                    new_html = snaps[0].raw_html or ""

            if not new_html:
                new_html = "<html><body></body></html>"

            old_html_context = _extract_dom_context(new_html, selector.original_selector)

            orchestrator = HealerOrchestrator(session)
            result = await orchestrator.heal_selector(
                selector_id=selector_uuid,
                job_id=job_uuid,
                old_selector=selector.original_selector,
                broken_html=old_html_context,
                new_html=new_html,
            )

            if result:
                await sel_repo.update(selector_uuid, status="healed")
                await session.commit()
                heal_result = {
                    "status": "success",
                    "selector_id": selector_id,
                    "original_selector": selector.original_selector,
                    "new_selector": result["new_selector"],
                    "confidence": result["confidence"],
                    "strategy": result["strategy"],
                    "patch_id": str(result.get("patch_id", "")),
                }
            else:
                await sel_repo.update(selector_uuid, status="heal_failed")
                await session.commit()
                heal_result = {
                    "status": "failed",
                    "selector_id": selector_id,
                    "original_selector": selector.original_selector,
                    "reason": "No confident candidate found",
                }

        _emit_heal_result(job_id if job_id != "auto" else selector_id, heal_result)
        return heal_result

    except Exception as exc:
        logger.error("[TASK] Failed to heal selector %s: %s", selector_id, exc)
        raise


async def apply_patch(patch_id: str, file_path: str) -> dict:
    """Apply a proposed patch to a source file on disk."""
    logger.info("[TASK] Applying patch: %s to %s", patch_id, file_path)

    from pathlib import Path
    from src.db.database import get_sync_session
    from src.db.repositories.patch_repo import PatchRepository
    from src.core.patching.applier import PatchApplier

    async with get_sync_session() as session:
        repo = PatchRepository(session)
        patch = await repo.get(UUID(patch_id))
        if not patch:
            raise ValueError(f"Patch {patch_id} not found")

        applier = PatchApplier()
        result = applier.apply_patch_to_file(patch, Path(file_path))

        if result["success"]:
            await repo.update(UUID(patch_id), status="applied")
            await session.commit()

    return {
        "status": "success" if result.get("success") else "failed",
        "patch_id": patch_id,
        "file_path": file_path,
        "applied": result.get("success", False),
        "diff": result.get("diff", ""),
    }


def _extract_dom_context(html: str, selector: str, context_chars: int = 2000) -> str:
    """Extract a relevant context snippet of HTML around the element."""
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "lxml")

        try:
            el = soup.select_one(selector)
            if el:
                parent = el.parent.parent if el.parent and el.parent.parent else el.parent or el
                return str(parent)[:context_chars]
        except Exception as exc:
            logger.debug("[TASK] CSS context lookup failed for %s: %s", selector, exc)

        body = soup.find("body")
        if body:
            return str(body)[:context_chars]

        return html[:context_chars]
    except Exception:
        return html[:context_chars]
