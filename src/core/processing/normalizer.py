"""
HTML/JSX Normalization — ML-powered cleaning pipeline.

Two-tier approach:
  Tier 1 (regex/rules) — fast, zero-dependency
    - Strip comments, compress whitespace, remove empty lines

  Tier 2 (ML) — model-powered, used when models are on disk
    - NoiseNodeDetector  → removes ad/tracker/hidden nodes
    - DynamicIdDetector  → strips auto-generated id/class values
    - HtmlCleanerScorer  → keeps only selector-relevant nodes
"""

from __future__ import annotations

import logging
import re
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


class Normalizer:
    """
    Normalizes raw HTML/JSX to a stable, clean format.

    Usage:
        n = Normalizer()
        clean = n.normalize(raw_html, file_type="html")        # rule-based only
        clean = n.normalize_with_ml(raw_html)                   # full ML pipeline
    """

    def __init__(self) -> None:
        self.comment_regex = re.compile(r"<!--.*?-->", flags=re.DOTALL)
        self.jsx_comment_regex = re.compile(r"\{\s*/\*.*?\*/\s*\}", flags=re.DOTALL)
        self.multi_space_regex = re.compile(r"\s+")
        self.empty_lines_regex = re.compile(r"\n\s*\n")
        self.uuid_regex = re.compile(
            r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
            flags=re.IGNORECASE,
        )
        self.hex_regex = re.compile(r"[0-9a-f]{8,}", flags=re.IGNORECASE)
        self.dynamic_suffix_regex = re.compile(r"[-_][a-z0-9]{4,12}$", flags=re.IGNORECASE)

        # Lazy-loaded ML cleaner
        self._ml_cleaner = None

    # ── Tier 1: Rule-based normalization (always available) ─────────────────

    def normalize(self, content: str, file_type: str = "html") -> str:
        """
        Fast rule-based normalization.

        Steps:
          1. Strip HTML / JSX comments
          2. Compress internal whitespace
          3. Drop empty lines

        Args:
            content:   Raw HTML/JSX string.
            file_type: "html", "jsx", "tsx", etc.

        Returns:
            Cleaned string — no ML required.
        """
        if not content:
            return ""

        normalized = content

        # 1. Remove comments
        if file_type in ("jsx", "tsx"):
            normalized = self.jsx_comment_regex.sub("", normalized)
        else:
            normalized = self.comment_regex.sub("", normalized)

        # 2. Compress spaces but preserve meaningful line breaks
        lines = normalized.splitlines()
        cleaned_lines = []
        for line in lines:
            cleaned = line.strip()
            if cleaned:
                cleaned = self.multi_space_regex.sub(" ", cleaned)
                cleaned_lines.append(cleaned)

        return "\n".join(cleaned_lines)

    def remove_script_and_style(self, content: str) -> str:
        """Strip <script> and <style> tags aggressively."""
        script_re = re.compile(r"<script.*?>.*?</script>", flags=re.IGNORECASE | re.DOTALL)
        style_re  = re.compile(r"<style.*?>.*?</style>",  flags=re.IGNORECASE | re.DOTALL)
        content = script_re.sub("", content)
        content = style_re.sub("", content)
        return content

    # ── Tier 2: ML-powered normalization (model-dependent) ──────────────────

    def normalize_with_ml(
        self,
        content: str,
        file_type: str = "html",
        noise_threshold: float = 0.5,
        relevance_threshold: float = 0.35,
        strip_dynamic_ids: bool = True,
    ) -> str:
        """
        Full ML-powered HTML cleaning pipeline.

        1. Apply rule-based normalization (Tier 1)
        2. Load MLHtmlCleaner if not already loaded
        3. Run NoiseNodeDetector → remove ad/tracker/hidden nodes
        4. Run DynamicIdDetector → strip auto-generated id/class values
        5. Return cleaned HTML optimized for selector extraction

        Falls back to rule-based if models are not available.

        Args:
            content:              Raw HTML string.
            file_type:            File type hint.
            noise_threshold:      Prob threshold for noise removal (default 0.5).
            relevance_threshold:  Prob threshold for keeping nodes (default 0.35).
            strip_dynamic_ids:    Whether to strip auto-generated ids/classes.

        Returns:
            Cleaned HTML string.
        """
        if not content:
            return ""

        # Always run tier-1 first
        rule_cleaned = self.normalize(content, file_type)

        # Only run ML for HTML content
        if file_type not in ("html",):
            return rule_cleaned

        try:
            cleaner = self._get_ml_cleaner(noise_threshold, relevance_threshold, strip_dynamic_ids)
            ml_cleaned = cleaner.clean(rule_cleaned)

            status = cleaner.get_model_status()
            all_loaded = all(status.values())
            logger.debug(
                f"[Normalizer] ML cleaning done — "
                f"models={'all loaded' if all_loaded else 'some using fallback'} | "
                f"input={len(rule_cleaned)} -> output={len(ml_cleaned)} chars"
            )
            return self._postprocess_stable_html(ml_cleaned)

        except Exception as exc:
            logger.warning(
                f"[Normalizer] ML cleaning failed, falling back to rule-based: {exc}"
            )
            return self._postprocess_stable_html(rule_cleaned)

    def get_ml_model_status(self) -> dict[str, bool]:
        """
        Check which ML models are loaded from disk vs. using fallback heuristics.

        Returns:
            Dict mapping model_name → is_loaded_from_disk (bool)
        """
        try:
            cleaner = self._get_ml_cleaner()
            return cleaner.get_model_status()
        except Exception:
            return {
                "noise_node_detector": False,
                "dynamic_id_detector": False,
                "html_cleaner_scorer": False,
            }

    # ── Private ──────────────────────────────────────────────────────────────

    def _get_ml_cleaner(
        self,
        noise_threshold: float = 0.5,
        relevance_threshold: float = 0.35,
        strip_dynamic_ids: bool = True,
    ):
        """Return (or lazily create) the MLHtmlCleaner singleton."""
        if self._ml_cleaner is None:
            from src.ml.ml_html_cleaner import MLHtmlCleaner
            self._ml_cleaner = MLHtmlCleaner(
                noise_threshold=noise_threshold,
                relevance_threshold=relevance_threshold,
                strip_dynamic_ids=strip_dynamic_ids,
            )
        return self._ml_cleaner

    def _postprocess_stable_html(self, html: str) -> str:
        """Strip dynamic attributes and values after ML cleaning."""
        soup = BeautifulSoup(html, "lxml")
        for tag in soup.find_all(True):
            for attr in list(tag.attrs):
                attr_name = attr.lower()
                if attr_name.startswith("data-react") or attr_name.startswith("data-v-"):
                    del tag.attrs[attr]
                    continue
                value = tag.attrs.get(attr)
                value_text = " ".join(value) if isinstance(value, list) else str(value)
                if attr_name == "id" and self._is_dynamic_value(value_text):
                    del tag.attrs[attr]
                elif attr_name == "class":
                    classes = value if isinstance(value, list) else value_text.split()
                    stable_classes = [item for item in classes if not self._is_dynamic_value(str(item))]
                    if stable_classes:
                        tag.attrs[attr] = stable_classes
                    else:
                        del tag.attrs[attr]
        body = soup.find("body")
        cleaned = str(body) if body else str(soup)
        return self.normalize(cleaned, "html")

    def _is_dynamic_value(self, value: str) -> bool:
        """Return true when an attribute value looks generated."""
        return bool(
            self.uuid_regex.search(value)
            or self.hex_regex.search(value)
            or self.dynamic_suffix_regex.search(value)
            or re.search(r"\d{4,}", value)
        )
