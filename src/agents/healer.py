"""
Agent 2 — Healer / Reasoner

Receives per-selector DOM context from InvestigatorAgent and calls
the model (via model-server container or local ModelManager) to reason
about each broken selector and generate a stable replacement.

Prompt design: intentionally compact (< 2.5K tokens per selector) so
Mistral 7B handles it reliably. The Investigator's work means we can
give the Healer focused context instead of full-page HTML.

On retry (called by ValidatorAgent): the validation error is appended
to the prompt so the model tries a different approach.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
from typing import Optional

# Max simultaneous LLM calls inside one batch.
# OpenRouter allows bursts; keep this ≤ 8 to avoid 429s.
_HEAL_CONCURRENCY = 6

from src.agents.base import BaseAgent
from src.llm.parser import LLMParser

logger = logging.getLogger(__name__)

_PROMPT_TEMPLATE = """\
You are a senior QA automation engineer embedded in an AI-powered self-healing selector pipeline.

## CRITICAL RULES
- You MUST ONLY suggest selectors that exist in the CANDIDATE ELEMENTS or CURRENT HTML CONTEXT below.
- NEVER invent, guess, or hallucinate selectors. If you cannot find a match below, return null.
- Every suggested_selector MUST be verifiable in the provided HTML snippets.

## BROKEN SELECTOR
Selector: "{selector}"
Label: "{name}"

## ELEMENT IN PREVIOUS HTML (what the selector was targeting)
{prev_element}

## PARENT CHAIN (previous page — for structural orientation)
{prev_parent_chain}
{form_section}
## INVESTIGATOR OBSERVATIONS
{observations}

## CANDIDATE ELEMENTS FOUND IN CURRENT HTML
{candidates_section}

## CURRENT HTML CONTEXT (actual elements from the current page)
{curr_html_context}

## PAGE-LEVEL CHANGES
{page_diff}
{retry_section}
## YOUR ANALYSIS PHASES (work through each before responding)

**Phase 1 — Check A: Selector validity**
Is the selector syntactically valid? Could it ever match an element?

**Phase 2 — Check B: Direct match in current HTML**
Does the exact selector or any element with the same id/data-testid/aria-label exist in the CANDIDATE ELEMENTS or CURRENT HTML CONTEXT above?

**Phase 3 — Check C: Structural match with changed attributes**
Is the same HTML tag present in the same position with different attribute values (e.g. id was renamed, class was changed)? Look in CURRENT HTML CONTEXT.

**Phase 4 — Check D: Semantic match by role or text**
Is there an element with the same visible text, same role, or same purpose under a different selector in the CURRENT HTML CONTEXT?

**Phase 5 — Select best strategy (priority order)**
1. data-testid (most stable — survives visual refactoring)
2. data-cy / data-test
3. aria-label (accessibility-stable)
4. Stable id (no UUID/hash — no 4+ consecutive digits)
5. name attribute (on inputs/forms)
6. tag + visible text content (for buttons/headings)
7. tag + type attribute (last resort for inputs)

**Phase 6 — Evidence**
State which candidate HTML snippet from the sections above justifies your choice.

If the element is completely removed with NO semantic equivalent in the current HTML: return null for suggested_selector.

Respond ONLY with this exact JSON (no markdown fences, no extra text):
{{
  "original_selector": "{selector}",
  "root_cause": "<one of: id renamed | class changed | element moved | element removed | restructured | page changed>",
  "suggested_selector": "<best CSS selector from current HTML above, or null>",
  "suggested_code": "<full HTML of the element to target in current page, or null>",
  "confidence": 0.0,
  "fix_explanation": "<one sentence: exactly what changed and what to update in the test file>",
  "test_diagnostic": "<3 sentences: 1) what the test was targeting, 2) why it broke, 3) exact fix + stability note>",
  "evidence": "<which candidate or HTML snippet justifies this choice>"
}}"""


class HealerAgent(BaseAgent):
    """Calls local Mistral to generate stable selector replacements."""

    async def run(
        self,
        investigator_output: dict,
        prev_html: str,
        curr_html: str,
        url: Optional[str] = None,
        framework: Optional[str] = None,
        retry_context: Optional[dict] = None,
    ) -> dict:
        """
        Input:
          investigator_output: from InvestigatorAgent.run()
          prev_html, curr_html: normalized HTML pages
          url, framework: optional context
          retry_context: { selector, validation_error, last_attempt }
                        set when called from ValidatorAgent retry loop

        Output: {
          "healed_selectors": [ { per-selector result } ],
          "ai_summary": "...",
          "model_used": "...",
          "elapsed_s": ...,
        }
        """
        step = "healer_retry" if retry_context else "healer"
        self.start_timer(step)

        selector_contexts: list[dict] = investigator_output.get("selector_contexts", [])
        page_diff: str = investigator_output.get("page_diff_observations", "")

        # Retry: only heal the one selector that failed validation
        if retry_context:
            target = retry_context["selector"]
            selector_contexts = [
                c for c in selector_contexts if c["original_selector"] == target
            ]

        self.save_artifact(f"02_{step}_input.json", {
            "selector_count": len(selector_contexts),
            "retry_context": retry_context,
            "url": url,
            "framework": framework,
        })

        # Run all selectors in parallel (up to _HEAL_CONCURRENCY at once).
        # This cuts wall-clock time for large batches from O(N) serial to O(N/C).
        curr_html_context = _build_curr_html_context(curr_html)
        semaphore = asyncio.Semaphore(_HEAL_CONCURRENCY)

        async def _heal_with_sem(ctx: dict) -> dict:
            async with semaphore:
                return await self._heal_one(ctx, page_diff, retry_context, curr_html_context, curr_html)

        healed = list(await asyncio.gather(*[_heal_with_sem(ctx) for ctx in selector_contexts]))
        model_used: Optional[str] = next(
            (h["model_used"] for h in healed if h.get("model_used")), None
        )
        for result in healed:
            self.logger.info(
                "[Healer] %s → suggested=%r conf=%.2f root=%s model=%s",
                result["original_selector"][:60],
                result.get("suggested_selector"),
                result.get("confidence", 0),
                result.get("root_cause", "?"),
                result.get("model_used"),
            )

        fixed = sum(1 for h in healed if h.get("suggested_selector"))
        removed = len(healed) - fixed
        ai_summary = (
            f"Agent healed {fixed} selector(s), {removed} element(s) removed."
            + (f" Model: {model_used}." if model_used else " (LLM unavailable — engine fallback used.)")
        )

        output = {
            "healed_selectors": healed,
            "ai_summary": ai_summary,
            "model_used": model_used,
            "elapsed_s": round(self.elapsed(step), 2),
        }
        self.save_artifact(f"02_{step}_output.json", output)
        self.logger.info(
            "[Healer] Done. fixed=%d removed=%d model=%s elapsed=%.1fs",
            fixed, removed, model_used, self.elapsed(step),
        )
        return output

    # ─────────────────────────────────────────────────────────────────────────

    async def _heal_one(
        self,
        ctx: dict,
        page_diff: str,
        retry_context: Optional[dict],
        curr_html_context: str = "",
        curr_html: str = "",
    ) -> dict:
        selector = ctx["original_selector"]
        name = ctx.get("name", selector)

        # Build candidates section
        candidates = ctx.get("curr_candidates", [])
        if candidates:
            lines: list[str] = []
            for c in candidates[:5]:
                lines.append(
                    f"  [{c['confidence']:.0%}] {c['selector']}  ({c['reason']})\n"
                    f"    HTML: {c['html'][:280]}"
                )
            candidates_section = "\n".join(lines)
        else:
            candidates_section = "  No candidates found — element appears removed."

        form_section = ""
        if ctx.get("prev_form_context"):
            form_section = (
                "\n## FORM CONTEXT (previous page)\n"
                + ctx["prev_form_context"][:900]
                + "\n"
            )

        retry_section = ""
        if retry_context:
            retry_section = (
                f"\n## PREVIOUS ATTEMPT FAILED\n"
                f"You suggested: '{retry_context.get('last_attempt', '?')}'\n"
                f"Validation error: {retry_context.get('validation_error', '?')}\n"
                f"Choose a DIFFERENT selector that exists in the current HTML.\n"
            )

        prompt = _PROMPT_TEMPLATE.format(
            selector=selector,
            name=name,
            prev_element=(ctx.get("prev_element") or "Not found in previous HTML")[:700],
            prev_parent_chain=(ctx.get("prev_parent_chain") or "")[:350],
            form_section=form_section,
            observations=(ctx.get("dom_observations") or "")[:500],
            candidates_section=candidates_section[:1400],
            curr_html_context=curr_html_context[:3000],
            page_diff=page_diff[:250],
            retry_section=retry_section,
        )

        # ── Call local model ─────────────────────────────────────────────────
        try:
            raw = await self.call_llm(prompt, temperature=0.1, max_tokens=1024)
        except Exception as exc:
            self.logger.warning("[Healer] LLM unavailable for selector=%r: %s", selector, exc)
            return self._fallback_result(ctx, exc)

        # ── Parse JSON response ───────────────────────────────────────────────
        parsed = LLMParser.extract_json(raw)
        if not parsed:
            self.logger.warning(
                "[Healer] Non-JSON response for selector=%r. Raw[:200]: %s",
                selector, raw[:200],
            )
            return self._fallback_result(ctx, ValueError("non-JSON response"))

        # Determine which model handled this inference
        from src.agents.base import _get_model_name
        model_used = _get_model_name()

        suggested_sel = parsed.get("suggested_selector") or None
        # Normalize single-quoted attribute values to double-quoted (CSS standard)
        if suggested_sel:
            suggested_sel = re.sub(r"\[(\w[\w-]*?)='([^']*)'\]", r'[\1="\2"]', suggested_sel)
        confidence = float(parsed.get("confidence", 0.0))

        # When LLM returns null, try candidates and engine hint before accepting "removed"
        if not suggested_sel and curr_html:
            try:
                from bs4 import BeautifulSoup
                _fallback_soup = BeautifulSoup(curr_html, "lxml")
                # Try best investigator candidate first
                for cand in candidates:
                    cand_sel = cand.get("selector", "")
                    if cand_sel:
                        _cand_matches = _fallback_soup.select(cand_sel)
                        if _cand_matches:
                            suggested_sel = cand_sel
                            confidence = cand["confidence"]
                            parsed["suggested_code"] = cand.get("html")
                            parsed["root_cause"] = parsed.get("root_cause", "class changed")
                            parsed["fix_explanation"] = (
                                f"LLM reported element removed but engine found match: {cand.get('reason', '')}"
                            )
                            self.logger.info(
                                "[Healer] LLM returned null for %r but engine candidate %r validates — using it",
                                selector, cand_sel,
                            )
                            break
                # If still null, try engine hint from compare_service
                if not suggested_sel:
                    engine_hint = ctx.get("engine_hint_selector")
                    if engine_hint:
                        _hint_matches = _fallback_soup.select(engine_hint)
                        if _hint_matches:
                            suggested_sel = engine_hint
                            confidence = max(0.65, float(ctx.get("engine_hint_confidence", 0.65) or 0.65))
                            parsed["suggested_code"] = ctx.get("engine_hint_html")
                            parsed["root_cause"] = parsed.get("root_cause", "class changed")
                            parsed["fix_explanation"] = "Engine hint validated in current HTML."
                            self.logger.info(
                                "[Healer] LLM returned null for %r but engine hint %r validates — using it",
                                selector, engine_hint,
                            )
            except Exception as exc:
                self.logger.warning("[Healer] Fallback validation error for %r: %s", selector, exc)

        if not suggested_sel:
            confidence = 0.0

        # ── Post-LLM validation: reject hallucinated selectors ────────────────
        if suggested_sel and curr_html:
            try:
                from bs4 import BeautifulSoup, Tag as _ValTag
                _soup = BeautifulSoup(curr_html, "lxml")
                _matches = _soup.select(suggested_sel)
                use_engine = False

                if not _matches:
                    self.logger.warning(
                        "[Healer] LLM selector=%r has 0 matches for %r — falling back to engine",
                        suggested_sel, selector,
                    )
                    use_engine = True
                elif candidates:
                    # Semantic check: does the LLM's match have similar text/tag to the prev element?
                    prev_text = ""
                    prev_el_html = ctx.get("prev_element", "")
                    if prev_el_html:
                        _prev_parsed = BeautifulSoup(prev_el_html, "lxml")
                        _prev_tag = _prev_parsed.find(True)
                        if isinstance(_prev_tag, _ValTag):
                            prev_text = _prev_tag.get_text(strip=True)[:60].lower()
                    llm_text = _matches[0].get_text(strip=True)[:60].lower() if _matches else ""
                    best_cand = candidates[0]
                    best_cand_sel = best_cand["selector"]
                    # If the LLM's match has completely different text than the original element
                    # AND the engine candidate exists and is different from the LLM suggestion,
                    # prefer the engine candidate
                    if (
                        prev_text
                        and llm_text
                        and prev_text != llm_text
                        and best_cand_sel != suggested_sel
                    ):
                        _cand_matches = _soup.select(best_cand_sel)
                        if _cand_matches:
                            cand_text = _cand_matches[0].get_text(strip=True)[:60].lower()
                            if cand_text == prev_text or not cand_text:
                                self.logger.warning(
                                    "[Healer] LLM selector=%r targets wrong element (text=%r vs prev=%r) — using engine candidate %r",
                                    suggested_sel, llm_text[:30], prev_text[:30], best_cand_sel,
                                )
                                use_engine = True

                if use_engine:
                    if candidates:
                        best = candidates[0]
                        suggested_sel = best["selector"]
                        confidence = best["confidence"]
                        parsed["suggested_code"] = best.get("html")
                        parsed["root_cause"] = best.get("reason", "unknown")
                        parsed["fix_explanation"] = f"Engine candidate used: {best.get('reason', '')}"
                    else:
                        engine_hint = ctx.get("engine_hint_selector")
                        if engine_hint:
                            _hint_matches = _soup.select(engine_hint)
                            if _hint_matches:
                                suggested_sel = engine_hint
                                confidence = 0.70
                                parsed["fix_explanation"] = "Engine hint used."
                            else:
                                suggested_sel = None
                                confidence = 0.0
                        else:
                            suggested_sel = None
                            confidence = 0.0
            except Exception as exc:
                self.logger.warning("[Healer] Post-LLM validation error: %s", exc)

        return {
            "original_selector": selector,
            "suggested_selector": suggested_sel,
            "suggested_code": parsed.get("suggested_code") or None,
            "root_cause": parsed.get("root_cause", "unknown"),
            "confidence": confidence,
            "fix_explanation": parsed.get("fix_explanation", ""),
            "test_diagnostic": parsed.get("test_diagnostic"),
            "evidence": parsed.get("evidence"),
            "model_used": model_used,
            "llm_failed": False,
        }

    def _fallback_result(self, ctx: dict, exc: Exception) -> dict:
        """Return engine hint as fallback when LLM is unavailable."""
        return {
            "original_selector": ctx["original_selector"],
            "suggested_selector": ctx.get("engine_hint_selector") or None,
            "suggested_code": ctx.get("engine_hint_html") or None,
            "root_cause": "unknown",
            "confidence": 0.0,
            "fix_explanation": f"LLM unavailable ({exc}); using rule-engine hint.",
            "test_diagnostic": None,
            "model_used": None,
            "llm_failed": True,
        }


def _build_curr_html_context(curr_html: str, max_chars: int = 4000) -> str:
    """Extract a compact summary of all elements with stable attributes from current HTML."""
    try:
        from bs4 import BeautifulSoup, Tag
        soup = BeautifulSoup(curr_html, "lxml")
    except Exception:
        return curr_html[:max_chars]

    parts: list[str] = []
    seen: set[int] = set()

    for el in soup.find_all(True):
        if not isinstance(el, Tag) or id(el) in seen:
            continue
        attrs = el.attrs or {}
        el_id = attrs.get("id", "")
        if isinstance(el_id, list):
            el_id = " ".join(el_id)
        el_id = el_id.strip()
        el_testid = attrs.get("data-testid", "")
        if isinstance(el_testid, list):
            el_testid = " ".join(el_testid)
        el_testid = el_testid.strip()
        el_aria = attrs.get("aria-label", "")
        if isinstance(el_aria, list):
            el_aria = " ".join(el_aria)
        el_aria = el_aria.strip()
        el_name = attrs.get("name", "")
        if isinstance(el_name, list):
            el_name = " ".join(el_name)
        el_name = el_name.strip()

        if el_id or el_testid or el_aria or (el_name and el.name in ("input", "select", "textarea", "button")):
            seen.add(id(el))
            snippet = str(el)[:300]
            parts.append(snippet)

    if not parts:
        body = soup.find("body")
        return str(body)[:max_chars] if body else curr_html[:max_chars]

    combined = "\n".join(parts)
    return combined[:max_chars]
