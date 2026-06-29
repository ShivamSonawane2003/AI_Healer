"""
Ingestion Service — runs URL/HTML ingestion as async FastAPI background tasks.

This module is the single source of truth for the full ingestion pipeline:
  1. Update job status → running
  2. Crawl URL (Playwright) or accept raw HTML
  3. Normalize HTML  
  4. Chunk DOM
  5. Save Snapshot to DB  
  6. Update job status → success / failed
  7. (Optional) Auto-dispatch analysis

Designed to run inside FastAPI BackgroundTasks so it never blocks the HTTP
response and always completes — no Redis/Celery required.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid as _uuid
from typing import Any

logger = logging.getLogger("ai_healer.worker.ingestion")


# ---------------------------------------------------------------------------
# DB helpers (async — safe for FastAPI background tasks)
# ---------------------------------------------------------------------------

async def _update_job(job_id: str, **fields: Any) -> None:
    """Update a Job row in the database."""
    from src.db.database import async_session_maker
    from src.db.repositories.job_repo import JobRepository
    async with async_session_maker() as session:
        repo = JobRepository(session)
        await repo.update(_uuid.UUID(job_id), **fields)
    logger.debug(f"[ingestion] job {job_id[:8]} updated: {fields}")


async def _save_snapshot(
    url: str,
    html_content: str,
    source_type: str = "url",
    metadata: dict | None = None,
) -> str:
    """Persist (or deduplicate) a Snapshot and return its string ID."""
    from src.db.database import async_session_maker
    from src.db.models import Snapshot
    from src.db.repositories.snapshot_repo import SnapshotRepository

    dom_hash = hashlib.sha256(html_content.encode(errors="replace")).hexdigest()

    async with async_session_maker() as session:
        repo = SnapshotRepository(session)

        existing = await repo.get_by_hash(url, dom_hash)
        if existing:
            logger.info(
                f"[ingestion] Snapshot already exists for {url} "
                f"(hash {dom_hash[:12]}…) — reusing {existing.id}"
            )
            return str(existing.id)

        snap = Snapshot(
            id=_uuid.uuid4(),
            url=url,
            source_type=source_type,
            dom_hash=dom_hash,
            raw_html=html_content,
            raw_html_path="",
            metadata_json=metadata or {},
        )
        snap = await repo.create(snap)
        logger.info(
            f"[ingestion] Saved snapshot {snap.id} for {url} "
            f"({len(html_content):,} chars)"
        )
        return str(snap.id)


async def _extract_and_save_selectors(snapshot_id: str, html: str, url: str) -> int:
    """Extract CSS selectors from HTML and upsert them into the selectors table."""
    from src.core.selectors.extractor import extract_selectors
    from src.db.database import async_session_maker
    from src.db.models import Selector
    from src.db.repositories.selector_repo import SelectorRepository
    import uuid as _uuid3

    extracted = extract_selectors(html, url=url)
    if not extracted:
        return 0

    async with async_session_maker() as session:
        repo = SelectorRepository(session)
        saved = 0
        for item in extracted:
            existing = await repo.get_by_selector(item["original_selector"])
            if existing:
                continue
            sel = Selector(
                id=_uuid3.uuid4(),
                name=item["name"],
                original_selector=item["original_selector"],
                selector_type=item["selector_type"],
                framework=item["framework"],
                target_url_pattern=item["target_url_pattern"],
                status="unknown",
            )
            session.add(sel)
            saved += 1
        await session.commit()
    logger.info(f"[ingestion] Saved {saved} new selectors from {url}")
    return saved


async def _save_chunks(snapshot_id: str, chunks: list) -> None:
    """Persist chunker output to the DB chunks table (skips if already saved)."""
    if not chunks:
        return
    from src.db.database import async_session_maker
    from src.db.models import Chunk
    from src.db.repositories.chunk_repo import ChunkRepository
    import uuid as _uuid2

    async with async_session_maker() as session:
        repo = ChunkRepository(session)
        existing = await repo.get_by_snapshot(_uuid2.UUID(snapshot_id))
        if existing:
            logger.info(f"[ingestion] Chunks already exist for snapshot {snapshot_id} — skipping")
            return

        orm_chunks = [
            Chunk(
                id=_uuid2.uuid4(),
                snapshot_id=_uuid2.UUID(snapshot_id),
                chunk_index=idx,
                text_content=c.text_content or "",
                html_content=c.html_content or "",
                tokens=c.tokens or 0,
                node_type=getattr(c, "tag_type", None) or getattr(c, "semantic_label", None) or "block",
            )
            for idx, c in enumerate(chunks)
        ]
        await repo.bulk_create(orm_chunks)
    logger.info(f"[ingestion] Saved {len(orm_chunks)} chunks for snapshot {snapshot_id}")


# ---------------------------------------------------------------------------
# Core ingestion pipelines
# ---------------------------------------------------------------------------

async def run_ingest_url(
    job_id: str,
    url: str,
    wait_for_selector: str | None = None,
    js_to_execute: str | None = None,
    capture_screenshot: bool = False,
    username: str | None = None,
    password: str | None = None,
    username_selector: str | None = None,
    password_selector: str | None = None,
    submit_selector: str | None = None,
    post_login_selector: str | None = None,
    select_role: str | None = None,
    select_system: str | None = None,
) -> None:
    """
    Full URL ingestion pipeline (async, runs inside FastAPI BackgroundTasks).

    Steps:
      1. Mark job running
      2. Crawl with Playwright
      3. Normalize HTML
      4. Chunk DOM
      5. Persist Snapshot
      6. Auto-trigger analysis
      7. Mark job success / failed
    """
    logger.info(f"[ingestion] START ingest_url job={job_id[:8]} url={url}")
    await _update_job(job_id, status="running")

    try:
        # ── 1. Crawl ───────────────────────────────────────────────────────
        from src.core.ingestion.crawler import Crawler

        async def _on_progress(step: str, message: str, percent: int) -> None:
            """Push live crawler progress into the job's result_json."""
            await _update_job(job_id, result_json={
                "progress": {"step": step, "message": message, "percent": percent}
            })

        crawler = Crawler()
        data = await crawler.crawl(
            url,
            wait_for_selector=wait_for_selector,
            js_to_execute=js_to_execute,
            capture_screenshot=capture_screenshot,
            username=username,
            password=password,
            username_selector=username_selector,
            password_selector=password_selector,
            submit_selector=submit_selector,
            post_login_selector=post_login_selector,
            select_role=select_role,
            select_system=select_system,
            on_progress=_on_progress,
        )
        html_content: str = data.get("html", "")
        metadata: dict = {
            "title": data.get("title", ""),
            "screenshot_base64": data.get("screenshot_base64"),
            "authenticated": bool(username and password),
            "final_url": data.get("url", url),
        }
        logger.info(
            f"[ingestion] Crawled {url} → {len(html_content):,} chars "
            f"title='{metadata.get('title', '')}'"
        )

        # ── 2. Normalize ───────────────────────────────────────────────────
        await _update_job(job_id, result_json={
            "progress": {"step": "normalize", "message": "Normalizing HTML…", "percent": 102}
        })
        from src.core.processing.normalizer import Normalizer
        normalizer = Normalizer()
        normalized = normalizer.normalize_with_ml(html_content, file_type="html")
        logger.info(
            f"[ingestion] Normalized: {len(html_content):,} → {len(normalized):,} chars"
        )

        # ── 3. Chunk ───────────────────────────────────────────────────────
        await _update_job(job_id, result_json={
            "progress": {"step": "chunk", "message": "Chunking DOM into semantic segments…", "percent": 110}
        })
        from src.core.chunking.hybrid_chunker import HybridChunker
        chunker = HybridChunker()
        chunks = chunker.chunk(normalized, {"source_type": "url", "url": url})
        logger.info(f"[ingestion] Chunked into {len(chunks)} chunks")

        # ── 4. Persist Snapshot + Chunks ──────────────────────────────────
        await _update_job(job_id, result_json={
            "progress": {"step": "save_snapshot", "message": f"Saving snapshot ({len(chunks)} chunks)…", "percent": 118}
        })
        final_url = metadata.get("final_url", url)
        snapshot_id = await _save_snapshot(url, normalized, source_type="url", metadata=metadata)
        await _save_chunks(snapshot_id, chunks)

        # ── 5. Extract + save selectors from crawled HTML ─────────────────
        await _update_job(job_id, result_json={
            "progress": {"step": "extract_selectors", "message": "Extracting UI selectors from DOM…", "percent": 122}
        })
        selector_count = await _extract_and_save_selectors(snapshot_id, html_content, final_url)

        # ── 6. Auto-dispatch analysis (best-effort) ────────────────────────
        await _update_job(job_id, result_json={
            "progress": {"step": "analysis", "message": "Running selector analysis…", "percent": 125}
        })
        await _maybe_run_analysis(snapshot_id)

        result = {
            "status": "success",
            "url": url,
            "snapshot_id": snapshot_id,
            "chunk_count": len(chunks),
            "selector_count": selector_count,
        }
        await _update_job(job_id, status="success", result_json=result, error_message=None)
        logger.info(
            f"[ingestion] DONE ingest_url job={job_id[:8]} "
            f"snapshot={snapshot_id} chunks={len(chunks)}"
        )

    except Exception as exc:
        logger.error(
            f"[ingestion] FAILED ingest_url job={job_id[:8]} url={url}: {exc}",
            exc_info=True,
        )
        await _update_job(job_id, status="failed", error_message=str(exc))


async def run_ingest_html(
    job_id: str,
    html_content: str,
    url: str = "manual",
    metadata: dict | None = None,
) -> None:
    """Raw HTML ingestion pipeline — no browser required."""
    logger.info(f"[ingestion] START ingest_html job={job_id[:8]} url={url}")
    await _update_job(job_id, status="running")

    try:
        from src.core.processing.normalizer import Normalizer
        from src.core.chunking.hybrid_chunker import HybridChunker

        normalized = Normalizer().normalize_with_ml(html_content, file_type="html")
        chunks = HybridChunker().chunk(
            normalized, {"source_type": "raw", "url": url, **(metadata or {})}
        )

        snapshot_id = await _save_snapshot(
            url, normalized, source_type="raw", metadata=metadata
        )
        await _maybe_run_analysis(snapshot_id)

        result = {
            "status": "success",
            "snapshot_id": snapshot_id,
            "chunk_count": len(chunks),
        }
        await _update_job(job_id, status="success", result_json=result, error_message=None)
        logger.info(f"[ingestion] DONE ingest_html job={job_id[:8]} snapshot={snapshot_id}")

    except Exception as exc:
        logger.error(
            f"[ingestion] FAILED ingest_html job={job_id[:8]}: {exc}", exc_info=True
        )
        await _update_job(job_id, status="failed", error_message=str(exc))


# ---------------------------------------------------------------------------
# Auto-analysis trigger
# ---------------------------------------------------------------------------

async def _maybe_run_analysis(snapshot_id: str) -> None:
    """Kick off analysis after ingestion. Runs inline (no Celery needed)."""
    try:
        from src.services.analysis_service import run_analysis
        logger.info(f"[ingestion] Auto-triggering analysis for snapshot {snapshot_id}")
        await run_analysis(snapshot_id)
    except Exception as exc:
        logger.warning(
            f"[ingestion] Could not auto-run analysis for {snapshot_id}: {exc}"
        )
