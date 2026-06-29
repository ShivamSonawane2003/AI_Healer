"""Selector candidate ranking with trained-model fallback support."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import numpy as np

from src.config import get_settings

logger = logging.getLogger(__name__)


DEFAULT_RANKER_FEATURES = [
    "has_data_testid",
    "has_aria",
    "has_role",
    "has_name",
    "has_dynamic_id",
    "has_nth_child",
    "is_xpath",
    "selector_length",
    "num_attributes",
    "num_classes",
    "num_ids",
    "num_combinators",
    "match_count",
    "is_unique",
    "llm_confidence",
]


class SelectorRanker:
    """Score selector candidates using a trained model or deterministic rules."""

    def __init__(self, model_path: str | Path | None = None) -> None:
        self.settings = get_settings()
        self.models_dir = self.settings.models_path
        self.model_path = Path(model_path) if model_path else self._find_model_path()
        self.model = None
        self.feature_names = self._load_feature_names()
        self._load_model()

    def rank(self, candidates: list[dict[str, Any]], dom_html: str = "") -> list[dict[str, Any]]:
        """Return candidates sorted by descending model or fallback score."""
        scored: list[dict[str, Any]] = []
        for candidate in candidates:
            selector = self._selector(candidate)
            if not selector:
                continue
            features = self.extract_features(candidate, dom_html)
            score = self._score_features(features)
            ranked_candidate = dict(candidate)
            ranked_candidate.setdefault("new_selector", selector)
            ranked_candidate["rank_score"] = score
            ranked_candidate["final_score"] = score
            ranked_candidate["features"] = features
            scored.append(ranked_candidate)
        scored.sort(key=lambda item: item["final_score"], reverse=True)
        return scored

    def extract_features(self, candidate: dict[str, Any], dom_html: str = "") -> dict[str, float]:
        """Extract ranker features using the trained feature contract."""
        selector = self._selector(candidate)
        llm_confidence = float(candidate.get("llm_confidence", candidate.get("confidence", 0.5)) or 0.5)
        match_count = float(candidate.get("match_count", 1 if dom_html else 0) or 0)
        base = {
            "has_data_testid": float("data-testid" in selector or "data-test" in selector or "data-cy" in selector),
            "has_aria": float("aria-" in selector),
            "has_role": float("role=" in selector or "[role" in selector),
            "has_name": float("name=" in selector or "[name" in selector),
            "has_dynamic_id": float(bool(re.search(r"#[A-Za-z_-]*\d{4,}[A-Za-z0-9_-]*", selector))),
            "has_nth_child": float(":nth-child" in selector or ":nth-of-type" in selector),
            "is_xpath": float(selector.startswith("/") or selector.startswith("(")),
            "selector_length": float(len(selector)),
            "num_attributes": float(selector.count("[")),
            "num_classes": float(selector.count(".")),
            "num_ids": float(selector.count("#")),
            "num_combinators": float(selector.count(" ") + selector.count(">") + selector.count("+") + selector.count("~")),
            "match_count": match_count,
            "is_unique": float(match_count == 1),
            "llm_confidence": llm_confidence,
        }
        return {name: float(base.get(name, 0.0)) for name in self.feature_names}

    def is_model_loaded(self) -> bool:
        """Return true when a trained ranking artifact is active."""
        return self.model is not None

    def _score_features(self, features: dict[str, float]) -> float:
        """Score features through the model or deterministic fallback."""
        if self.model is None:
            return self._rule_score(features)
        row = np.array([[features[name] for name in self.feature_names]], dtype=np.float32)
        try:
            if hasattr(self.model, "predict_proba"):
                return float(self.model.predict_proba(row)[0][1])
            return float(self.model.predict(row)[0])
        except Exception as exc:
            logger.warning("[SelectorRanker] Model scoring failed; using fallback: %s", exc)
            return self._rule_score(features)

    def _rule_score(self, features: dict[str, float]) -> float:
        """Score selectors with stable-attribute bonuses and dynamic penalties."""
        score = float(features.get("llm_confidence", 0.5))
        score += 0.4 * features.get("has_data_testid", 0.0)
        score += 0.3 * features.get("has_aria", 0.0)
        score += 0.2 * features.get("has_role", 0.0)
        score += 0.15 * features.get("has_name", 0.0)
        score -= 0.5 * features.get("has_dynamic_id", 0.0)
        score -= 0.25 * features.get("has_nth_child", 0.0)
        score -= 0.1 * max(features.get("num_combinators", 0.0) - 2.0, 0.0)
        if features.get("match_count", 1.0) and not features.get("is_unique", 0.0):
            score *= 0.5
        return max(0.0, min(1.0, score))

    def _load_model(self) -> None:
        """Load a trained ranking model if one exists."""
        if not self.model_path or not self.model_path.exists():
            logger.warning("[SelectorRanker] Ranking model missing; using rule-based fallback")
            return
        try:
            import joblib

            self.model = joblib.load(self.model_path)
            booster = getattr(self.model, "get_booster", lambda: None)()
            booster_features = getattr(booster, "feature_names", None)
            if booster_features:
                self.feature_names = list(booster_features)
            logger.info("[SelectorRanker] Loaded ranking model from %s", self.model_path)
        except Exception as exc:
            logger.warning("[SelectorRanker] Ranking model failed to load; using fallback: %s", exc)
            self.model = None

    def _load_feature_names(self) -> list[str]:
        """Load feature names from metadata or use the fallback contract."""
        feature_file = self.models_dir / "feature_names.json"
        if feature_file.exists():
            try:
                data = json.loads(feature_file.read_text(encoding="utf-8"))
                names = data.get("ranker") if isinstance(data, dict) else data
                if names:
                    return [str(name) for name in names]
            except Exception as exc:
                logger.warning("[SelectorRanker] Failed to read feature_names.json: %s", exc)
        return DEFAULT_RANKER_FEATURES.copy()

    def _find_model_path(self) -> Path:
        """Find a supported ranking model artifact in ML_MODELS_DIR."""
        for filename in ("ranker.pkl", "ranker.joblib", "selector_ranker.joblib", "selector_candidate_ranker.joblib"):
            path = self.models_dir / filename
            if path.exists():
                return path
        return self.models_dir / "ranker.pkl"

    @staticmethod
    def _selector(candidate: dict[str, Any]) -> str:
        """Extract the selector string from a candidate."""
        return str(candidate.get("new_selector") or candidate.get("selector") or "").strip()
