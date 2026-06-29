"""
NoiseNodeDetector — LightGBM-backed classifier.
Predicts whether a DOM node should be removed during HTML cleaning.
Loads the trained model from models/noise_node_detector.joblib.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np

from src.config import get_settings
from src.ml.features.node_features import NodeFeatureExtractor, FEATURE_NAMES

logger = logging.getLogger(__name__)

class NoiseNodeDetector:
    """
    Classifies DOM nodes as noise (1) or signal (0).

    Usage:
        detector = NoiseNodeDetector()
        is_noise = detector.predict_node(bs4_tag)
        proba    = detector.predict_proba_node(bs4_tag)
    """

    def __init__(self, model_path: Path | str | None = None) -> None:
        self._path = Path(model_path) if model_path else get_settings().models_path / "noise_node_detector.joblib"
        self._pipeline = None
        self._extractor = NodeFeatureExtractor()
        self._load()

    def _load(self) -> None:
        """Load the trained pipeline from disk."""
        if not self._path.exists():
            logger.warning(
                f"[NoiseNodeDetector] Model not found at {self._path}. "
                "Using rule-based fallback until model is trained."
            )
            return
        try:
            import joblib
            self._pipeline = joblib.load(self._path)
            logger.info(f"[NoiseNodeDetector] Loaded model from {self._path}")
        except Exception as e:
            logger.error(f"[NoiseNodeDetector] Failed to load model: {e}")

    # ── Public API ────────────────────────────────────────────────────────

    def predict_node(self, node: Any) -> int:
        """
        Predict if a node is noise.

        Args:
            node: BeautifulSoup Tag or dict representation.

        Returns:
            1 = noise (remove), 0 = signal (keep)
        """
        if self._pipeline is None:
            return self._rule_fallback(node)
        X = self._extractor.extract(node).reshape(1, -1)
        return int(self._pipeline.predict(X)[0])

    def predict_proba_node(self, node: Any) -> float:
        """Return probability that the node is noise (0.0–1.0)."""
        if self._pipeline is None:
            return float(self._rule_fallback(node))
        X = self._extractor.extract(node).reshape(1, -1)
        return float(self._pipeline.predict_proba(X)[0][1])

    def predict_batch(self, nodes: list[Any]) -> np.ndarray:
        """Predict for a list of nodes. Returns shape (N,) int array."""
        if self._pipeline is None:
            return np.array([self._rule_fallback(n) for n in nodes])
        X = self._extractor.extract_batch(nodes)
        return self._pipeline.predict(X).astype(int)

    def is_loaded(self) -> bool:
        return self._pipeline is not None

    # ── Rule-based fallback ───────────────────────────────────────────────

    @staticmethod
    def _rule_fallback(node: Any) -> int:
        """Quick heuristic used when model is not available."""
        _NOISE_TAGS = {"script", "style", "noscript", "iframe", "meta", "link", "svg", "canvas", "template"}
        if isinstance(node, dict):
            tag = node.get("tag", "").lower()
            attrs = node.get("attributes", {})
        else:
            try:
                tag = node.name.lower() if node.name else ""
                attrs = dict(node.attrs) if hasattr(node, "attrs") else {}
            except Exception:
                return 0

        if tag in _NOISE_TAGS:
            return 1
        cls_str = " ".join(attrs.get("class", [])) if isinstance(attrs.get("class"), list) else str(attrs.get("class", ""))
        if any(kw in cls_str.lower() for kw in ["ad-", "ads ", "advertisement", "hidden", "d-none", "sr-only"]):
            return 1
        if attrs.get("aria-hidden") == "true":
            return 1
        return 0
