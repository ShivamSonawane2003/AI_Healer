"""Playwright helper for healing failed selectors through AI-Healer."""

from __future__ import annotations

import time
from typing import Any

import httpx

from src.config import get_settings


class PlaywrightHealingHook:
    """Call AI-Healer on selector failure and retry with the healed selector."""

    def __init__(self, api_base_url: str | None = None) -> None:
        self.api_base_url = (api_base_url or get_settings().HEALER_API_BASE_URL).rstrip("/")

    def heal_selector(self, broken_selector: str, page_html: str, test_name: str = "") -> dict[str, Any]:
        """POST a failure payload, poll for a report, and return the healing result."""
        with httpx.Client(timeout=10.0) as client:
            response = client.post(
                f"{self.api_base_url}/heal/",
                json={
                    "broken_selector": broken_selector,
                    "page_html": page_html,
                    "test_name": test_name,
                },
            )
            response.raise_for_status()
            run_id = response.json().get("run_id") or response.json().get("job_id")
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                report = client.get(f"{self.api_base_url}/report/{run_id}")
                report.raise_for_status()
                data = report.json()
                if data.get("status") != "pending":
                    return data
                time.sleep(2)
        return {"run_id": run_id, "status": "timeout", "healed_selector": None}

    def retry_locator(self, page: Any, broken_selector: str, action: str, *args: Any, test_name: str = "") -> dict[str, Any]:
        """Heal a selector and retry a Playwright locator action."""
        page_html = page.content()
        result = self.heal_selector(broken_selector, page_html, test_name)
        healed_selector = result.get("healed_selector")
        if healed_selector:
            locator_action = getattr(page.locator(healed_selector), action)
            locator_action(*args)
        return result
