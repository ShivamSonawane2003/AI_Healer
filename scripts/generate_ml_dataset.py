"""
Generate ML Training Datasets for AI-Healer HTML Cleaning Models.

Produces three labeled CSV datasets:

  1. noise_node_dataset.csv     — label: is_noise (0/1)
     Input: DOM node features
     Task: Should this node be removed from the cleaned HTML?

  2. dynamic_id_dataset.csv     — label: is_dynamic (0/1)
     Input: id/class string features
     Task: Is this id/class auto-generated (unstable for selectors)?

  3. html_cleaner_dataset.csv   — label: keep_score (0.0–1.0 → binarized to 0/1)
     Input: full 35-dim node feature vector
     Task: Is this node worth keeping for selector extraction?

Each dataset combines:
  - Real-world HTML samples (hardcoded patterns from popular frameworks)
  - Synthetic rule-generated samples (parameterized noise injection)
  - Balanced class distribution

Run:
    python scripts/generate_ml_dataset.py
"""

from __future__ import annotations

import csv
import math
import os
import random
import re
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.ml.features.node_features import NodeFeatureExtractor, FEATURE_NAMES

random.seed(42)

# ── Output directory ─────────────────────────────────────────────────────────
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "ml"
DATA_DIR.mkdir(parents=True, exist_ok=True)

extractor = NodeFeatureExtractor()

# ── Real-world HTML node templates ───────────────────────────────────────────

# Noise nodes — should be REMOVED during HTML cleaning
NOISE_NODE_TEMPLATES = [
    # Scripts / analytics
    {"tag": "script", "text": "", "attributes": {"src": "https://analytics.google.com/ga.js"}, "children": [], "depth": 2, "siblings": 5},
    {"tag": "script", "text": "window.dataLayer=window.dataLayer||[];function gtag(){}", "attributes": {}, "children": [], "depth": 3, "siblings": 3},
    {"tag": "noscript", "text": "Please enable JavaScript", "attributes": {}, "children": [], "depth": 2, "siblings": 2},

    # Ads / tracking pixels
    {"tag": "div", "text": "", "attributes": {"class": "ad-banner advertisement", "id": "ad_slot_1234"}, "children": [], "depth": 4, "siblings": 1},
    {"tag": "iframe", "text": "", "attributes": {"src": "https://ads.example.com", "width": "300", "height": "250"}, "children": [], "depth": 3, "siblings": 2},
    {"tag": "img", "text": "", "attributes": {"src": "https://pixel.tracker.com/t.gif", "width": "1", "height": "1", "class": "tracker"}, "children": [], "depth": 5, "siblings": 3},

    # Invisible / hidden elements
    {"tag": "div", "text": "", "attributes": {"aria-hidden": "true", "class": "sr-only"}, "children": [], "depth": 3, "siblings": 4},
    {"tag": "span", "text": "", "attributes": {"style": "display:none;visibility:hidden", "class": "hidden"}, "children": [], "depth": 4, "siblings": 2},
    {"tag": "div", "text": "", "attributes": {"class": "d-none collapse", "hidden": ""}, "children": [], "depth": 3, "siblings": 6},

    # SVG decorative icons
    {"tag": "svg", "text": "", "attributes": {"aria-hidden": "true", "focusable": "false", "class": "icon icon-close"}, "children": [], "depth": 4, "siblings": 1},
    {"tag": "svg", "text": "", "attributes": {"class": "chevron-icon", "xmlns": "http://www.w3.org/2000/svg"}, "children": [], "depth": 5, "siblings": 2},

    # Meta/link tags
    {"tag": "meta", "text": "", "attributes": {"name": "viewport", "content": "width=device-width"}, "children": [], "depth": 1, "siblings": 8},
    {"tag": "link", "text": "", "attributes": {"rel": "stylesheet", "href": "/static/bundle.abc123.css"}, "children": [], "depth": 1, "siblings": 5},
    {"tag": "style", "text": ".abc123{color:red}.xyz__a2b3{font-size:14px}", "attributes": {}, "children": [], "depth": 1, "siblings": 3},

    # Empty wrappers with no content
    {"tag": "div", "text": "", "attributes": {"class": "spacer"}, "children": [], "depth": 5, "siblings": 2},
    {"tag": "span", "text": "", "attributes": {}, "children": [], "depth": 6, "siblings": 1},
    {"tag": "div", "text": " ", "attributes": {"class": "clearfix"}, "children": [], "depth": 4, "siblings": 3},
]

# Signal nodes — should be KEPT during HTML cleaning
SIGNAL_NODE_TEMPLATES = [
    # Forms and inputs
    {"tag": "input", "text": "", "attributes": {"type": "email", "name": "email", "id": "email-input", "placeholder": "Email", "data-testid": "email-field"}, "children": [], "depth": 4, "siblings": 3},
    {"tag": "button", "text": "Sign In", "attributes": {"type": "submit", "class": "btn btn-primary", "data-testid": "login-btn"}, "children": [], "depth": 4, "siblings": 2},
    {"tag": "input", "text": "", "attributes": {"type": "password", "name": "password", "id": "password-field"}, "children": [], "depth": 4, "siblings": 3},
    {"tag": "select", "text": "", "attributes": {"name": "country", "id": "country-select", "aria-label": "Country"}, "children": [], "depth": 3, "siblings": 4},
    {"tag": "textarea", "text": "", "attributes": {"name": "message", "id": "contact-message", "placeholder": "Your message"}, "children": [], "depth": 4, "siblings": 2},

    # Navigation
    {"tag": "a", "text": "Home", "attributes": {"href": "/", "class": "nav-link", "aria-label": "Go to homepage"}, "children": [], "depth": 3, "siblings": 5},
    {"tag": "nav", "text": "", "attributes": {"role": "navigation", "aria-label": "Main navigation"}, "children": [{}]*4, "depth": 2, "siblings": 3},
    {"tag": "a", "text": "Settings", "attributes": {"href": "/settings", "data-testid": "settings-link"}, "children": [], "depth": 4, "siblings": 6},

    # Content containers
    {"tag": "main", "text": "Welcome to the dashboard", "attributes": {"role": "main", "id": "main-content"}, "children": [{}]*10, "depth": 2, "siblings": 2},
    {"tag": "article", "text": "This is an article about...", "attributes": {"class": "post-card"}, "children": [{}]*5, "depth": 3, "siblings": 4},
    {"tag": "section", "text": "", "attributes": {"class": "hero-section", "id": "hero"}, "children": [{}]*3, "depth": 2, "siblings": 5},

    # Headings
    {"tag": "h1", "text": "Dashboard Overview", "attributes": {"class": "page-title"}, "children": [], "depth": 3, "siblings": 1},
    {"tag": "h2", "text": "Recent Activity", "attributes": {"id": "recent-activity-heading"}, "children": [], "depth": 3, "siblings": 2},

    # Tables
    {"tag": "table", "text": "", "attributes": {"class": "data-table", "aria-label": "Users list"}, "children": [{}]*5, "depth": 4, "siblings": 1},
    {"tag": "tr", "text": "", "attributes": {"data-row-id": "user-123", "class": "table-row"}, "children": [{}]*4, "depth": 6, "siblings": 10},
    {"tag": "td", "text": "John Doe", "attributes": {"class": "user-name-cell"}, "children": [], "depth": 7, "siblings": 3},

    # Modals and overlays
    {"tag": "div", "text": "", "attributes": {"class": "modal", "id": "confirm-dialog", "role": "dialog", "aria-modal": "true"}, "children": [{}]*3, "depth": 3, "siblings": 2},
    {"tag": "button", "text": "Confirm", "attributes": {"class": "btn-confirm", "data-cy": "confirm-btn"}, "children": [], "depth": 5, "siblings": 2},
    {"tag": "button", "text": "Cancel", "attributes": {"class": "btn-cancel", "data-cy": "cancel-btn"}, "children": [], "depth": 5, "siblings": 2},

    # Pagination
    {"tag": "a", "text": "Next", "attributes": {"href": "?page=2", "class": "pagination-next", "aria-label": "Next page"}, "children": [], "depth": 5, "siblings": 5},
    {"tag": "li", "text": "1", "attributes": {"class": "page-item active", "aria-current": "page"}, "children": [{}]*1, "depth": 5, "siblings": 8},
]


# ── Dynamic ID patterns ───────────────────────────────────────────────────────

DYNAMIC_IDS = [
    # Auto-generated React/Vue/Webpack IDs
    "ember1234", "react-root-a7b2c3d4", "__NEXT_DATA__", "_nuxt-abc",
    "css-1a2b3c", "mantine-3xkyz", "chakra-abc123def456",
    "portal-a1b2c3d4e5f6", "popper-abc12345",
    "auto_id_9876543210", "generated-class-a4f2",
    "id_1234567890", "5f8e3a2c", "widget_a4b3c2d1",
    # Long random strings
    "a7f3d9e2b1c4f6a8d0e3b5c7a2f4d6e8b0c2d4f6a8e0",
    "dkjhfd832khdf", "z9x8c7v6b5n4m3",
    # Timestamp-based
    "modal-1716300000000", "toast-9876543210",
    # Numeric-only
    "123456", "987654321",
    # Hash suffixes from CSS modules
    "Button__primary__3xKyz", "Input__field__a4B5c6",
]

STABLE_IDS = [
    # Semantic, human-readable
    "login-btn", "submit-form", "email-input", "password-field",
    "main-nav", "search-bar", "user-profile", "logout-button",
    "hero-section", "product-list", "checkout-btn", "add-to-cart",
    "settings-menu", "notification-bell", "modal-close", "confirm-dialog",
    "pagination-next", "pagination-prev", "sort-by-date", "filter-sidebar",
    # Data attributes (always stable)
    "data-testid=login", "data-cy=submit", "data-test=email",
    # Aria-based
    "region-banner", "dialog-confirm", "listbox-country",
    # Semantic HTML IDs
    "main-content", "page-header", "site-footer", "blog-post-title",
    "comments-section", "author-bio", "related-posts",
]


# ── HTML cleaner relevance templates ─────────────────────────────────────────

# High relevance — definitely keep
HIGH_RELEVANCE_NODES = [
    {"tag": "form", "text": "", "attributes": {"id": "login-form", "action": "/login", "method": "POST"}, "children": [{}]*4, "depth": 3, "siblings": 1},
    {"tag": "button", "text": "Add to Cart", "attributes": {"class": "add-to-cart-btn", "data-testid": "add-cart", "type": "button"}, "children": [], "depth": 5, "siblings": 3},
    {"tag": "input", "text": "", "attributes": {"type": "search", "name": "q", "id": "search-input", "placeholder": "Search products"}, "children": [], "depth": 4, "siblings": 2},
    {"tag": "a", "text": "View Product", "attributes": {"href": "/product/123", "class": "product-link", "data-testid": "product-link"}, "children": [], "depth": 6, "siblings": 4},
    {"tag": "div", "text": "", "attributes": {"class": "modal-dialog", "role": "dialog", "id": "checkout-modal"}, "children": [{}]*5, "depth": 3, "siblings": 1},
]

# Low relevance — remove for cleanliness
LOW_RELEVANCE_NODES = [
    {"tag": "div", "text": "", "attributes": {"class": "ad-unit ads advertisement", "id": "ad_slot_top_abcdef"}, "children": [], "depth": 2, "siblings": 5},
    {"tag": "script", "text": "!function(f,b,e,v,n,t,s){...}", "attributes": {"src": "fbq.js"}, "children": [], "depth": 1, "siblings": 8},
    {"tag": "div", "text": " ", "attributes": {"class": "spacer clearfix", "style": "height:20px"}, "children": [], "depth": 6, "siblings": 2},
    {"tag": "img", "text": "", "attributes": {"src": "//px.ads.linkedin.com/collect", "width": "1", "height": "1"}, "children": [], "depth": 3, "siblings": 3},
    {"tag": "span", "text": "", "attributes": {"class": "icon-sprite css-abc123__xyz"}, "children": [], "depth": 7, "siblings": 1},
]


# ── Synthetic noise injection ─────────────────────────────────────────────────

def _jitter(node: dict) -> dict:
    """Apply small random perturbations to a node to create variation."""
    n = dict(node)
    n["depth"] = max(0, node.get("depth", 0) + random.randint(-2, 2))
    n["siblings"] = max(0, node.get("siblings", 0) + random.randint(-1, 3))
    attrs = dict(node.get("attributes", {}))
    if random.random() < 0.15:
        attrs["tabindex"] = str(random.randint(-1, 5))
    if random.random() < 0.1:
        attrs["data-reactroot"] = ""
    n["attributes"] = attrs
    return n


def _generate_dynamic_id() -> str:
    """Generate a synthetic dynamic auto-generated ID."""
    patterns = [
        f"ember{random.randint(100, 9999)}",
        f"css-{''.join(random.choices('abcdef0123456789', k=6))}",
        f"portal-{''.join(random.choices('abcdefghijklmnop0123456789', k=8))}",
        f"id_{random.randint(1000000, 9999999)}",
        f"Button__primary__{''.join(random.choices('abcdefghijklmnop0123456789', k=5))}",
        f"modal-{random.randint(1700000000000, 1900000000000)}",
        f"{''.join(random.choices('abcdef0123456789', k=12))}",
    ]
    return random.choice(patterns)


def _generate_stable_id() -> str:
    """Generate a synthetic human-readable stable ID."""
    words1 = ["login", "submit", "search", "nav", "user", "main", "hero", "checkout", "product", "settings"]
    words2 = ["btn", "form", "input", "bar", "menu", "section", "page", "link", "panel", "dialog"]
    separators = ["-", "_", ""]
    sep = random.choice(separators)
    return f"{random.choice(words1)}{sep}{random.choice(words2)}"


# ── Dataset builder ───────────────────────────────────────────────────────────

def build_noise_node_dataset(n_samples: int = 3000) -> list[dict]:
    """
    Build the noise node detection dataset.
    Label: is_noise = 1 (remove), 0 (keep)
    """
    rows = []

    # Real-world templates
    for tmpl in NOISE_NODE_TEMPLATES:
        for _ in range(n_samples // (2 * len(NOISE_NODE_TEMPLATES))):
            node = _jitter(tmpl)
            feats = extractor.extract(node)
            row = {name: float(v) for name, v in zip(FEATURE_NAMES, feats)}
            row["is_noise"] = 1
            rows.append(row)

    for tmpl in SIGNAL_NODE_TEMPLATES:
        for _ in range(n_samples // (2 * len(SIGNAL_NODE_TEMPLATES))):
            node = _jitter(tmpl)
            feats = extractor.extract(node)
            row = {name: float(v) for name, v in zip(FEATURE_NAMES, feats)}
            row["is_noise"] = 0
            rows.append(row)

    # Synthetic additions
    noise_tags = ["script", "style", "iframe", "noscript", "meta", "link", "svg"]
    for _ in range(n_samples // 4):
        tag = random.choice(noise_tags)
        node = {"tag": tag, "text": "", "attributes": {}, "children": [], "depth": random.randint(1, 5), "siblings": random.randint(1, 8)}
        feats = extractor.extract(node)
        row = {name: float(v) for name, v in zip(FEATURE_NAMES, feats)}
        row["is_noise"] = 1
        rows.append(row)

    for _ in range(n_samples // 4):
        tag = random.choice(["button", "input", "a", "form", "nav", "main", "article", "h1", "h2", "table"])
        node = {
            "tag": tag,
            "text": random.choice(["Submit", "Login", "Sign In", "Next", "Save", "Cancel", "View", "Edit"]),
            "attributes": {
                "id": _generate_stable_id(),
                "class": "btn btn-primary" if tag == "button" else "nav-link",
                "data-testid": _generate_stable_id(),
            },
            "children": [],
            "depth": random.randint(3, 8),
            "siblings": random.randint(1, 6),
        }
        feats = extractor.extract(node)
        row = {name: float(v) for name, v in zip(FEATURE_NAMES, feats)}
        row["is_noise"] = 0
        rows.append(row)

    random.shuffle(rows)
    print(f"  Noise Node Dataset: {len(rows)} samples | noise={sum(r['is_noise'] for r in rows)} keep={sum(1-r['is_noise'] for r in rows)}")
    return rows


def build_dynamic_id_dataset(n_samples: int = 4000) -> list[dict]:
    """
    Build the dynamic ID detection dataset.
    Label: is_dynamic = 1 (unstable/auto-generated), 0 (stable/human-written)
    """
    rows = []

    # Real examples
    for id_val in DYNAMIC_IDS:
        for _ in range(n_samples // (2 * len(DYNAMIC_IDS))):
            cls_val = random.choice(["", "css-abc123", f"module__class__{id_val[:6]}", ""])
            node = {"tag": "div", "text": "", "attributes": {"id": id_val, "class": cls_val}, "children": [], "depth": 3, "siblings": 2}
            feats = extractor.extract(node)
            row = {name: float(v) for name, v in zip(FEATURE_NAMES, feats)}
            row["id_value_len"] = float(len(id_val))
            row["id_digit_count"] = float(sum(c.isdigit() for c in id_val))
            row["id_has_long_hex"] = 1.0 if re.search(r'[0-9a-f]{6,}', id_val, re.I) else 0.0
            row["id_has_4plus_digits"] = 1.0 if re.search(r'\d{4,}', id_val) else 0.0
            row["id_has_underscore_hash"] = 1.0 if re.search(r'__[A-Z0-9]{3,}', id_val) else 0.0
            row["is_dynamic"] = 1
            rows.append(row)

    for id_val in STABLE_IDS:
        for _ in range(n_samples // (2 * len(STABLE_IDS))):
            cls_val = random.choice(["", "stable-class", "btn form-control", ""])
            node = {"tag": "div", "text": "", "attributes": {"id": id_val, "class": cls_val}, "children": [], "depth": 3, "siblings": 2}
            feats = extractor.extract(node)
            row = {name: float(v) for name, v in zip(FEATURE_NAMES, feats)}
            row["id_value_len"] = float(len(id_val))
            row["id_digit_count"] = float(sum(c.isdigit() for c in id_val))
            row["id_has_long_hex"] = 1.0 if re.search(r'[0-9a-f]{6,}', id_val, re.I) else 0.0
            row["id_has_4plus_digits"] = 1.0 if re.search(r'\d{4,}', id_val) else 0.0
            row["id_has_underscore_hash"] = 1.0 if re.search(r'__[A-Z0-9]{3,}', id_val) else 0.0
            row["is_dynamic"] = 0
            rows.append(row)

    # Synthetic generated IDs
    for _ in range(n_samples // 4):
        id_val = _generate_dynamic_id()
        cls_val = random.choice(["", "css-abc", "module__xyz"])
        node = {"tag": "div", "text": "", "attributes": {"id": id_val, "class": cls_val}, "children": [], "depth": 3, "siblings": 2}
        feats = extractor.extract(node)
        row = {name: float(v) for name, v in zip(FEATURE_NAMES, feats)}
        row["id_value_len"] = float(len(id_val))
        row["id_digit_count"] = float(sum(c.isdigit() for c in id_val))
        row["id_has_long_hex"] = 1.0 if re.search(r'[0-9a-f]{6,}', id_val, re.I) else 0.0
        row["id_has_4plus_digits"] = 1.0 if re.search(r'\d{4,}', id_val) else 0.0
        row["id_has_underscore_hash"] = 1.0 if re.search(r'__[A-Z0-9]{3,}', id_val) else 0.0
        row["is_dynamic"] = 1
        rows.append(row)

    for _ in range(n_samples // 4):
        id_val = _generate_stable_id()
        cls_val = random.choice(["", "normal-class", "layout-main"])
        node = {"tag": "div", "text": "", "attributes": {"id": id_val, "class": cls_val}, "children": [], "depth": 3, "siblings": 2}
        feats = extractor.extract(node)
        row = {name: float(v) for name, v in zip(FEATURE_NAMES, feats)}
        row["id_value_len"] = float(len(id_val))
        row["id_digit_count"] = float(sum(c.isdigit() for c in id_val))
        row["id_has_long_hex"] = 1.0 if re.search(r'[0-9a-f]{6,}', id_val, re.I) else 0.0
        row["id_has_4plus_digits"] = 1.0 if re.search(r'\d{4,}', id_val) else 0.0
        row["id_has_underscore_hash"] = 1.0 if re.search(r'__[A-Z0-9]{3,}', id_val) else 0.0
        row["is_dynamic"] = 0
        rows.append(row)

    random.shuffle(rows)
    print(f"  Dynamic ID Dataset: {len(rows)} samples | dynamic={sum(r['is_dynamic'] for r in rows)} stable={sum(1-r['is_dynamic'] for r in rows)}")
    return rows


def build_cleaner_dataset(n_samples: int = 5000) -> list[dict]:
    """
    Build the HTML cleaner relevance dataset.
    Label: keep = 1 (relevant for selector extraction), 0 (remove)
    """
    rows = []

    for tmpl in HIGH_RELEVANCE_NODES + SIGNAL_NODE_TEMPLATES:
        for _ in range(n_samples // (2 * (len(HIGH_RELEVANCE_NODES) + len(SIGNAL_NODE_TEMPLATES)))):
            node = _jitter(tmpl)
            feats = extractor.extract(node)
            row = {name: float(v) for name, v in zip(FEATURE_NAMES, feats)}
            row["keep"] = 1
            rows.append(row)

    for tmpl in LOW_RELEVANCE_NODES + NOISE_NODE_TEMPLATES:
        for _ in range(n_samples // (2 * (len(LOW_RELEVANCE_NODES) + len(NOISE_NODE_TEMPLATES)))):
            node = _jitter(tmpl)
            feats = extractor.extract(node)
            row = {name: float(v) for name, v in zip(FEATURE_NAMES, feats)}
            row["keep"] = 0
            rows.append(row)

    # More synthetic samples
    for _ in range(n_samples // 2):
        keep = random.random() > 0.45
        if keep:
            tag = random.choice(["button", "input", "a", "form", "table", "nav", "main", "li", "td", "h1", "h2", "select"])
            node = {
                "tag": tag,
                "text": random.choice(["Submit", "Login", "Next", "Buy Now", "Search", "Cancel", "Edit", "Delete"]),
                "attributes": {
                    "id": _generate_stable_id(),
                    "data-testid": _generate_stable_id(),
                    "class": "btn form-control nav-link",
                    "type": "submit",
                },
                "children": [],
                "depth": random.randint(2, 8),
                "siblings": random.randint(1, 6),
            }
        else:
            tag = random.choice(["script", "style", "div", "span", "img", "svg", "iframe", "noscript"])
            node = {
                "tag": tag,
                "text": "",
                "attributes": {
                    "class": f"ad-banner css-{''.join(random.choices('abcdef0123456789', k=6))} hidden",
                    "id": _generate_dynamic_id(),
                    "aria-hidden": "true",
                },
                "children": [],
                "depth": random.randint(1, 5),
                "siblings": random.randint(1, 10),
            }
        feats = extractor.extract(node)
        row = {name: float(v) for name, v in zip(FEATURE_NAMES, feats)}
        row["keep"] = 1 if keep else 0
        rows.append(row)

    random.shuffle(rows)
    print(f"  HTML Cleaner Dataset: {len(rows)} samples | keep={sum(r['keep'] for r in rows)} remove={sum(1-r['keep'] for r in rows)}")
    return rows


# ── CSV writer ────────────────────────────────────────────────────────────────

def write_csv(rows: list[dict], path: Path) -> None:
    if not rows:
        return
    fieldnames = list(rows[0].keys())
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"  Saved: {path} ({len(rows)} rows)")


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    print("\n" + "=" * 60)
    print("  AI-Healer ML Dataset Generator")
    print("=" * 60)

    print("\n[1/3] Building NoiseNodeDetector dataset...")
    noise_rows = build_noise_node_dataset(n_samples=3000)
    write_csv(noise_rows, DATA_DIR / "noise_node_dataset.csv")

    print("\n[2/3] Building DynamicIdDetector dataset...")
    dynamic_rows = build_dynamic_id_dataset(n_samples=4000)
    write_csv(dynamic_rows, DATA_DIR / "dynamic_id_dataset.csv")

    print("\n[3/3] Building HtmlCleanerScorer dataset...")
    cleaner_rows = build_cleaner_dataset(n_samples=5000)
    write_csv(cleaner_rows, DATA_DIR / "html_cleaner_dataset.csv")

    print("\n" + "=" * 60)
    print(f"  All datasets saved to: {DATA_DIR}")
    print("  Run: python scripts/train_ml_models.py")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
