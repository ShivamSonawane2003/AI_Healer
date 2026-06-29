"""
LLM-based healing — fully wired to the LLM router.

Constructs a structured prompt using the broken selector context,
calls the configured LLM (local/cloud), and parses returned candidates.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from src.llm.router import get_llm_provider
from src.llm.parser import LLMParser

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompt template
# ---------------------------------------------------------------------------
HEAL_PROMPT_TEMPLATE = """\
You are an expert test automation engineer specializing in stable UI selectors.

## Task
A DOM selector has BROKEN because the web application's HTML structure changed.
Your job is to analyze the new DOM and generate up to 5 stable replacement selectors.

## Broken Selector
```
{old_selector}
```

## Old HTML Context (where selector used to work)
```html
{old_html_context}
```

## New HTML Context (latest DOM — find the element here)
```html
{new_html_context}
```

## Rules for Stable Selectors
1. Prefer `data-testid`, `data-cy`, `aria-*` attributes — they rarely change.
2. Use semantic roles (`button[type=submit]`, `input[name=email]`) over layout classes.
3. Avoid `:nth-child` unless absolutely necessary.
4. Avoid auto-generated class names (e.g., `css-abc123`, `_3xKyz`).
5. Return CSS selectors unless the element is only identifiable via XPath.

## Output Format
Respond ONLY with valid JSON matching this schema:
```json
{{
  "candidates": [
    {{"selector": "...", "type": "css|xpath", "confidence": 0.0-1.0, "reasoning": "..."}}
  ]
}}
```
Do not include any other text outside the JSON block.
"""


class LLMHealer:
    """Uses the configured LLM to generate semantic healing candidates."""

    def __init__(self) -> None:
        self.parser = LLMParser()

    async def generate_candidates_async(
        self,
        old_selector: str,
        broken_html_context: str,
        new_html_context: str,
    ) -> list[dict[str, Any]]:
        """
        Asks the LLM to find a stable replacement for the broken selector.

        Args:
            old_selector: The selector that broke.
            broken_html_context: HTML snippet where it used to work (trimmed).
            new_html_context: HTML snippet of the new DOM (trimmed).

        Returns:
            List of candidate dicts: {new_selector, strategy, confidence}.
        """
        prompt = HEAL_PROMPT_TEMPLATE.format(
            old_selector=old_selector,
            old_html_context=broken_html_context[:2000],   # guard token budget
            new_html_context=new_html_context[:3000],
        )

        try:
            provider = get_llm_provider()
            raw_response = await provider.generate_completion(prompt)
        except Exception as exc:
            logger.error(f"[LLMHealer] LLM call failed for '{old_selector}': {exc}")
            return []

        # Parse the structured response
        candidates = self._parse_response(raw_response, old_selector)
        logger.info(
            f"[LLMHealer] Generated {len(candidates)} candidates for '{old_selector}'"
        )
        return candidates

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _parse_response(
        self, raw: str, old_selector: str
    ) -> list[dict[str, Any]]:
        """Parse LLM JSON response into a normalized candidate list."""
        data = self.parser.extract_json(raw)
        if not data or "candidates" not in data:
            # Fallback: try to extract any selector-like strings from text
            return self._regex_fallback(raw)

        results = []
        for item in data.get("candidates", []):
            sel = item.get("selector", "").strip()
            if not sel or sel == old_selector:
                continue
            results.append({
                "new_selector": sel,
                "strategy": "llm",
                "confidence": float(item.get("confidence", 0.6)),
                "selector_type": item.get("type", "css"),
                "reasoning": item.get("reasoning", ""),
            })

        return results

    def _regex_fallback(self, text: str) -> list[dict[str, Any]]:
        """Last-resort: extract anything that looks like a CSS or XPath selector."""
        results = []
        # Find quoted strings that look like CSS selectors or XPaths
        for match in re.finditer(r'["\']([.#\[\]@a-zA-Z>:*][^"\']{2,80})["\']', text):
            val = match.group(1).strip()
            results.append({
                "new_selector": val,
                "strategy": "llm_fallback",
                "confidence": 0.3,
                "selector_type": "xpath" if val.startswith("/") else "css",
                "reasoning": "Extracted via regex fallback",
            })
        return results[:5]
