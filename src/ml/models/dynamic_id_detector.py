"""
DynamicIdDetector — XGBoost-backed classifier.
Predicts whether an HTML id/class attribute is auto-generated (dynamic)
and therefore unstable as an automation selector.
Loads the trained model from models/dynamic_id_detector.joblib.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import numpy as np

from src.config import get_settings
from src.ml.features.node_features import NodeFeatureExtractor, FEATURE_NAMES

logger = logging.getLogger(__name__)

# Extra ID-specific feature columns (mirrors training script)
_EXTRA_COLS = ["id_value_len", "id_digit_count", "id_has_long_hex", "id_has_4plus_digits", "id_has_underscore_hash"]
_FEATURE_COLS = FEATURE_NAMES + _EXTRA_COLS


class DynamicIdDetector:
    """
    Classifies HTML id/class values as dynamic (1) or stable (0).

    Usage:
        det = DynamicIdDetector()
        is_dyn = det.predict_id("Button__primary__3xKyz")   # → 1
        is_dyn = det.predict_id("login-submit-btn")          # → 0
    """

    def __init__(self, model_path: Path | str | None = None) -> None:
        self._path = Path(model_path) if model_path else get_settings().models_path / "dynamic_id_detector.joblib"
        self._pipeline = None
        self._extractor = NodeFeatureExtractor()
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            logger.warning(f"[DynamicIdDetector] Model not found at {self._path}. Using regex fallback.")
            return
        try:
            import joblib
            self._pipeline = joblib.load(self._path)
            logger.info(f"[DynamicIdDetector] Loaded model from {self._path}")
        except Exception as e:
            logger.error(f"[DynamicIdDetector] Failed to load model: {e}")

    # ── Public API ────────────────────────────────────────────────────────

    def predict_id(self, id_value: str) -> int:
        """
        Predict if an id/class value is dynamically generated.

        Args:
            id_value: The id or class string to evaluate.

        Returns:
            1 = dynamic (unstable), 0 = stable
        """
        if self._pipeline is None:
            return self._regex_fallback(id_value)
        X = self._build_feature_vector(id_value)
        return int(self._pipeline.predict(X)[0])

    def predict_proba_id(self, id_value: str) -> float:
        """Return probability that the id is dynamic (0.0–1.0)."""
        if self._pipeline is None:
            return float(self._regex_fallback(id_value))
        X = self._build_feature_vector(id_value)
        return float(self._pipeline.predict_proba(X)[0][1])

    def predict_node(self, node: Any) -> int:
        """Predict using a full node dict or BeautifulSoup tag."""
        d = self._extractor._to_dict(node)
        attrs = d.get("attributes", {})
        id_val = attrs.get("id", "")
        cls_val = attrs.get("class", "")
        # Check ID first, then class
        if id_val and self.predict_id(id_val):
            return 1
        if cls_val:
            for cls in cls_val.split():
                if self.predict_id(cls):
                    return 1
        return 0

    def is_loaded(self) -> bool:
        return self._pipeline is not None

    # ── Feature builder ───────────────────────────────────────────────────

    def _build_feature_vector(self, id_value: str) -> np.ndarray:
        """Build the 40-dimensional feature vector for a single id string."""
        node = {
            "tag": "div",
            "text": "",
            "attributes": {"id": id_value, "class": ""},
            "children": [],
            "depth": 3,
            "siblings": 2,
        }
        base_feats = self._extractor.extract(node)  # shape (35,)

        # Extra 5 ID-specific features
        extra = np.array([
            float(len(id_value)),
            float(sum(c.isdigit() for c in id_value)),
            1.0 if re.search(r'[0-9a-f]{6,}', id_value, re.I) else 0.0,
            1.0 if re.search(r'\d{4,}', id_value) else 0.0,
            1.0 if re.search(r'__[A-Z0-9]{3,}', id_value) else 0.0,
        ], dtype=np.float32)

        X = np.concatenate([base_feats, extra]).reshape(1, -1)
        return X

    # ── Regex fallback ────────────────────────────────────────────────────

    @staticmethod
    def _regex_fallback(id_value: str) -> int:
        """Rule-based dynamic ID detection used when model is not available."""
        if not id_value:
            return 0
        patterns = [
            re.compile(r'\d{4,}'),
            re.compile(r'[0-9a-f]{6,}', re.I),
            re.compile(r'[-_][a-z0-9]{4,8}$', re.I),
            re.compile(r'__[A-Z0-9]{3,}'),
            re.compile(r'[a-z]+__[a-z]+__[a-zA-Z0-9]{3,}'),  # CSS modules
        ]
        if len(id_value) > 40:
            return 1
        return int(any(p.search(id_value) for p in patterns))
