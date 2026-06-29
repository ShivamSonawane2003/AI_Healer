"""
Playwright-based crawler with smart multi-step login support.

Login flow detection:
  - Single-step (email + password on same page): fill both → submit once
  - Multi-step (email → Continue → password appears): auto-detected, submits twice
  - Post-auth steps: optional role and system selection via visible text labels
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from playwright.async_api import Page, async_playwright
from playwright.async_api import Error as PlaywrightError

from src.config import get_settings

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str, str, int], Awaitable[None]] | None

# Real browser UA avoids bot-detection rejections
_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

_EMAIL_SELECTORS = [
    'input[type="email"]',
    'input[name="email"]',
    'input[name="username"]',
    'input[id*="email" i]',
    'input[id*="user" i]',
    'input[placeholder*="email" i]',
    'input[placeholder*="user" i]',
]
_PASSWORD_SELECTORS = [
    'input[type="password"]',
    'input[name="password"]',
    'input[id*="password" i]',
    'input[placeholder*="password" i]',
]
_SUBMIT_SELECTORS = [
    'button[type="submit"]',
    'button:has-text("Continue")',
    'button:has-text("Login")',
    'button:has-text("Sign In")',
    'button:has-text("Log in")',
    'button:has-text("Sign in")',
    'input[type="submit"]',
    '[data-testid*="login" i]',
    '[data-testid*="submit" i]',
]


class Crawler:
    """Async Playwright crawler that handles multi-step and role-based logins."""

    def __init__(self, headless: bool = True) -> None:
        self.headless = headless
        self.settings = get_settings()

    async def crawl(
        self,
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
        on_progress: ProgressCallback = None,
    ) -> dict[str, Any]:
        """
        Crawl a URL and return HTML, title, and optional screenshot.

        New params:
          select_role   — text label of the role to click after login
                          (e.g. "Super Admin" for Central RBAC screens)
          select_system — text label of the system/module to click after role
                          (e.g. "LearnPro")
          on_progress   — async callback(step, message, percent) for live UI updates
        """

        async def _prog(step: str, msg: str, pct: int) -> None:
            logger.info(f"[crawler] {pct:3d}% [{step}] {msg}")
            if on_progress:
                await on_progress(step, msg, pct)

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=self.headless)
            context = await browser.new_context(
                viewport={"width": 1920, "height": 1080},
                user_agent=_UA,
            )
            page = await context.new_page()

            try:
                await _prog("navigate", f"Navigating to {url}", 5)
                await page.goto(
                    url,
                    timeout=self.settings.PLAYWRIGHT_TIMEOUT_MS,
                    wait_until="networkidle",
                )
                await _prog("page_loaded", "Initial page loaded", 15)

                if username and password:
                    await self._login(
                        page=page,
                        username=username,
                        password=password,
                        username_selector=username_selector,
                        password_selector=password_selector,
                        submit_selector=submit_selector,
                        post_login_selector=post_login_selector,
                        select_role=select_role,
                        select_system=select_system,
                        on_progress=_prog,
                    )

                if wait_for_selector:
                    await _prog("wait_selector", f"Waiting for {wait_for_selector}", 88)
                    await page.wait_for_selector(
                        wait_for_selector,
                        timeout=self.settings.PLAYWRIGHT_TIMEOUT_MS,
                    )

                if js_to_execute:
                    await page.evaluate(js_to_execute)

                await _prog("capture", "Capturing page DOM", 92)
                # Wait for SPA to fully hydrate: networkidle (best-effort) + extra settle
                await self._settle(page, extra_ms=3000)
                # Scroll to bottom to trigger lazy-load rendering
                await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                await page.wait_for_timeout(1500)
                html_content = await page.content()

                screenshot = None
                if capture_screenshot:
                    await _prog("screenshot", "Taking screenshot", 95)
                    raw = await page.screenshot(full_page=True, type="jpeg", quality=60)
                    import base64
                    screenshot = base64.b64encode(raw).decode("utf-8")

                await _prog("done", "DOM captured successfully", 100)
                return {
                    "url": page.url,
                    "html": html_content,
                    "screenshot_base64": screenshot,
                    "title": await page.title(),
                }

            except PlaywrightError as exc:
                logger.error(f"Playwright error crawling {url}: {exc}")
                raise
            finally:
                await browser.close()

    # ── Login flow ──────────────────────────────────────────────────────────

    async def _login(
        self,
        page: Page,
        username: str,
        password: str,
        username_selector: str | None = None,
        password_selector: str | None = None,
        submit_selector: str | None = None,
        post_login_selector: str | None = None,
        select_role: str | None = None,
        select_system: str | None = None,
        on_progress: ProgressCallback = None,
    ) -> None:
        """
        Smart multi-step login handler.

        Detects whether the password field is already visible:
          - If YES → single-step: fill both, submit once.
          - If NO  → multi-step: submit email, wait for password to appear, submit again.

        After authentication handles optional role and system selection.
        """

        async def _p(step: str, msg: str, pct: int) -> None:
            logger.debug(f"[crawler:login] {step}: {msg}")
            if on_progress:
                await on_progress(step, msg, pct)

        email_sels    = ([username_selector] if username_selector else []) + _EMAIL_SELECTORS
        password_sels = ([password_selector] if password_selector else []) + _PASSWORD_SELECTORS
        submit_sels   = ([submit_selector]   if submit_selector   else []) + _SUBMIT_SELECTORS

        # ── 1. Fill username/email ────────────────────────────────────────────
        await _p("login_email", "Filling username / email field", 18)
        await self._fill_first(page, email_sels, username, "username")

        # ── 2. Detect single-step vs multi-step ──────────────────────────────
        #   If the password field is already visible right now, this is a
        #   traditional single-page login form — fill it immediately.
        #   Otherwise, click Continue first and wait for the password field.
        password_already_visible = await self._is_visible_any(page, password_sels, timeout_ms=2500)

        if password_already_visible:
            await _p("login_password", "Password field visible — filling now", 25)
            await self._fill_first(page, password_sels, password, "password")
            await _p("login_submit", "Submitting login form", 35)
            await self._click_first(page, submit_sels)
            await self._settle(page)
        else:
            # Multi-step: click Continue after email, wait for password to appear
            await _p("login_continue_email", "Clicking Continue after email entry", 25)
            await self._click_first(page, submit_sels)

            await _p("login_wait_password", "Waiting for password field to appear", 32)
            await self._settle(page, extra_ms=1000)

            await _p("login_password", "Filling password field", 38)
            await self._fill_first(page, password_sels, password, "password")

            await _p("login_submit_password", "Clicking Continue after password entry", 45)
            await self._click_first(page, submit_sels)
            await self._settle(page)

        # ── 3. Role selection (e.g. "Super Admin" in Central RBAC) ───────────
        if select_role:
            await _p("login_role", f"Selecting role: {select_role}", 55)
            await self._click_text(page, select_role, timeout_ms=12000)
            await page.wait_for_timeout(1500)

        # ── 4. System selection (e.g. "LearnPro") ─────────────────────────────
        if select_system:
            await _p("login_system", f"Selecting system: {select_system}", 65)
            await self._click_text(page, select_system, timeout_ms=12000)
            await page.wait_for_timeout(1500)

        # ── 5. Wait for authenticated page ────────────────────────────────────
        await _p("login_finalizing", "Waiting for authenticated page to load", 75)
        await self._settle(page, extra_ms=2000)
        if post_login_selector:
            await page.wait_for_selector(
                post_login_selector,
                timeout=self.settings.PLAYWRIGHT_TIMEOUT_MS,
            )
        await _p("login_done", "Login completed successfully", 82)

    # ── Low-level Playwright helpers ────────────────────────────────────────

    async def _fill_first(
        self, page: Page, selectors: list[str | None], value: str, label: str
    ) -> None:
        """Fill the first visible input that matches any of the selectors."""
        for sel in [s for s in selectors if s]:
            try:
                loc = page.locator(sel).first
                await loc.wait_for(state="visible", timeout=5000)
                await loc.fill(value)
                logger.debug(f"[crawler] Filled {label} via: {sel}")
                return
            except PlaywrightError:
                continue
        raise RuntimeError(
            f"Could not find visible {label} field. "
            "If this site has a multi-step login, ensure you are providing both "
            "username and password. If it requires a specific selector, use "
            "username_selector / password_selector."
        )

    async def _click_first(self, page: Page, selectors: list[str | None]) -> None:
        """Click the first visible element matching any selector."""
        for sel in [s for s in selectors if s]:
            try:
                loc = page.locator(sel).first
                await loc.wait_for(state="visible", timeout=5000)
                await loc.click()
                logger.debug(f"[crawler] Clicked via: {sel}")
                return
            except PlaywrightError:
                continue
        raise RuntimeError(
            "Could not find visible submit / continue button. "
            "Provide submit_selector to target the correct button."
        )

    async def _click_text(self, page: Page, text: str, timeout_ms: int = 10000) -> None:
        """Click an element whose visible text matches (exact, then partial)."""
        for exact in (True, False):
            try:
                loc = page.get_by_text(text, exact=exact).first
                await loc.wait_for(state="visible", timeout=timeout_ms)
                await loc.click()
                logger.debug(f"[crawler] Clicked text '{text}' (exact={exact})")
                return
            except PlaywrightError:
                if not exact:
                    raise RuntimeError(
                        f"Could not find element with text '{text}' on page. "
                        "Check the role/system label matches exactly what is shown in the UI."
                    )

    async def _is_visible_any(
        self, page: Page, selectors: list[str | None], timeout_ms: int = 2500
    ) -> bool:
        """Return True if any selector is currently visible on the page."""
        for sel in [s for s in selectors if s]:
            try:
                loc = page.locator(sel).first
                await loc.wait_for(state="visible", timeout=timeout_ms)
                return True
            except PlaywrightError:
                continue
        return False

    async def _settle(self, page: Page, extra_ms: int = 0) -> None:
        """Wait for network idle (best-effort) then an optional extra delay."""
        try:
            await page.wait_for_load_state("networkidle", timeout=10000)
        except PlaywrightError:
            pass  # SPA pages may not reach networkidle
        if extra_ms:
            await page.wait_for_timeout(extra_ms)
