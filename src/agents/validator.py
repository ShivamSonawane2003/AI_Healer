"""
Agent 3 — Validator

Verifies that each healed selector actually works in current HTML.

Validation checks (in order):
  1. Not empty / not a pseudo-selector BS4 can't handle (:contains)
  2. No auto-generated hash class tokens (selector would be unstable)
  3. soup.select(selector) returns at least one element
  4. Uniqueness warning if > 10 matches (still valid — just noted)

On failure: calls HealerAgent again with the validation error as context.
Up to MAX_RETRIES attempts per selector (default 3).

Every retry is saved as a numbered artifact for full audit trail.
"""
from __future__ import annotations

import logging
import re
from typing import Optional

from src.agents.base import BaseAgent

logger = logging.getLogger(__name__)

MAX_RETRIES = 3


class ValidatorAgent(BaseAgent):
    """Verifies healed selectors with BeautifulSoup and retries via HealerAgent."""

    async def run(
        self,
        healer_output: dict,
        investigator_output: dict,
        curr_html: str,
        prev_html: str,
        url: Optional[str] = None,
        framework: Optional[str] = None,
    ) -> dict:
        """
        Input:
          healer_output: from HealerAgent.run()
          investigator_output: from InvestigatorAgent.run() (for retry context)
          curr_html: normalized current HTML to validate against
          prev_html: normalized previous HTML (passed to Healer on retry)
          url, framework: optional context

        Output: {
          "validated_results": [ { per-selector validated result } ],
          "summary": { valid, removed, retry_succeeded, retry_failed },
          "ai_summary": "...",
          "elapsed_s": ...,
        }
        """
        self.start_timer("validator")
        healed = healer_output.get("healed_selectors", [])

        self.save_artifact("03_validator_input.json", {
            "healed_count": len(healed),
            "curr_html_len": len(curr_html),
        })
        self.logger.info("[Validator] Validating %d healed selectors", len(healed))

        from bs4 import BeautifulSoup
        curr_soup = BeautifulSoup(curr_html, "lxml")

        validated: list[dict] = []
        stats = {"valid": 0, "removed": 0, "retry_succeeded": 0, "retry_failed": 0}

        for item in healed:
            result = await self._validate_one(
                item=item,
                curr_soup=curr_soup,
                investigator_output=investigator_output,
                curr_html=curr_html,
                prev_html=prev_html,
                url=url,
                framework=framework,
            )
            validated.append(result)
            status = result["validation_status"]
            if status in stats:
                stats[status] += 1
            self.logger.info(
                "[Validator] %r → %s matches=%d retries=%d",
                result["original_selector"][:60],
                result["validation_status"],
                result.get("match_count", 0),
                result.get("retries", 0),
            )

        healer_summary = healer_output.get("ai_summary", "")
        good = stats["valid"] + stats["retry_succeeded"]
        ai_summary = (
            f"{healer_summary} "
            f"Validation: {good} verified, {stats['removed']} removed, "
            f"{stats['retry_failed']} unresolvable."
        ).strip()

        output = {
            "validated_results": validated,
            "summary": stats,
            "ai_summary": ai_summary,
            "elapsed_s": round(self.elapsed("validator"), 2),
        }
        self.save_artifact("03_validator_output.json", output)
        self.logger.info(
            "[Validator] Done %.1fs — valid=%d removed=%d retry_ok=%d retry_fail=%d",
            self.elapsed("validator"),
            stats["valid"], stats["removed"],
            stats["retry_succeeded"], stats["retry_failed"],
        )
        return output

    # ─────────────────────────────────────────────────────────────────────────

    async def _validate_one(
        self,
        item: dict,
        curr_soup,
        investigator_output: dict,
        curr_html: str,
        prev_html: str,
        url: Optional[str],
        framework: Optional[str],
    ) -> dict:
        selector = item["original_selector"]
        suggested = item.get("suggested_selector")
        base = {**item, "retries": 0, "match_count": 0}

        # Element not healed by LLM — check engine hint before marking removed
        if not suggested:
            # Look up the investigator context for this selector's engine hint
            inv_contexts = investigator_output.get("selector_contexts", [])
            engine_hint = None
            for ictx in inv_contexts:
                if ictx.get("original_selector") == selector:
                    engine_hint = ictx.get("engine_hint_selector")
                    break
            if engine_hint:
                ok, match_count, error = _check_selector(engine_hint, curr_soup)
                if ok:
                    base["suggested_selector"] = engine_hint
                    base["match_count"] = match_count
                    base["validation_status"] = "valid"
                    base["confidence"] = max(base.get("confidence", 0), 0.65)
                    base["fix_explanation"] = base.get("fix_explanation", "") or "Engine hint validated by validator."
                    self.logger.info(
                        "[Validator] %r healer returned null but engine hint %r validates (%d matches)",
                        selector[:60], engine_hint, match_count,
                    )
                    return base
            base["validation_status"] = "removed"
            return base

        # First validation pass
        ok, match_count, error = _check_selector(suggested, curr_soup)
        base["match_count"] = match_count
        if ok:
            base["validation_status"] = "valid"
            return base

        # Failed — retry loop
        self.logger.info(
            "[Validator] %r failed (%s) — starting retry loop",
            selector[:60], error,
        )
        last_attempt = suggested

        for attempt in range(1, MAX_RETRIES + 1):
            retry_ctx = {
                "selector": selector,
                "validation_error": error,
                "last_attempt": last_attempt,
            }
            self.save_artifact(
                f"03_retry_{_safe_name(selector)}_attempt{attempt}.json",
                {"attempt": attempt, "context": retry_ctx},
            )

            from src.agents.healer import HealerAgent
            healer = HealerAgent(run_id=self.run_id)
            try:
                retry_out = await healer.run(
                    investigator_output=investigator_output,
                    prev_html=prev_html,
                    curr_html=curr_html,
                    url=url,
                    framework=framework,
                    retry_context=retry_ctx,
                )
                healed_items = retry_out.get("healed_selectors", [])
                new_item = next(
                    (h for h in healed_items if h["original_selector"] == selector),
                    None,
                )
            except Exception as exc:
                self.logger.warning("[Validator] Healer retry %d failed: %s", attempt, exc)
                break

            if not new_item or not new_item.get("suggested_selector"):
                self.logger.info(
                    "[Validator] Healer gave up on %r at attempt %d", selector[:60], attempt,
                )
                break

            new_sel = new_item["suggested_selector"]
            ok, match_count, error = _check_selector(new_sel, curr_soup)
            if ok:
                base.update(new_item)
                base["retries"] = attempt
                base["match_count"] = match_count
                base["validation_status"] = "retry_succeeded"
                self.logger.info(
                    "[Validator] Retry %d succeeded: %r → %r",
                    attempt, selector[:60], new_sel,
                )
                return base
            last_attempt = new_sel

        base["retries"] = MAX_RETRIES
        base["match_count"] = match_count
        base["validation_status"] = "retry_failed"
        return base


# ── CSS selector validation helpers ──────────────────────────────────────────

_HASH_CLS = re.compile(
    r"\.(css|sc|jss|svelte|vue|tw)-[a-zA-Z0-9]{4,}",
    re.IGNORECASE,
)
_PURE_HEX = re.compile(r"\.[0-9a-f]{7,}", re.IGNORECASE)


def _check_selector(selector: str, soup) -> tuple[bool, int, str]:
    """
    Returns (is_valid, match_count, error_message).
    """
    if not selector or not selector.strip():
        return False, 0, "empty selector"

    # :contains() is not supported by cssselect/BS4
    if ":contains(" in selector:
        return False, 0, ":contains() pseudo-selector not supported"

    # Hash class tokens make the selector fragile
    if _HASH_CLS.search(selector) or _PURE_HEX.search(selector):
        return False, 0, "selector contains auto-generated hash class tokens"

    try:
        matches = soup.select(selector)
    except Exception as exc:
        return False, 0, f"CSS parse error: {exc}"

    if not matches:
        return False, 0, f"0 elements matched in current HTML"

    return True, len(matches), ""


def _safe_name(sel: str) -> str:
    """Make selector safe for use as a filename fragment."""
    return re.sub(r"[^\w]", "_", sel)[:30]
