"""
POST /api/v1/compare/selectors

External user submits two HTML snapshots (previous working + current state)
plus an optional list of selectors. Returns which selectors broke, why, and
AI-suggested replacement selectors.

Every compare run is persisted to the database:
  - Snapshot records for both HTML pages
  - Selector records (upserted by selector string)
  - SelectorState records (one per selector per run, health + features)
  - Patch records for broken selectors that have AI-suggested fixes
  - Job record tracking the full compare run
"""

from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.schemas.compare import (
    BrokenElementDetail,
    BrokenSelectorResult,
    CompareRequest,
    CompareResponse,
    HtmlCompareRequest,
    HtmlCompareResponse,
)
from src.dependencies import get_db

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/selectors",
    response_model=CompareResponse,
    status_code=status.HTTP_200_OK,
    summary="Compare Two HTML Snapshots — Find Broken Selectors",
    description=(
        "Submit previous (working) HTML and current HTML. "
        "The engine diffs the DOM, tests each provided selector against the current page, "
        "auto-discovers important elements that broke, and uses AI to explain what changed "
        "and suggest replacement selectors. Results are persisted to the database. "
        "Returns synchronously."
    ),
)
async def compare_selectors(
    request: CompareRequest,
    db: AsyncSession = Depends(get_db),
) -> CompareResponse:
    """
    HTML comparison + broken selector detection pipeline:

    1. Normalize both HTMLs (ML-enhanced noise removal)
    2. Test each explicit selector against current HTML
    3. Auto-discover important elements from previous_html and check them
    4. Find closest matching elements in current HTML for broken selectors
    5. LLM reads BOTH full HTML structures independently — suggests fixes + test diagnostics
    6. Persist: Snapshots, Selectors, SelectorStates, Patches, Job
    7. Return structured report
    """
    if len(request.previous_html.strip()) < 50:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="previous_html is too short to be a valid HTML document",
        )
    if len(request.current_html.strip()) < 50:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="current_html is too short to be a valid HTML document",
        )

    logger.info(
        "[Compare] URL=%s selectors=%d auto_discover=%s prev=%d chars curr=%d chars",
        request.url,
        len(request.selectors),
        request.auto_discover,
        len(request.previous_html),
        len(request.current_html),
    )

    from src.services.compare_service import compare_and_find_broken

    selector_dicts = [
        {
            "name": s.name,
            "selector": s.selector,
            "selector_type": s.selector_type,
        }
        for s in request.selectors
    ]

    try:
        service_result = await compare_and_find_broken(
            previous_html=request.previous_html,
            current_html=request.current_html,
            selectors=selector_dicts,
            url=request.url,
            framework=request.framework,
            auto_discover=request.auto_discover,
        )
    except Exception as exc:
        logger.exception("[Compare] Service error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Comparison failed: {exc}",
        )

    raw_results = service_result["results"]

    # Convert dicts → schema objects
    results: list[BrokenSelectorResult] = [
        BrokenSelectorResult(
            selector_name=r.get("name"),
            original_selector=r["original_selector"],
            is_broken=r["is_broken"],
            breakage_cause=r["reason"],
            root_cause=r.get("root_cause"),
            suggested_selector=r.get("suggested_selector"),
            confidence=r.get("confidence", 0.0),
            previous_element_html=r.get("previous_element_html"),
            current_best_match_html=r.get("current_best_match_html"),
            previous_working_code=r.get("previous_working_code"),
            current_broken_code=r.get("current_broken_code"),
            suggested_code=r.get("suggested_code"),
            source=r.get("source", "explicit"),
            test_diagnostic=r.get("test_diagnostic"),
            evidence=r.get("evidence"),
        )
        for r in raw_results
    ]

    broken_count  = sum(1 for r in results if r.is_broken)
    healthy_count = len(results) - broken_count

    logger.info(
        "[Compare] Done — total=%d broken=%d healthy=%d",
        len(results), broken_count, healthy_count,
    )

    # ── Persist to database ───────────────────────────────────────────────────
    compare_id: Optional[str] = None
    try:
        compare_id = await _persist_compare_result(
            db=db,
            url=request.url or "unknown",
            framework=request.framework,
            previous_html=request.previous_html,
            current_html=request.current_html,
            results=raw_results,
            ai_summary=service_result.get("ai_summary", ""),
            html_change_summary=service_result.get("html_change_summary", ""),
            broken_count=broken_count,
            healthy_count=healthy_count,
        )
    except Exception as exc:
        # DB failure must never break the API response, but must be visible in logs
        logger.error("[Compare] DB persist failed (non-fatal): %s", exc, exc_info=True)

    return CompareResponse(
        compare_id=compare_id,
        url=request.url,
        framework=request.framework,
        total_checked=len(results),
        broken_count=broken_count,
        healthy_count=healthy_count,
        results=results,
        ai_summary=service_result.get("ai_summary", ""),
        html_change_summary=service_result.get("html_change_summary", ""),
    )


@router.post(
    "/html",
    response_model=HtmlCompareResponse,
    status_code=status.HTTP_200_OK,
    summary="Compare Two HTML Snapshots — Find All Broken Selectors",
    description=(
        "Send previous (working) HTML and current HTML as JSON or multipart/form-data. "
        "HTML can be inline strings, uploaded files, or paths to files on the server. "
        "Optionally provide a selectors[] list of already-known broken selectors. "
        "The engine also auto-discovers important elements unless auto_discover=false. "
        "Uses 3-agent AI pipeline (local Mistral) → cloud LLM fallback. "
        "Results are persisted to the database."
    ),
)
async def compare_html(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> HtmlCompareResponse:
    """Flexible HTML comparison — accepts JSON or multipart/form-data."""
    content_type = request.headers.get("content-type", "").lower()

    if content_type.startswith("multipart/form-data"):
        form = await request.form()

        previous_file = form.get("previous_file")
        current_file = form.get("current_file")
        # Strip surrounding quotes that curl adds when paths contain spaces:
        # --form 'key="/path with spaces/file.html"' sends the value with quotes included.
        previous_html_path = _strip_path_quotes(form.get("previous_html_path"))
        current_html_path = _strip_path_quotes(form.get("current_html_path"))
        url = form.get("url")
        framework = form.get("framework")
        selectors = form.get("selectors")
        auto_discover_raw = form.get("auto_discover", True)

        prev_html = None
        curr_html = None

        if previous_file is not None:
            prev_bytes = await previous_file.read()
            try:
                prev_html = prev_bytes.decode("utf-8", errors="replace")
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Could not decode previous_file: {exc}")

        if current_file is not None:
            curr_bytes = await current_file.read()
            try:
                curr_html = curr_bytes.decode("utf-8", errors="replace")
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Could not decode current_file: {exc}")

        prev_html, curr_html = _resolve_html_sources(
            inline_prev=prev_html,
            inline_curr=curr_html,
            path_prev=previous_html_path,
            path_curr=current_html_path,
            label="[Compare/HTML]",
        )

        selector_dicts: list[dict] = []
        if selectors and str(selectors).strip():
            import json as _json

            try:
                raw = _json.loads(selectors)
                if not isinstance(raw, list):
                    raise ValueError("selectors must be a JSON array")
                selector_dicts = [
                    {
                        "name": item.get("name", item.get("selector", "")),
                        "selector": item["selector"],
                        "selector_type": item.get("selector_type", "css"),
                    }
                    for item in raw
                ]
            except Exception as exc:
                raise HTTPException(
                    status_code=422,
                    detail=f"Invalid selectors JSON: {exc}. Expected array of {{name, selector, selector_type}}.",
                )

        auto_discover = str(auto_discover_raw).strip().lower() in {"1", "true", "yes", "on"}

        logger.info(
            "[Compare/HTML] file_prev=%s file_curr=%s path_prev=%s path_curr=%s selectors=%d",
            previous_file.filename if previous_file else None,
            current_file.filename if current_file else None,
            bool(previous_html_path),
            bool(current_html_path),
            len(selector_dicts),
        )
    else:
        body = HtmlCompareRequest.model_validate(await request.json())

        prev_html, curr_html = _resolve_html_sources(
            inline_prev=body.previous_html,
            inline_curr=body.current_html,
            path_prev=body.previous_html_path,
            path_curr=body.current_html_path,
            label="[Compare/HTML]",
        )

        selector_dicts = [
            {"name": s.name, "selector": s.selector, "selector_type": s.selector_type}
            for s in body.selectors
        ]

        url = body.url
        framework = body.framework
        auto_discover = body.auto_discover

    return await _run_compare_pipeline(
        previous_html=prev_html,
        current_html=curr_html,
        selector_dicts=selector_dicts,
        url=url,
        framework=framework,
        auto_discover=auto_discover,
        db=db,
        log_tag="[Compare/HTML]",
    )


# ─────────────────────────────────────────────────────────────────────────────
# Shared helpers
# ─────────────────────────────────────────────────────────────────────────────

def _strip_path_quotes(value: Optional[str]) -> Optional[str]:
    """Strip surrounding single/double quotes from a form-field path value.

    curl --form 'key="/path/to file.html"' sends the value WITH the double quotes
    as part of the string. Strip them so the path resolves correctly.
    """
    if not value:
        return value
    return str(value).strip().strip("\"'")


def _validate_html_length(html: str, field: str) -> None:
    if len(html.strip()) < 50:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{field} is too short to be a valid HTML document",
        )


def _resolve_html_sources(
    inline_prev: Optional[str],
    inline_curr: Optional[str],
    path_prev: Optional[str],
    path_curr: Optional[str],
    label: str,
) -> tuple[str, str]:
    """Resolve previous and current HTML from inline string or allowlisted file path."""
    from src.dependencies import resolve_allowed_html_path

    def _read(inline: Optional[str], path: Optional[str], name: str) -> str:
        if inline and inline.strip():
            return inline
        if path:
            # resolve_allowed_html_path validates path traversal and allowlist
            p = resolve_allowed_html_path(path)
            try:
                return p.read_text(encoding="utf-8", errors="replace")
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"{name}: could not read file '{path}': {exc}",
                )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"{name}: must provide either the inline HTML string "
                f"or a file path on the server."
            ),
        )

    prev_html = _read(inline_prev, path_prev, "previous_html")
    curr_html = _read(inline_curr, path_curr, "current_html")

    _validate_html_length(prev_html, "previous_html")
    _validate_html_length(curr_html, "current_html")

    logger.info(
        "%s prev=%d chars curr=%d chars (path_prev=%s path_curr=%s)",
        label, len(prev_html), len(curr_html), bool(path_prev), bool(path_curr),
    )
    return prev_html, curr_html


async def _run_compare_pipeline(
    previous_html: str,
    current_html: str,
    selector_dicts: list[dict],
    url: Optional[str],
    framework: Optional[str],
    auto_discover: bool,
    db: AsyncSession,
    log_tag: str,
) -> HtmlCompareResponse:
    """Shared pipeline: compare → persist → build response."""
    from src.services.compare_service import compare_and_find_broken

    logger.info(
        "%s selectors=%d auto_discover=%s url=%s framework=%s",
        log_tag, len(selector_dicts), auto_discover, url, framework,
    )

    try:
        service_result = await compare_and_find_broken(
            previous_html=previous_html,
            current_html=current_html,
            selectors=selector_dicts,
            url=url,
            framework=framework,
            auto_discover=auto_discover,
        )
    except Exception as exc:
        logger.exception("%s Service error: %s", log_tag, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"HTML comparison failed: {exc}",
        )

    raw_results  = service_result["results"]
    broken_count  = sum(1 for r in raw_results if r["is_broken"])
    healthy_count = len(raw_results) - broken_count

    logger.info("%s total=%d broken=%d healthy=%d", log_tag, len(raw_results), broken_count, healthy_count)

    compare_id: Optional[str] = None
    try:
        compare_id = await _persist_compare_result(
            db=db,
            url=url or "unknown",
            framework=framework,
            previous_html=previous_html,
            current_html=current_html,
            results=raw_results,
            ai_summary=service_result.get("ai_summary", ""),
            html_change_summary=service_result.get("html_change_summary", ""),
            broken_count=broken_count,
            healthy_count=healthy_count,
        )
    except Exception as exc:
        logger.warning("%s DB persist failed (non-fatal): %s", log_tag, exc)

    broken_elements: list[BrokenElementDetail] = [
        BrokenElementDetail(
            broken_selector=r["original_selector"],
            element_label=_selector_display_name(r),
            selector_id=_selector_unique_id(r["original_selector"]),
            breakage_cause=r["reason"],
            suggested_selector=r.get("suggested_selector"),
            confidence=_response_confidence(r, current_html),
            confidence_reason=_confidence_reason(r, current_html),
            suggested_code=r.get("suggested_code"),
            diagnostic=r.get("test_diagnostic"),
        )
        for r in raw_results
        if r["is_broken"]
    ]

    return HtmlCompareResponse(
        compare_id=compare_id,
        total_discovered=len(raw_results),
        broken_count=broken_count,
        broken_elements=broken_elements,
        ai_summary=_concise_ai_summary(raw_results),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Database persistence
# ─────────────────────────────────────────────────────────────────────────────

def _selector_unique_id(selector: str) -> str:
    """Stable public ID for the same selector string."""
    digest = hashlib.sha256(selector.encode("utf-8", errors="replace")).hexdigest()[:10]
    return f"sel_{digest}"


def _selector_display_name(result: dict) -> str:
    """Build a clean label from the targeted element, falling back to the selector."""
    html = result.get("previous_working_code") or result.get("previous_element_html") or ""
    label = (
        result.get("suggested_selector")
        or _name_from_html(html)
        or result.get("name")
        or result.get("original_selector", "")
    )
    return _humanize_selector_name(str(label))


def _name_from_html(html: str) -> Optional[str]:
    if not html:
        return None
    try:
        from bs4 import BeautifulSoup, Tag

        soup = BeautifulSoup(html, "lxml")
        el = soup.find(True)
        if not isinstance(el, Tag):
            return None
        text = el.get_text(" ", strip=True)
        if text:
            return text[:80]
        for attr in ("aria-label", "data-testid", "data-cy", "data-test", "name", "id", "placeholder", "title"):
            value = el.attrs.get(attr)
            if isinstance(value, list):
                value = " ".join(value)
            if value:
                return str(value)
    except Exception:
        return None
    return None


def _humanize_selector_name(value: str) -> str:
    cleaned = re.sub(r"^[#.\[]+", "", value.strip())
    cleaned = re.sub(r"\[|\]|['\"]", " ", cleaned)
    cleaned = re.sub(r"[:=.#>+~_/\\-]+", " ", cleaned)
    cleaned = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", cleaned)
    cleaned = re.sub(r"(?<=[A-Za-z])(?=\d)", " ", cleaned)
    cleaned = re.sub(r"(?<=\d)(?=[A-Za-z])", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = re.sub(
        r"^(html|body|form|input|button|select|textarea|a|label|h[1-6]|nav|main|section|article|table|th|td)\s+",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\b(data\s+testid|data\s+cy|data\s+test|aria\s+label|data-testid|data-cy|data-test|aria-label|name|id|role|type|for)\b",
        " ",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = _split_compound_selector_words(cleaned)
    if not cleaned:
        return "Selector"
    return cleaned[:80].title()


def _split_compound_selector_words(value: str) -> str:
    """Split common compact selector labels like searchform into Search Form."""
    replacements = {
        "searchform": "search form",
        "loginform": "login form",
        "signupform": "signup form",
        "searchbox": "search box",
        "loginbutton": "login button",
        "submitbutton": "submit button",
        "emailinput": "email input",
        "passwordinput": "password input",
        "navmenu": "navigation menu",
        "mainmenu": "main menu",
    }
    words: list[str] = []
    for token in value.split():
        lower = token.lower()
        if lower == "btn":
            words.append("button")
            continue
        if lower == "nav":
            words.append("navigation")
            continue
        if lower in replacements:
            words.extend(replacements[lower].split())
            continue
        for suffix in ("form", "button", "input", "menu", "heading", "link"):
            if lower.endswith(suffix) and lower != suffix and len(lower) > len(suffix) + 2:
                words.extend([token[:-len(suffix)], suffix])
                break
        else:
            words.append(token)
    return " ".join(words)


def _validator_agent_result(result: dict, current_html: str) -> dict:
    suggested = result.get("suggested_selector")
    status = result.get("validation_status")
    match_count = result.get("agent_match_count")

    # Always re-validate against the actual current HTML
    actual_matches = _selector_match_count(current_html, suggested) if suggested else 0
    if match_count is None or match_count == 0:
        match_count = actual_matches

    if not status:
        status = "valid" if suggested and match_count > 0 else "removed"
    # Override "removed" when the engine's selector actually matches the current HTML
    if status == "removed" and suggested and actual_matches > 0:
        status = "valid"
    if suggested and match_count == 0 and status in {"valid", "retry_succeeded"}:
        status = "invalid"

    return {
        "status": status,
        "matched_elements": int(match_count or 0),
    }


def _response_confidence(result: dict, current_html: str) -> float:
    confidence = float(result.get("confidence", 0.0) or 0.0)
    validator = _validator_agent_result(result, current_html)
    if validator["status"] == "removed":
        return 0.0
    if validator["matched_elements"] <= 0:
        return 0.0
    if confidence <= 0.0:
        return 0.75
    return max(0.0, min(confidence, 1.0))


def _confidence_reason(result: dict, current_html: str) -> str:
    existing = result.get("confidence_reason")
    if existing:
        return str(existing)

    validator = _validator_agent_result(result, current_html)
    suggested = result.get("suggested_selector")
    original = result.get("original_selector")

    if not suggested or validator["status"] == "removed":
        return "No replacement selector was found; element appears removed."
    if validator["matched_elements"] <= 0:
        return "Suggested selector did not match the current HTML."
    if suggested != original:
        return (
            "Selector changed and validator confirmed "
            f"{validator['matched_elements']} matching element(s) in current HTML."
        )
    return (
        "Selector was validated against current HTML with "
        f"{validator['matched_elements']} matching element(s)."
    )


def _selector_match_count(html: str, selector: Optional[str]) -> int:
    if not selector:
        return 0
    try:
        from bs4 import BeautifulSoup

        return len(BeautifulSoup(html, "lxml").select(selector))
    except Exception:
        return 0


def _concise_ai_summary(results: list[dict]) -> str:
    broken = [r for r in results if r.get("is_broken")]
    healed = [r for r in broken if r.get("suggested_selector")]
    removed = len(broken) - len(healed)
    validated = sum(
        1
        for r in healed
        if r.get("validation_status") in {"valid", "retry_succeeded"}
        or (r.get("agent_match_count") or 0) > 0
    )
    return (
        f"{len(healed)} selectors healed. "
        f"{removed} selectors removed. "
        f"{validated} selectors validated successfully."
    )


async def _persist_compare_result(
    db: AsyncSession,
    url: str,
    framework: Optional[str],
    previous_html: str,
    current_html: str,
    results: list[dict],
    ai_summary: str,
    html_change_summary: str,
    broken_count: int,
    healthy_count: int,
) -> str:
    """
    Persist the full compare run to the database.

    Creates:
      - 1 Snapshot for previous_html
      - 1 Snapshot for current_html
      - 1 Job record (type="compare") — returns its ID as compare_id
      - N Selector records (upserted — same selector string reuses existing row)
      - N SelectorState records (one per selector, linked to current snapshot)
      - M Patch records (one per broken selector that has an AI fix)

    Returns the Job UUID as a string.
    """
    from src.db.models import Job, Patch, Selector, SelectorState, Snapshot
    from src.db.repositories.selector_repo import SelectorRepository
    from src.db.repositories.snapshot_repo import SnapshotRepository

    sel_repo  = SelectorRepository(db)
    snap_repo = SnapshotRepository(db)

    def _dom_hash(html: str) -> str:
        return hashlib.sha256(html.encode("utf-8", errors="replace")).hexdigest()[:64]

    # ── 1. Save or retrieve previous snapshot ────────────────────────────────
    prev_hash = _dom_hash(previous_html)
    prev_snap = await snap_repo.get_by_hash(url, prev_hash)
    if not prev_snap:
        prev_snap = await snap_repo.create(
            Snapshot(
                url=url,
                dom_hash=prev_hash,
                raw_html=previous_html[:500_000],  # guard against enormous HTML
                source_type="compare_previous",
                metadata_json={"role": "previous", "framework": framework},
            )
        )
        logger.info("[Compare] Created previous snapshot id=%s", prev_snap.id)
    else:
        logger.info("[Compare] Reusing existing previous snapshot id=%s", prev_snap.id)

    # ── 2. Save current snapshot ──────────────────────────────────────────────
    curr_hash = _dom_hash(current_html)
    curr_snap = await snap_repo.get_by_hash(url, curr_hash)
    if not curr_snap:
        curr_snap = await snap_repo.create(
            Snapshot(
                url=url,
                dom_hash=curr_hash,
                raw_html=current_html[:500_000],
                source_type="compare_current",
                metadata_json={"role": "current", "framework": framework},
            )
        )
        logger.info("[Compare] Created current snapshot id=%s", curr_snap.id)
    else:
        logger.info("[Compare] Reusing existing current snapshot id=%s", curr_snap.id)

    # ── 3. Create Job to track this compare run ───────────────────────────────
    job = Job(
        job_type="compare",
        status="success",
        target_id=url,
        result_json={
            "url": url,
            "framework": framework,
            "total": broken_count + healthy_count,
            "broken": broken_count,
            "healthy": healthy_count,
            "ai_summary": ai_summary[:1000],
            "html_change_summary": html_change_summary[:500],
            "prev_snapshot_id": str(prev_snap.id),
            "curr_snapshot_id": str(curr_snap.id),
        },
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    logger.info("[Compare] Created Job id=%s", job.id)

    # ── 4. Upsert selectors + save states + patches (batch — single commit) ──────
    # Batch-fetch all existing selectors in ONE query (avoids N+1)
    all_selector_strings = [r["original_selector"] for r in results]
    existing_map: dict[str, Selector] = await sel_repo.get_by_selectors(all_selector_strings)

    new_selectors: list[Selector] = []
    for r in results:
        selector_str = r["original_selector"]
        if selector_str not in existing_map:
            sel_obj = Selector(
                name=r.get("name") or selector_str[:255],
                original_selector=selector_str,
                target_url_pattern=url,
                selector_type=r.get("selector_type", "css"),
                framework=framework,
                status="broken" if r["is_broken"] else "healthy",
            )
            db.add(sel_obj)
            new_selectors.append(sel_obj)
            existing_map[selector_str] = sel_obj

    # Flush new selectors to get their IDs (no commit yet)
    if new_selectors:
        await db.flush()
        for sel_obj in new_selectors:
            await db.refresh(sel_obj)
        logger.debug("[Compare] Created %d new selector rows", len(new_selectors))

    # Update status of existing selectors whose health changed
    for r in results:
        sel_obj = existing_map.get(r["original_selector"])
        if sel_obj and sel_obj not in new_selectors:
            new_status = "broken" if r["is_broken"] else "healthy"
            if sel_obj.status != new_status:
                sel_obj.status = new_status

    # Build all states and patches in memory, then flush once
    for r in results:
        selector_str = r["original_selector"]
        sel_obj = existing_map[selector_str]

        state = SelectorState(
            selector_id=sel_obj.id,
            snapshot_id=curr_snap.id,
            value=selector_str,
            is_broken=r["is_broken"],
            stability_score=r.get("confidence", 1.0) if not r["is_broken"] else 0.0,
            breakage_probability=0.0 if not r["is_broken"] else (1.0 - r.get("confidence", 0.0)),
            features_json={
                "reason":               r.get("reason", ""),
                "root_cause":           r.get("root_cause", ""),
                "source":               r.get("source", "explicit"),
                "previous_element_html": (r.get("previous_element_html") or "")[:500],
                "current_best_match":   (r.get("current_best_match_html") or "")[:500],
                "previous_working_code":(r.get("previous_working_code") or "")[:1000],
                "current_broken_code":  (r.get("current_broken_code") or "")[:500],
                "test_diagnostic":      (r.get("test_diagnostic") or "")[:2000],
                "job_id":               str(job.id),
            },
        )
        db.add(state)

        if r["is_broken"] and r.get("suggested_selector"):
            patch = Patch(
                selector_id=sel_obj.id,
                job_id=job.id,
                old_value=selector_str,
                new_value=r["suggested_selector"],
                strategy="llm" if r.get("test_diagnostic") else "rule",
                confidence=float(r.get("confidence", 0.0)),
                status="proposed",
                validation_diff=(
                    f"Previous: {(r.get('previous_working_code') or '')[:300]}\n"
                    f"Current:  {(r.get('current_broken_code') or '')[:300]}\n"
                    f"Fix:      {(r.get('suggested_code') or '')[:300]}\n"
                    f"Diagnostic: {(r.get('test_diagnostic') or '')[:500]}"
                ),
            )
            db.add(patch)

    # Single commit for all states + patches
    await db.commit()
    logger.info(
        "[Compare] Persisted %d selector states, job_id=%s",
        len(results), job.id,
    )

    return str(job.id)
