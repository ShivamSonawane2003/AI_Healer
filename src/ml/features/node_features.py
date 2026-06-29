"""
Unified Node Feature Extractor for all HTML-cleaning ML models.

Extracts a fixed-size numerical feature vector from an HTML element
(represented as a BeautifulSoup Tag or a plain dict) for use in:

  - NoiseNodeDetector  → should this node be removed?
  - DynamicIdDetector  → is this id/class auto-generated?
  - HtmlCleanerScorer  → relevance score for keeping this node

Feature Vector (35 features):
  DOM Structure (8)   | Text Content (7) | Attributes (10) | Selector-type (10)
"""

from __future__ import annotations

import re
import math
from typing import Any

import numpy as np

# ── Regex patterns ──────────────────────────────────────────────────────────

# Dynamic / auto-generated patterns
_RE_HEX_HASH      = re.compile(r'[0-9a-f]{6,}', re.I)
_RE_DIGITS_4PLUS  = re.compile(r'\d{4,}')
_RE_RANDOM_SUFFIX = re.compile(r'[-_][a-z0-9]{4,8}$', re.I)
_RE_WEBPACK_HASH  = re.compile(r'__[A-Z0-9]{4,}')
_RE_CSS_MODULE    = re.compile(r'[a-z]+_[a-z]+__[a-zA-Z0-9]{4,}')  # BEM + hash

# Noise tag patterns
_NOISE_TAGS = frozenset([
    "script", "style", "noscript", "iframe", "svg", "canvas",
    "meta", "link", "base", "head", "template", "slot",
    "amp-analytics", "amp-pixel",
])
_SEMANTIC_TAGS = frozenset([
    "main", "article", "section", "aside", "nav", "header", "footer",
    "h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "li",
    "table", "thead", "tbody", "tr", "td", "th",
    "form", "input", "button", "select", "textarea", "label",
    "a", "img", "figure", "figcaption", "blockquote", "code", "pre",
])
_INTERACTION_TAGS = frozenset(["a", "button", "input", "select", "textarea", "label"])

# Ad / tracking class patterns
_RE_AD_CLASS     = re.compile(r'\b(ad|ads|advertisement|banner|tracker|pixel|analytics|ga-|gtm-|fb-pixel)\b', re.I)
_RE_HIDDEN_CLASS = re.compile(r'\b(hidden|d-none|invisible|sr-only|visually-hidden|collapse)\b', re.I)

# Stable attribute markers
_STABLE_ATTRS = frozenset(["data-testid", "data-cy", "data-test", "aria-label", "role", "name", "for", "type"])


# ── Feature names (for interpretability) ────────────────────────────────────

FEATURE_NAMES = [
    # DOM structure (8)
    "depth_in_tree",
    "num_children",
    "num_siblings",
    "num_attributes",
    "is_leaf_node",
    "is_semantic_tag",
    "is_interaction_tag",
    "is_noise_tag",
    # Text content (7)
    "has_text",
    "text_length",
    "text_word_count",
    "text_digit_ratio",
    "text_alpha_ratio",
    "text_entropy",
    "has_meaningful_text",
    # Attribute quality (10)
    "has_id",
    "id_is_dynamic",
    "has_class",
    "class_count",
    "class_has_dynamic",
    "has_stable_attr",
    "has_href",
    "has_onclick",
    "has_hidden_attr",
    "has_ad_class",
    # Selector-type hints (10)
    "id_len",
    "id_digit_ratio",
    "id_has_hex",
    "id_has_random_suffix",
    "class_max_len",
    "class_avg_len",
    "class_has_hash",
    "class_has_css_module",
    "class_has_bem",
    "attr_count_stable",
]

assert len(FEATURE_NAMES) == 35, f"Expected 35 features, got {len(FEATURE_NAMES)}"


# ── Main extractor ───────────────────────────────────────────────────────────

class NodeFeatureExtractor:
    """
    Extracts a 35-dimensional feature vector from an HTML node.
    Accepts either a dict representation or a BeautifulSoup Tag.
    """

    def extract(self, node: Any) -> np.ndarray:
        """
        Extract features from a node.

        Args:
            node: dict with keys (tag, text, attributes, children,
                  depth, siblings) OR a BeautifulSoup Tag object.

        Returns:
            np.ndarray of shape (35,) — float32
        """
        d = self._to_dict(node)
        features = (
            self._dom_structure_features(d)
            + self._text_features(d)
            + self._attribute_features(d)
            + self._selector_type_features(d)
        )
        return np.array(features, dtype=np.float32)

    def extract_batch(self, nodes: list[Any]) -> np.ndarray:
        """Extract features for a list of nodes. Returns shape (N, 35)."""
        return np.vstack([self.extract(n) for n in nodes])

    # ── Conversion ────────────────────────────────────────────────────────

    @staticmethod
    def _to_dict(node: Any) -> dict:
        """Normalize different node representations to a flat dict."""
        if isinstance(node, dict):
            return node

        # BeautifulSoup Tag
        try:
            from bs4 import Tag, NavigableString
            if isinstance(node, Tag):
                attrs = dict(node.attrs)
                # Flatten list attrs like class
                flat_attrs = {}
                for k, v in attrs.items():
                    flat_attrs[k] = " ".join(v) if isinstance(v, list) else str(v)

                siblings = list(node.parent.children) if node.parent else []
                siblings = [s for s in siblings if isinstance(s, Tag)]

                return {
                    "tag": node.name or "unknown",
                    "text": node.get_text(separator=" ", strip=True),
                    "attributes": flat_attrs,
                    "children": [c for c in node.children if isinstance(c, Tag)],
                    "depth": _get_depth(node),
                    "siblings": len(siblings),
                }
        except ImportError:
            return {"tag": "unknown", "text": "", "attributes": {}, "children": [], "depth": 0, "siblings": 0}

        return {"tag": "unknown", "text": "", "attributes": {}, "children": [], "depth": 0, "siblings": 0}

    # ── Feature groups ────────────────────────────────────────────────────

    def _dom_structure_features(self, d: dict) -> list[float]:
        tag = (d.get("tag") or "unknown").lower()
        children = d.get("children", [])
        attrs = d.get("attributes", {})

        return [
            float(min(d.get("depth", 0), 30)),          # depth_in_tree (cap at 30)
            float(min(len(children), 50)),               # num_children
            float(min(d.get("siblings", 0), 30)),        # num_siblings
            float(min(len(attrs), 30)),                  # num_attributes
            1.0 if len(children) == 0 else 0.0,          # is_leaf_node
            1.0 if tag in _SEMANTIC_TAGS else 0.0,        # is_semantic_tag
            1.0 if tag in _INTERACTION_TAGS else 0.0,    # is_interaction_tag
            1.0 if tag in _NOISE_TAGS else 0.0,          # is_noise_tag
        ]

    def _text_features(self, d: dict) -> list[float]:
        text = (d.get("text") or "").strip()
        length = len(text)
        words = text.split() if text else []
        digits = sum(1 for c in text if c.isdigit())
        alphas = sum(1 for c in text if c.isalpha())

        return [
            1.0 if text else 0.0,                                           # has_text
            float(min(length, 500)),                                        # text_length
            float(min(len(words), 100)),                                    # text_word_count
            digits / max(length, 1),                                        # text_digit_ratio
            alphas / max(length, 1),                                        # text_alpha_ratio
            _entropy(text),                                                 # text_entropy
            1.0 if len(words) >= 2 and alphas / max(length, 1) > 0.5 else 0.0,  # has_meaningful_text
        ]

    def _attribute_features(self, d: dict) -> list[float]:
        attrs = d.get("attributes", {})
        cls_str = attrs.get("class", "")
        classes = cls_str.split() if cls_str else []
        id_val = attrs.get("id", "")

        return [
            1.0 if id_val else 0.0,                                                 # has_id
            1.0 if id_val and _is_dynamic_id(id_val) else 0.0,                    # id_is_dynamic
            1.0 if classes else 0.0,                                               # has_class
            float(min(len(classes), 20)),                                          # class_count
            1.0 if any(_is_dynamic_class(c) for c in classes) else 0.0,           # class_has_dynamic
            1.0 if any(k in _STABLE_ATTRS for k in attrs) else 0.0,               # has_stable_attr
            1.0 if "href" in attrs else 0.0,                                       # has_href
            1.0 if "onclick" in attrs else 0.0,                                    # has_onclick
            1.0 if _is_hidden(attrs, cls_str) else 0.0,                           # has_hidden_attr
            1.0 if _is_ad(cls_str, id_val) else 0.0,                              # has_ad_class
        ]

    def _selector_type_features(self, d: dict) -> list[float]:
        attrs = d.get("attributes", {})
        id_val = attrs.get("id", "")
        cls_str = attrs.get("class", "")
        classes = cls_str.split() if cls_str else []

        id_len = float(min(len(id_val), 100))
        id_digits = sum(c.isdigit() for c in id_val)
        id_digit_ratio = id_digits / max(len(id_val), 1)

        class_lens = [len(c) for c in classes] if classes else [0]
        class_max = float(min(max(class_lens), 100))
        class_avg = float(sum(class_lens) / max(len(class_lens), 1))

        stable_count = sum(1 for k in attrs if k in _STABLE_ATTRS)

        return [
            id_len,                                                                    # id_len
            id_digit_ratio,                                                            # id_digit_ratio
            1.0 if id_val and bool(_RE_HEX_HASH.search(id_val)) else 0.0,             # id_has_hex
            1.0 if id_val and bool(_RE_RANDOM_SUFFIX.search(id_val)) else 0.0,        # id_has_random_suffix
            class_max,                                                                 # class_max_len
            class_avg,                                                                 # class_avg_len
            1.0 if any(bool(_RE_HEX_HASH.search(c)) for c in classes) else 0.0,      # class_has_hash
            1.0 if any(bool(_RE_CSS_MODULE.search(c)) for c in classes) else 0.0,    # class_has_css_module
            1.0 if any("__" in c or "--" in c for c in classes) else 0.0,            # class_has_bem
            float(min(stable_count, 10)),                                             # attr_count_stable
        ]


# ── Helper functions ─────────────────────────────────────────────────────────

def _get_depth(tag: Any, max_depth: int = 30) -> int:
    depth = 0
    current = tag
    while current is not None and depth < max_depth:
        try:
            current = current.parent
            if current is None or current.name == "[document]":
                break
            depth += 1
        except AttributeError:
            break
    return depth


def _entropy(text: str) -> float:
    """Shannon entropy of character distribution (0–log2(256))."""
    if not text:
        return 0.0
    freq: dict[str, int] = {}
    for c in text:
        freq[c] = freq.get(c, 0) + 1
    n = len(text)
    return -sum((v / n) * math.log2(v / n) for v in freq.values())


def _is_dynamic_id(id_val: str) -> bool:
    return bool(
        _RE_DIGITS_4PLUS.search(id_val)
        or _RE_HEX_HASH.search(id_val)
        or _RE_RANDOM_SUFFIX.search(id_val)
        or _RE_WEBPACK_HASH.search(id_val)
        or len(id_val) > 30
    )


def _is_dynamic_class(cls: str) -> bool:
    return bool(
        _RE_HEX_HASH.search(cls)
        or _RE_CSS_MODULE.search(cls)
        or _RE_DIGITS_4PLUS.search(cls)
        or len(cls) > 40
    )


def _is_hidden(attrs: dict, cls_str: str) -> bool:
    return (
        attrs.get("hidden") is not None
        or attrs.get("aria-hidden") == "true"
        or attrs.get("style", "").find("display:none") >= 0
        or bool(_RE_HIDDEN_CLASS.search(cls_str))
    )


def _is_ad(cls_str: str, id_val: str) -> bool:
    return bool(_RE_AD_CLASS.search(cls_str) or _RE_AD_CLASS.search(id_val))
