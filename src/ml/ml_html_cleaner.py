"""
ML-Powered HTML Cleaner.

Wraps the three trained models into a single pipeline that:
  1. Parses raw HTML
  2. Scores every node with HtmlCleanerScorer (relevance)
  3. Removes nodes flagged as noise by NoiseNodeDetector
  4. Strips dynamic ids/classes from the output using DynamicIdDetector
  5. Returns a cleaned HTML string optimized for selector analysis
"""

from __future__ import annotations

import logging
from typing import Any

from bs4 import BeautifulSoup, Tag, NavigableString

logger = logging.getLogger(__name__)


class MLHtmlCleaner:
    """
    Production HTML cleaner powered by three trained ML models.

    Usage:
        cleaner = MLHtmlCleaner()
        clean_html = cleaner.clean(raw_html)
    """

    def __init__(
        self,
        noise_threshold: float = 0.5,
        relevance_threshold: float = 0.35,
        strip_dynamic_ids: bool = True,
    ) -> None:
        self._noise_threshold = noise_threshold
        self._relevance_threshold = relevance_threshold
        self._strip_dynamic_ids = strip_dynamic_ids

        # Lazy-load models (import only when needed so FastAPI startup is fast)
        self._noise_detector = None
        self._id_detector = None
        self._cleaner_scorer = None

    def _ensure_loaded(self) -> None:
        """Load models on first call."""
        if self._noise_detector is None:
            from src.ml.models.noise_node_detector import NoiseNodeDetector
            from src.ml.models.dynamic_id_detector import DynamicIdDetector
            from src.ml.models.html_cleaner_scorer import HtmlCleanerScorer
            self._noise_detector = NoiseNodeDetector()
            self._id_detector = DynamicIdDetector()
            self._cleaner_scorer = HtmlCleanerScorer(threshold=self._relevance_threshold)
            logger.info(
                f"[MLHtmlCleaner] Models loaded — "
                f"noise={self._noise_detector.is_loaded()} "
                f"id={self._id_detector.is_loaded()} "
                f"cleaner={self._cleaner_scorer.is_loaded()}"
            )

    # ── Public API ────────────────────────────────────────────────────────

    def clean(self, raw_html: str) -> str:
        """
        Full ML-powered HTML cleaning pipeline.

        Steps:
          1. Parse HTML with lxml
          2. Remove noise nodes (ads, scripts, hidden elements)
          3. Remove irrelevant structural nodes
          4. Optionally strip dynamic auto-generated id/class values
          5. Return cleaned HTML string

        Args:
            raw_html: Raw page HTML (may include scripts, ads, etc.)

        Returns:
            Cleaned HTML string with noise removed.
        """
        self._ensure_loaded()

        soup = BeautifulSoup(raw_html, "lxml")

        # Step 1: Remove hard-coded noise tags (always safe, no ML needed)
        _ALWAYS_REMOVE = ["script", "style", "noscript", "meta", "link", "base",
                          "template", "slot", "amp-analytics", "amp-pixel"]
        for tag_name in _ALWAYS_REMOVE:
            for tag in soup.find_all(tag_name):
                tag.decompose()

        # Step 2: ML noise detection — traverse all remaining tags
        all_tags = list(soup.find_all(True))
        noise_count = 0
        
        # Don't delete root tags ever
        _ROOT_TAGS = {"html", "head", "body", "title"}
        
        for tag in all_tags:
            if not tag.parent or tag.name in _ROOT_TAGS:
                continue
            try:
                noise_prob = self._noise_detector.predict_proba_node(tag)
                if noise_prob >= self._noise_threshold:
                    tag.decompose()
                    noise_count += 1
            except Exception as exc:
                logger.debug("[MLHtmlCleaner] Noise scoring skipped for %s: %s", tag.name, exc)

        logger.debug(f"[MLHtmlCleaner] Removed {noise_count} noise nodes")

        # Step 3: Remove nodes the trained cleaner scorer marks as irrelevant
        relevance_count = 0
        for tag in list(soup.find_all(True)):
            if not tag.parent or tag.name in _ROOT_TAGS:
                continue
            try:
                relevance = self._cleaner_scorer.score_node(tag)
                if relevance < self._relevance_threshold:
                    tag.decompose()
                    relevance_count += 1
            except Exception as exc:
                logger.debug("[MLHtmlCleaner] Relevance scoring skipped for %s: %s", tag.name, exc)

        logger.debug(f"[MLHtmlCleaner] Removed {relevance_count} low-relevance nodes")

        # Step 4: Strip dynamic id/class attributes
        if self._strip_dynamic_ids:
            stripped_count = 0
            for tag in soup.find_all(True):
                try:
                    attrs = tag.attrs

                    # Check and strip dynamic id
                    if "id" in attrs:
                        id_val = attrs["id"]
                        if isinstance(id_val, list):
                            id_val = " ".join(id_val)
                        if self._id_detector.predict_id(id_val):
                            del tag["id"]
                            stripped_count += 1

                    # Check and strip dynamic classes
                    if "class" in attrs:
                        classes = attrs["class"]
                        if isinstance(classes, str):
                            classes = classes.split()
                        stable_classes = [
                            c for c in classes
                            if not self._id_detector.predict_id(c)
                        ]
                        if len(stable_classes) < len(classes):
                            stripped_count += (len(classes) - len(stable_classes))
                            if stable_classes:
                                tag["class"] = stable_classes
                            else:
                                del tag["class"]
                except Exception as exc:
                    logger.debug("[MLHtmlCleaner] Dynamic stripping skipped for %s: %s", tag.name, exc)

            logger.debug(f"[MLHtmlCleaner] Stripped {stripped_count} dynamic id/class values")

        # Step 5: Return as string (body content only, if available)
        body = soup.find("body")
        cleaned = str(body) if body else str(soup)

        logger.info(
            f"[MLHtmlCleaner] Cleaning done — "
            f"input={len(raw_html)} chars -> output={len(cleaned)} chars "
            f"({100*(1 - len(cleaned)/max(len(raw_html), 1)):.1f}% reduction)"
        )
        return cleaned

    def get_model_status(self) -> dict[str, bool]:
        """Return whether each model is loaded from disk (True) or using fallback."""
        self._ensure_loaded()
        return {
            "noise_node_detector": self._noise_detector.is_loaded(),
            "dynamic_id_detector": self._id_detector.is_loaded(),
            "html_cleaner_scorer": self._cleaner_scorer.is_loaded(),
        }
