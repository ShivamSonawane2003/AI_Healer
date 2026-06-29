"""
HtmlCleanerScorer — LightGBM-backed HTML relevance classifier.
Scores each DOM node for relevance to selector extraction.
Used in the ML-powered HTML cleaning pipeline.
Loads the trained model from models/html_cleaner_scorer.joblib.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np

from src.ml.features.node_features import NodeFeatureExtractor, FEATURE_NAMES
from src.config import get_settings

logger = logging.getLogger(__name__)

class HtmlCleanerScorer:
    """
    Scores HTML nodes for relevance to UI automation selector extraction.

    Returns:
        score: float 0.0 – 1.0  (higher = more relevant, keep it)
        label: int 0 or 1        (binarized at threshold 0.5)

    Usage:
        scorer = HtmlCleanerScorer()
        score  = scorer.score_node(bs4_tag)
        keep   = scorer.predict_node(bs4_tag)
    """

    def __init__(self, model_path: Path | str | None = None, threshold: float = 0.5) -> None:
        self._path = Path(model_path) if model_path else get_settings().models_path / "html_cleaner_scorer.joblib"
        self._threshold = threshold
        self._pipeline = None
        self._extractor = NodeFeatureExtractor()
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            logger.warning(f"[HtmlCleanerScorer] Model not found at {self._path}. Using heuristic fallback.")
            return
        try:
            import joblib
            self._pipeline = joblib.load(self._path)
            logger.info(f"[HtmlCleanerScorer] Loaded model from {self._path}")
        except Exception as e:
            logger.error(f"[HtmlCleanerScorer] Failed to load model: {e}")

    # ── Public API ────────────────────────────────────────────────────────

    def score_node(self, node: Any) -> float:
        """
        Return relevance probability (0.0 = remove, 1.0 = keep).

        Args:
            node: BeautifulSoup Tag or dict.

        Returns:
            float in [0.0, 1.0]
        """
        if self._pipeline is None:
            return self._heuristic_score(node)
        X = self._extractor.extract(node).reshape(1, -1)
        return float(self._pipeline.predict_proba(X)[0][1])

    def predict_node(self, node: Any) -> int:
        """
        Binary keep/remove decision.

        Returns:
            1 = keep, 0 = remove
        """
        return 1 if self.score_node(node) >= self._threshold else 0

    def score_batch(self, nodes: list[Any]) -> np.ndarray:
        """Score a batch of nodes. Returns shape (N,) float array."""
        if self._pipeline is None:
            return np.array([self._heuristic_score(n) for n in nodes])
        X = self._extractor.extract_batch(nodes)
        return self._pipeline.predict_proba(X)[:, 1]

    def filter_nodes(self, nodes: list[Any], threshold: float | None = None) -> list[Any]:
        """
        Filter a list of nodes, returning only those worth keeping.

        Args:
            nodes: List of BS4 Tags or dicts.
            threshold: Override instance threshold.

        Returns:
            Filtered list of nodes.
        """
        t = threshold if threshold is not None else self._threshold
        scores = self.score_batch(nodes)
        return [n for n, s in zip(nodes, scores) if s >= t]

    def is_loaded(self) -> bool:
        return self._pipeline is not None

    # ── Heuristic fallback ────────────────────────────────────────────────

    @staticmethod
    def _heuristic_score(node: Any) -> float:
        """Structural heuristic when model is not available."""
        _HIGH_VALUE_TAGS = {"form", "input", "button", "a", "select", "textarea", "nav", "main", "article", "table", "th", "td"}
        _NO_VALUE_TAGS   = {"script", "style", "noscript", "svg", "iframe", "meta", "link", "canvas"}

        if isinstance(node, dict):
            tag = node.get("tag", "").lower()
            attrs = node.get("attributes", {})
            text = node.get("text", "") or ""
        else:
            try:
                tag = node.name.lower() if node.name else ""
                attrs = dict(node.attrs) if hasattr(node, "attrs") else {}
                text = node.get_text(strip=True) if hasattr(node, "get_text") else ""
            except Exception:
                return 0.3

        if tag in _NO_VALUE_TAGS:
            return 0.05

        score = 0.3

        if tag in _HIGH_VALUE_TAGS:
            score += 0.3
        if attrs.get("id"):
            score += 0.1
        if any(k in attrs for k in ["data-testid", "data-cy", "aria-label", "role"]):
            score += 0.2
        if text and len(text.split()) >= 2:
            score += 0.1
        if attrs.get("aria-hidden") == "true":
            score -= 0.3
        cls = " ".join(attrs.get("class", [])) if isinstance(attrs.get("class"), list) else str(attrs.get("class", ""))
        if any(kw in cls.lower() for kw in ["hidden", "d-none", "sr-only", "ad-", "advertisement"]):
            score -= 0.25

        return float(np.clip(score, 0.0, 1.0))
