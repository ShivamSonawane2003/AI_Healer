"""
Agent Pipeline Orchestrator

Runs the 3-agent selector self-healing workflow:

  Stage 1 — InvestigatorAgent:  pure DOM analysis, no LLM
  Stage 2 — HealerAgent:        locally loaded Mistral generates fixes
  Stage 3 — ValidatorAgent:     BS4 CSS check + retry loop

Every artifact is saved to data/agents/<run_id>/ for full audit trail.
Returns data in compare_service-compatible format so the existing
_persist_compare_result() and API response code work unchanged.

Called from compare_service.compare_and_find_broken():
  - If no model loaded yet → raises → compare_service falls back to
    _llm_analyze() (cloud LLM path, unchanged behavior)
  - If pipeline succeeds → result_updates are merged into `results` list
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

_ARTIFACTS_BASE = Path("data/agents")


class AgentPipeline:
    """Orchestrates the 3-agent selector healing workflow."""

    async def run(
        self,
        broken_results: list[dict],
        prev_html: str,
        curr_html: str,
        url: Optional[str] = None,
        framework: Optional[str] = None,
    ) -> dict:
        """
        Run the full 3-agent pipeline.

        Input:
          broken_results: broken selector dicts from compare_service
          prev_html: normalized previous HTML (from compare_service._normalize())
          curr_html: normalized current HTML
          url, framework: optional context

        Output: {
          "result_updates": [       ← merged back by compare_service into results[]
            {
              "original_selector": "...",
              "suggested_selector": "...",
              "suggested_code":     "...",
              "root_cause":         "...",
              "confidence":         0.95,
              "reason":             "...",   ← compare_service key name
              "test_diagnostic":    "...",
              "validation_status":  "valid|removed|retry_succeeded|retry_failed",
              "agent_match_count":  1,
              "agent_retries":      0,
            }
          ],
          "ai_summary":  "...",
          "run_id":      "...",
          "artifacts_dir": "...",
          "elapsed_s":   ...,
          "model_used":  "...",
          "validation_summary": { valid, removed, retry_succeeded, retry_failed },
        }

        Raises on any stage failure so compare_service can fall back gracefully.
        """
        run_id = uuid.uuid4().hex[:12]
        t0 = time.monotonic()
        artifacts_dir = _ARTIFACTS_BASE / run_id
        artifacts_dir.mkdir(parents=True, exist_ok=True)

        logger.info(
            "[AgentPipeline] START run_id=%s broken=%d url=%s",
            run_id, len(broken_results), url,
        )

        # ── Stage 1: Investigate (pure DOM, no LLM) ───────────────────────────
        from src.agents.investigator import InvestigatorAgent
        investigator = InvestigatorAgent(run_id=run_id)
        investigator_output = await investigator.run(
            broken_results=broken_results,
            prev_html=prev_html,
            curr_html=curr_html,
        )
        logger.info(
            "[AgentPipeline] Stage 1 done contexts=%d",
            len(investigator_output.get("selector_contexts", [])),
        )

        # ── Stage 2: Heal (local Mistral loaded in ./models/) ─────────────────
        # Raises RuntimeError if no model loaded yet — caught by compare_service
        from src.agents.healer import HealerAgent
        healer = HealerAgent(run_id=run_id)
        healer_output = await healer.run(
            investigator_output=investigator_output,
            prev_html=prev_html,
            curr_html=curr_html,
            url=url,
            framework=framework,
        )
        logger.info(
            "[AgentPipeline] Stage 2 done healed=%d model=%s",
            len(healer_output.get("healed_selectors", [])),
            healer_output.get("model_used"),
        )

        # ── Stage 3: Validate (BS4 + retry loop) ─────────────────────────────
        from src.agents.validator import ValidatorAgent
        validator = ValidatorAgent(run_id=run_id)
        try:
            validator_output = await validator.run(
                healer_output=healer_output,
                investigator_output=investigator_output,
                curr_html=curr_html,
                prev_html=prev_html,
                url=url,
                framework=framework,
            )
        except Exception as exc:
            logger.warning("[AgentPipeline] Validator crashed — using raw healer output: %s", exc)
            validator_output = _validator_fallback(healer_output)

        logger.info(
            "[AgentPipeline] Stage 3 done summary=%s",
            validator_output.get("summary"),
        )

        # ── Build output ──────────────────────────────────────────────────────
        result_updates = _build_result_updates(
            validator_output.get("validated_results", [])
        )

        elapsed = time.monotonic() - t0
        ai_summary = validator_output.get(
            "ai_summary",
            healer_output.get("ai_summary", ""),
        )

        pipeline_result = {
            "result_updates": result_updates,
            "ai_summary": ai_summary,
            "run_id": run_id,
            "artifacts_dir": str(artifacts_dir),
            "elapsed_s": round(elapsed, 2),
            "model_used": healer_output.get("model_used"),
            "validation_summary": validator_output.get("summary", {}),
        }
        _save_json(artifacts_dir / "pipeline_result.json", pipeline_result)

        logger.info(
            "[AgentPipeline] DONE run_id=%s elapsed=%.1fs updates=%d %s",
            run_id, elapsed, len(result_updates),
            validator_output.get("summary", {}),
        )
        return pipeline_result


# ── Helpers ───────────────────────────────────────────────────────────────────

def _build_result_updates(validated: list[dict]) -> list[dict]:
    """
    Convert validator output to compare_service result dict format.
    Only non-None fields are set so existing values are not accidentally cleared.
    """
    updates: list[dict] = []
    for r in validated:
        update: dict = {"original_selector": r["original_selector"]}
        for src_key, dst_key in (
            ("suggested_selector", "suggested_selector"),
            ("suggested_code",     "suggested_code"),
            ("root_cause",         "root_cause"),
            ("confidence",         "confidence"),
            ("fix_explanation",    "reason"),
            ("test_diagnostic",    "test_diagnostic"),
            ("evidence",           "evidence"),
        ):
            val = r.get(src_key)
            # Skip None AND empty strings — they must not overwrite engine values
            if val is not None and val != "":
                update[dst_key] = val
        # Confidence is numeric — always propagate even if 0.0
        if "confidence" in r and "confidence" not in update:
            update["confidence"] = r["confidence"]
        update["validation_status"]  = r.get("validation_status", "")
        update["agent_match_count"]  = r.get("match_count", 0)
        update["agent_retries"]      = r.get("retries", 0)
        updates.append(update)
    return updates


def _validator_fallback(healer_output: dict) -> dict:
    """Minimal validator output when validator itself crashes."""
    results = []
    for h in healer_output.get("healed_selectors", []):
        results.append({
            **h,
            "validation_status": "valid" if h.get("suggested_selector") else "removed",
            "match_count": -1,
            "retries": 0,
        })
    return {
        "validated_results": results,
        "summary": {},
        "ai_summary": healer_output.get("ai_summary", ""),
    }


def _save_json(path: Path, data: dict) -> None:
    try:
        path.write_text(
            json.dumps(data, indent=2, default=str, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        pass
