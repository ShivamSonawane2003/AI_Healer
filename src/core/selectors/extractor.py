"""
Auto-extracts meaningful CSS selectors from crawled HTML.

Priority order:
  1. data-testid / data-cy / data-test attributes  (most stable)
  2. id attributes on interactive elements          (stable)
  3. aria-label on buttons/inputs                   (semantic)
  4. Interactive elements with unique role/type     (functional)
"""

from __future__ import annotations

import logging
import re
from typing import Any

from bs4 import BeautifulSoup, Tag

logger = logging.getLogger(__name__)

_INTERACTIVE_TAGS = {"button", "a", "input", "select", "textarea", "form", "nav", "header", "main", "aside"}
_TEST_ATTRS = ("data-testid", "data-cy", "data-test", "data-qa", "data-id")


def extract_selectors(html: str, url: str = "") -> list[dict[str, Any]]:
    """
    Parse HTML and return a list of selector dicts ready for DB insertion.

    Each dict:
      name             – human-readable label
      original_selector – the CSS selector string
      selector_type    – "css" | "id" | "xpath"
      framework        – None (not tied to a test framework)
      target_url_pattern – the URL the selector was extracted from
    """
    soup = BeautifulSoup(html, "html.parser")
    results: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(name: str, sel: str, sel_type: str = "css") -> None:
        if sel in seen:
            return
        seen.add(sel)
        results.append({
            "name": name[:255],
            "original_selector": sel,
            "selector_type": sel_type,
            "framework": None,
            "target_url_pattern": url,
        })

    for tag in soup.find_all(True):
        if not isinstance(tag, Tag):
            continue

        tag_name = tag.name or ""

        # 1. data-testid / data-cy / data-test / data-qa
        for attr in _TEST_ATTRS:
            val = tag.get(attr, "")
            if val and isinstance(val, str):
                label = tag.get_text(strip=True)[:60] or f"{tag_name}[{attr}={val}]"
                _add(label, f'[{attr}="{val}"]')

        # 2. id attribute on interactive or landmark elements
        tag_id = tag.get("id", "")
        if tag_id and isinstance(tag_id, str) and tag_name in _INTERACTIVE_TAGS:
            label = tag.get_text(strip=True)[:60] or f"{tag_name}#{tag_id}"
            _add(label, f"#{tag_id}", "id")

        # 3. aria-label on interactive elements
        aria = tag.get("aria-label", "")
        if aria and isinstance(aria, str) and tag_name in {"button", "a", "input", "nav"}:
            _add(aria[:60], f'[aria-label="{aria}"]')

        # 4. name attribute on form inputs
        if tag_name in {"input", "select", "textarea"}:
            name_val = tag.get("name", "")
            if name_val and isinstance(name_val, str):
                input_type = tag.get("type", "text")
                label = f"{tag_name}[name={name_val}]"
                _add(label, f'{tag_name}[name="{name_val}"]')

        # 5. role attribute on interactive containers
        role = tag.get("role", "")
        if role and isinstance(role, str) and role in {"button", "link", "menuitem", "tab", "navigation", "dialog"}:
            aria_label = tag.get("aria-label", "") or tag.get_text(strip=True)[:40]
            if aria_label:
                _add(f"{role}: {aria_label}", f'[role="{role}"]')

    logger.info(f"[extractor] Extracted {len(results)} selectors from {url}")
    return results
