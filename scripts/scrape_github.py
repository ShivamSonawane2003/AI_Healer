"""
Scrape live GitHub.com using the project's own Playwright crawler
and overwrite the test data HTML files with truly current HTML.

Run this BEFORE test_real_apis.py to ensure the test data
reflects what GitHub actually looks like today.

Usage:
    python scripts/scrape_github.py

Requirements:
    - Playwright installed: playwright install chromium
    - .venv activated or packages installed
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

# Allow running from the project root
sys.path.insert(0, str(Path(__file__).parent.parent))

OLD_HTML_PATH = Path("tests/data/github_old.html")
NEW_HTML_PATH = Path("tests/data/github_new.html")


async def scrape() -> None:
    from src.core.ingestion.crawler import Crawler

    crawler = Crawler(headless=True)

    print("=" * 60)
    print("  AI-Healer — Live GitHub HTML Scraper")
    print("  Target: https://github.com")
    print("=" * 60)

    # ── Step 1: scrape live GitHub ─────────────────────────────────────────
    print("\n[1/2] Scraping live https://github.com ...")
    result = await crawler.crawl(
        url="https://github.com",
        wait_for_selector="header",   # wait until the header is loaded
        capture_screenshot=False,
    )

    live_html: str = result["html"]
    title: str = result["title"]
    final_url: str = result["url"]

    print(f"      URL    : {final_url}")
    print(f"      Title  : {title}")
    print(f"      Size   : {len(live_html):,} bytes")

    # ── Step 2: decide old vs new based on what we find ───────────────────
    # The old GitHub header used class="Header" on <header>.
    # The new one uses class="AppHeader" or a <div class="AppHeader">.
    is_new_header = 'class="AppHeader"' in live_html or "AppHeader-globalBar" in live_html
    is_old_header = 'class="Header js-details-container' in live_html

    print(f"\n      Detected header:  {'NEW (AppHeader)' if is_new_header else 'OLD (Header)' if is_old_header else 'UNKNOWN'}")

    # ── Step 3: save to the right file ───────────────────────────────────
    # We always save the live scrape as "new" because it IS the current page.
    # The "old" file stays as-is (it represents the historical version
    # that the broken tests were written against).
    NEW_HTML_PATH.write_text(live_html, encoding="utf-8")
    print(f"\n[2/2] Saved current GitHub HTML → {NEW_HTML_PATH}")
    print(f"      Note: {OLD_HTML_PATH} was NOT changed (it represents the old layout your tests used).")

    # ── Step 4: quick sanity-check: which selectors from api1_payload.json exist? ──
    print("\n── Selector sanity check ────────────────────────────────────────")
    selectors_to_check = {
        # OLD selectors — should be MISSING in new HTML (proving they're broken)
        "OLD — #user-links a":                       "#user-links" in live_html,
        "OLD — input#query-builder-test":            "query-builder-test" in live_html,
        "OLD — a.HeaderMenu-link[href='/features']": "HeaderMenu-link" in live_html,
        "OLD — #hero-cta-signup":                    "hero-cta-signup" in live_html,
        "OLD — .btn.btn-sm (generic star)":          "btn btn-sm" in live_html,
        # NEW selectors — should be PRESENT in new HTML (they're the healed versions)
        "NEW — [data-testid='header-login-button']": "header-login-button" in live_html,
        "NEW — button#qbsearch-input":               "qbsearch-input" in live_html,
        "NEW — [data-testid='hero-signup-cta']":     "hero-signup-cta" in live_html,
        "NEW — [data-testid='star-button']":         "star-button" in live_html,
    }

    for label, found in selectors_to_check.items():
        status = "✓ FOUND" if found else "✗ NOT FOUND"
        print(f"  {status:12}  {label}")

    print("\n  EXPECTED:")
    print("    OLD selectors → NOT FOUND (confirms they broke after GitHub's redesign)")
    print("    NEW selectors → FOUND     (confirms the healed selectors work on live site)")

    print("\n  Done. Now run:  python scripts/test_real_apis.py")


if __name__ == "__main__":
    # Check Playwright is available
    try:
        from playwright.async_api import async_playwright  # noqa: F401
    except ImportError:
        print("ERROR: Playwright not installed.")
        print("Run:  pip install playwright && playwright install chromium")
        sys.exit(1)

    asyncio.run(scrape())
