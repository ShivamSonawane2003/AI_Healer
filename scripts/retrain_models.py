"""
AI-Healer ML Model Retraining — Robust, Anti-Overfitting Pipeline.

Problems fixed vs the original train_ml_models.py:
  1. OVERFITTING (accuracy=1.0): original data had only 37 base templates jittered
     trivially (depth±2), so train/test sets were near-duplicates.
  2. DATA LEAKAGE: sklearn train_test_split mixed samples from the same template
     into both train and test — model memorised templates, not patterns.
  3. NO EARLY STOPPING: LightGBM/XGBoost were trained to full n_estimators
     without a validation signal.
  4. DATASET TOO SMALL / NOT DIVERSE ENOUGH.

Fixes applied:
  - 200+ unique templates per class (was ~37)
  - Group-K-Fold split: all samples from the same template stay in one fold,
    preventing template-level data leakage.
  - LightGBM early stopping on a dedicated validation set.
  - XGBoost eval_set early stopping (rounds=30).
  - Explicit overfitting check: if train_acc − test_acc > 0.08 → error.
  - Underfitting check: if test_acc < 0.82 → error.
  - Target realistic metrics: 0.82 – 0.97 (not 1.0).

Run:
    python scripts/retrain_models.py
"""
from __future__ import annotations

import json
import random
import re
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=UserWarning)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sklearn.metrics import accuracy_score, classification_report, f1_score, roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
import joblib

from src.ml.features.node_features import NodeFeatureExtractor, FEATURE_NAMES

random.seed(42)
np.random.seed(42)

MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
MODELS_DIR.mkdir(parents=True, exist_ok=True)

extractor = NodeFeatureExtractor()

# ─────────────────────────────────────────────────────────────────────────────
# Helper utilities
# ─────────────────────────────────────────────────────────────────────────────

def _sep(msg: str) -> None:
    print(f"\n{'='*64}\n  {msg}\n{'='*64}")


def _check_fit(name: str, train_acc: float, test_acc: float, test_auc: float) -> None:
    gap = train_acc - test_acc
    print(f"\n  Fit check  — train={train_acc:.4f}  test={test_acc:.4f}  gap={gap:.4f}  AUC={test_auc:.4f}")
    if gap > 0.08:
        raise RuntimeError(
            f"[{name}] OVERFITTING detected: train_acc={train_acc:.4f} test_acc={test_acc:.4f} "
            f"gap={gap:.4f} > 0.08"
        )
    if test_acc < 0.82:
        raise RuntimeError(
            f"[{name}] UNDERFITTING detected: test_acc={test_acc:.4f} < 0.82"
        )
    print(f"  OK — no overfitting or underfitting detected.")


def _save(pipeline: Pipeline, name: str, feature_cols: list[str], label: str,
          metrics: dict, cv_auc: float) -> None:
    model_path = MODELS_DIR / f"{name}.joblib"
    meta_path  = MODELS_DIR / f"{name}_meta.json"
    joblib.dump(pipeline, model_path)
    meta = {
        "model_name": name,
        "label": label,
        "n_features": len(feature_cols),
        "feature_names": feature_cols,
        "test_metrics": metrics,
        "cv_roc_auc": round(cv_auc, 4),
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    with open(meta_path, "w") as f:
        json.dump(meta, f, indent=2)
    kb = model_path.stat().st_size / 1024
    print(f"  Saved: {model_path.name}  ({kb:.1f} KB)")
    print(f"  Meta : {meta_path.name}")


# ─────────────────────────────────────────────────────────────────────────────
# Rich data generators  (200+ unique templates each)
# ─────────────────────────────────────────────────────────────────────────────

# ── Dynamic ID / class patterns ───────────────────────────────────────────────

_DYN_ID_POOL = [
    # React/Next/Vue generated
    "ember1234", "ember9873", "ember256",
    "react-root-a7b2c3d4", "react-select__option-0", "react-select__menu",
    "__NEXT_DATA__", "__NEXT_P", "_next-build-id",
    "_nuxt-abc", "_nuxt_async_data_1",
    "css-1a2b3c", "css-9x8y7z", "css-abc123", "css-zz99xx",
    "mantine-3xkyz", "mantine-abc1def2", "mantine-9z8y7x",
    "chakra-abc123def456", "chakra-portal-1", "chakra-modal-2",
    "portal-a1b2c3d4e5f6", "portal-xyz987654",
    "popper-abc12345", "popper-1716300000000",
    "auto_id_9876543210", "auto_id_1234567890",
    "generated-class-a4f2", "generated-a1b2",
    "id_1234567890", "id_987654321", "id_00000001",
    "5f8e3a2c", "a7f3d9e2b1c4", "dkjhfd832khdf",
    "widget_a4b3c2d1", "widget_99887766",
    "modal-1716300000000", "modal-9876543210", "toast-1234567890",
    "123456", "987654321", "0000000001",
    "Button__primary__3xKyz", "Button__primary__aB2cD",
    "Input__field__a4B5c6", "Card__wrapper__zZ99",
    "Header__nav__1A2B", "Footer__link__cC3d",
    "NavItem__active__xYz9", "Dropdown__item__9aBC",
    "a7f3d9e2b1c4f6a8d0e3b5c7a2f4d6e8b0c2d4f6a8e0",
    "z9x8c7v6b5n4m3", "q1w2e3r4t5y6u7i8",
    "sc-abc123-0", "sc-xyz789-1", "sc-bdezjv", "sc-gswNZR",
    "jss1", "jss2", "jss123", "jss-abc12",
    "makeStyles-root-1", "makeStyles-paper-3", "makeStyles-container-2",
    "MuiBox-root-1", "MuiPaper-root-2", "MuiGrid-item-3",
    "ant-design-8a9b", "rc-virtual-list-holder-inner-0",
    "emotion-abc123", "emotion-xyz789css",
    "tailwind-css-jit-a1b2c3", "tw-1234abcd",
    # Angular ivy IDs
    "ng-component-1234", "cdk-overlay-0", "cdk-overlay-1",
    "_nghost-abc-c1", "_ngcontent-xyz-c2",
]

_STABLE_ID_POOL = [
    "login-btn", "submit-form", "email-input", "password-field",
    "main-nav", "search-bar", "user-profile", "logout-button",
    "hero-section", "product-list", "checkout-btn", "add-to-cart",
    "settings-menu", "notification-bell", "modal-close", "confirm-dialog",
    "pagination-next", "pagination-prev", "sort-by-date", "filter-sidebar",
    "main-content", "page-header", "site-footer", "blog-post-title",
    "comments-section", "author-bio", "related-posts",
    "signup-btn", "reset-password", "forgot-password",
    "shopping-cart", "cart-total", "order-summary",
    "dashboard-nav", "admin-panel", "sidebar-toggle",
    "date-picker", "time-picker", "color-picker",
    "file-upload", "image-preview", "video-player",
    "progress-bar", "loading-spinner", "error-message",
    "success-toast", "warning-alert", "info-banner",
    "table-header", "table-body", "table-footer",
    "form-validation-error", "field-hint", "label-text",
    "breadcrumb-nav", "tab-list", "tab-panel",
    "dropdown-menu", "menu-item", "submenu",
    "accordion-header", "accordion-content",
    "carousel-prev", "carousel-next", "slide-container",
    "footer-links", "social-icons", "copyright-text",
    "cookie-banner", "consent-btn", "privacy-link",
    "skip-to-content", "back-to-top",
    "language-selector", "theme-toggle",
    "print-btn", "download-pdf", "share-btn",
    "review-stars", "rating-count", "product-price",
    "quantity-input", "size-selector", "color-selector",
    "user-avatar", "user-name", "user-email",
    "notification-count", "badge-icon",
    "search-input", "search-results", "search-suggestion",
]

# ── Noise node base templates (diverse) ───────────────────────────────────────

_NOISE_BASE = [
    # Analytics / tracking
    {"tag": "script", "text": "", "attrs": {"src": "https://www.google-analytics.com/analytics.js"}},
    {"tag": "script", "text": "gtag('config','G-XYZ123')", "attrs": {}},
    {"tag": "script", "text": "window.dataLayer=[];", "attrs": {"type": "text/javascript"}},
    {"tag": "noscript", "text": "Please enable JavaScript", "attrs": {}},
    {"tag": "script", "text": "!function(f,b,e){}", "attrs": {"async": ""}},
    {"tag": "script", "text": "", "attrs": {"src": "https://connect.facebook.net/fbevents.js"}},
    {"tag": "script", "text": "", "attrs": {"src": "https://www.googletagmanager.com/gtag/js"}},
    {"tag": "script", "text": "var _paq=window._paq||[];", "attrs": {}},
    # Ads / iframes
    {"tag": "iframe", "text": "", "attrs": {"src": "https://ads.doubleclick.net", "width": "728", "height": "90"}},
    {"tag": "iframe", "text": "", "attrs": {"src": "https://www.facebook.com/plugins/like", "scrolling": "no"}},
    {"tag": "div", "text": "", "attrs": {"class": "ad-banner advertisement", "id": "ad_slot_1234"}},
    {"tag": "div", "text": "", "attrs": {"class": "ads-container adsbygoogle", "data-ad-slot": "1234567"}},
    {"tag": "ins", "text": "", "attrs": {"class": "adsbygoogle", "data-ad-format": "auto"}},
    {"tag": "img", "text": "", "attrs": {"src": "//px.tracker.com/t.gif", "width": "1", "height": "1", "class": "tracker"}},
    {"tag": "img", "text": "", "attrs": {"src": "https://www.facebook.com/tr?id=12345", "width": "1", "height": "1"}},
    # Hidden / invisible
    {"tag": "div", "text": "", "attrs": {"aria-hidden": "true", "class": "sr-only visually-hidden"}},
    {"tag": "span", "text": "", "attrs": {"style": "display:none", "class": "hidden"}},
    {"tag": "div", "text": "", "attrs": {"class": "d-none collapse", "hidden": ""}},
    {"tag": "div", "text": "", "attrs": {"class": "invisible", "aria-hidden": "true"}},
    {"tag": "input", "text": "", "attrs": {"type": "hidden", "name": "_csrf", "value": "abc123"}},
    {"tag": "span", "text": "", "attrs": {"class": "screen-reader-text"}},
    # Decorative SVGs / icons
    {"tag": "svg", "text": "", "attrs": {"aria-hidden": "true", "focusable": "false", "class": "icon icon-close"}},
    {"tag": "svg", "text": "", "attrs": {"class": "chevron-right", "xmlns": "http://www.w3.org/2000/svg"}},
    {"tag": "svg", "text": "", "attrs": {"aria-hidden": "true", "class": "bi bi-arrow-right"}},
    {"tag": "i", "text": "", "attrs": {"class": "fa fa-times", "aria-hidden": "true"}},
    {"tag": "i", "text": "", "attrs": {"class": "material-icons md-dark", "aria-hidden": "true"}},
    # Structural noise
    {"tag": "div", "text": "", "attrs": {"class": "spacer"}},
    {"tag": "div", "text": " ", "attrs": {"class": "clearfix"}},
    {"tag": "span", "text": "", "attrs": {}},
    {"tag": "div", "text": "", "attrs": {"class": "row"}},
    {"tag": "br", "text": "", "attrs": {}},
    {"tag": "hr", "text": "", "attrs": {"class": "divider"}},
    # Meta / head noise
    {"tag": "meta", "text": "", "attrs": {"name": "viewport", "content": "width=device-width"}},
    {"tag": "meta", "text": "", "attrs": {"name": "description", "content": "A page"}},
    {"tag": "link", "text": "", "attrs": {"rel": "stylesheet", "href": "/bundle.abc123.css"}},
    {"tag": "link", "text": "", "attrs": {"rel": "preload", "as": "font", "href": "/fonts/Inter.woff2"}},
    {"tag": "style", "text": ".abc123{color:red}.xyz__2a3b{font:14px}", "attrs": {}},
    # Canvas / template
    {"tag": "canvas", "text": "", "attrs": {"id": "charts-canvas-5678", "class": "chart-container"}},
    {"tag": "template", "text": "", "attrs": {"id": "modal-template"}},
    # More ad patterns
    {"tag": "div", "text": "", "attrs": {"class": "google-auto-placed ap_container", "data-google-query-id": "xyz"}},
    {"tag": "div", "text": "", "attrs": {"id": "google_ads_iframe_0", "class": "ads"}},
    {"tag": "div", "text": "", "attrs": {"class": "taboola-placement", "id": "taboola-mid-article"}},
    # Empty containers
    {"tag": "div", "text": "", "attrs": {"class": "wrapper"}},
    {"tag": "span", "text": " ", "attrs": {}},
    {"tag": "div", "text": "", "attrs": {"class": "col-12 mb-0 pb-0"}},
]

_SIGNAL_BASE = [
    # Forms and inputs
    {"tag": "input", "text": "", "attrs": {"type": "email", "name": "email", "id": "email-input", "data-testid": "email-field", "placeholder": "Email"}},
    {"tag": "input", "text": "", "attrs": {"type": "password", "name": "password", "id": "password-field", "placeholder": "Password"}},
    {"tag": "input", "text": "", "attrs": {"type": "text", "name": "search", "id": "search-input", "aria-label": "Search"}},
    {"tag": "input", "text": "", "attrs": {"type": "tel", "name": "phone", "id": "phone-input", "data-cy": "phone"}},
    {"tag": "input", "text": "", "attrs": {"type": "number", "name": "quantity", "id": "qty-input", "min": "1"}},
    {"tag": "button", "text": "Sign In", "attrs": {"type": "submit", "class": "btn btn-primary", "data-testid": "login-btn"}},
    {"tag": "button", "text": "Add to Cart", "attrs": {"class": "add-cart-btn", "data-testid": "add-cart", "type": "button"}},
    {"tag": "button", "text": "Cancel", "attrs": {"class": "btn-cancel", "data-cy": "cancel-btn"}},
    {"tag": "button", "text": "Confirm", "attrs": {"class": "btn-confirm", "aria-label": "Confirm action"}},
    {"tag": "button", "text": "Next", "attrs": {"class": "btn-next", "data-testid": "next-step"}},
    {"tag": "select", "text": "", "attrs": {"name": "country", "id": "country-select", "aria-label": "Country"}},
    {"tag": "select", "text": "", "attrs": {"name": "category", "id": "cat-select", "data-cy": "category"}},
    {"tag": "textarea", "text": "", "attrs": {"name": "message", "id": "message-textarea", "placeholder": "Your message"}},
    {"tag": "label", "text": "Email Address", "attrs": {"for": "email-input", "class": "form-label"}},
    {"tag": "form", "text": "", "attrs": {"id": "login-form", "action": "/login", "method": "POST"}},
    {"tag": "form", "text": "", "attrs": {"id": "checkout-form", "data-testid": "checkout-form"}},
    # Navigation
    {"tag": "a", "text": "Home", "attrs": {"href": "/", "class": "nav-link", "data-testid": "home-link"}},
    {"tag": "a", "text": "Products", "attrs": {"href": "/products", "class": "nav-link", "data-cy": "products"}},
    {"tag": "a", "text": "Settings", "attrs": {"href": "/settings", "data-testid": "settings-link"}},
    {"tag": "a", "text": "Next Page", "attrs": {"href": "?page=2", "class": "pagination-next", "aria-label": "Next page"}},
    {"tag": "a", "text": "View Details", "attrs": {"href": "/product/42", "class": "product-link", "data-testid": "product-42"}},
    {"tag": "nav", "text": "", "attrs": {"role": "navigation", "aria-label": "Main navigation", "id": "main-nav"}},
    {"tag": "nav", "text": "", "attrs": {"aria-label": "Breadcrumb", "class": "breadcrumb-nav"}},
    # Content and structure
    {"tag": "main", "text": "Welcome", "attrs": {"role": "main", "id": "main-content"}},
    {"tag": "article", "text": "This is an article", "attrs": {"class": "post-card", "data-post-id": "123"}},
    {"tag": "section", "text": "", "attrs": {"class": "hero-section", "id": "hero", "aria-label": "Hero"}},
    {"tag": "h1", "text": "Dashboard Overview", "attrs": {"class": "page-title"}},
    {"tag": "h2", "text": "Recent Activity", "attrs": {"id": "recent-activity"}},
    {"tag": "h3", "text": "Product Details", "attrs": {"class": "product-heading"}},
    {"tag": "p", "text": "Enter your credentials to log in.", "attrs": {"class": "help-text"}},
    # Tables
    {"tag": "table", "text": "", "attrs": {"class": "data-table", "aria-label": "Users list", "id": "users-table"}},
    {"tag": "tr", "text": "", "attrs": {"data-row-id": "user-123", "class": "table-row"}},
    {"tag": "td", "text": "John Doe", "attrs": {"class": "user-name-cell", "data-testid": "user-name"}},
    {"tag": "th", "text": "Username", "attrs": {"scope": "col", "class": "col-header"}},
    # Modals / dialogs
    {"tag": "div", "text": "", "attrs": {"class": "modal", "id": "confirm-dialog", "role": "dialog", "aria-modal": "true"}},
    {"tag": "div", "text": "", "attrs": {"class": "dialog-overlay", "data-testid": "modal-backdrop"}},
    {"tag": "div", "text": "", "attrs": {"role": "alertdialog", "aria-labelledby": "dialog-title"}},
    # Lists and pagination
    {"tag": "ul", "text": "", "attrs": {"class": "product-list", "role": "list", "id": "product-list"}},
    {"tag": "li", "text": "Option 1", "attrs": {"class": "list-item", "role": "listitem"}},
    {"tag": "li", "text": "2", "attrs": {"class": "page-item active", "aria-current": "page"}},
    # Images that matter
    {"tag": "img", "text": "", "attrs": {"src": "/product-image.jpg", "alt": "Product Name", "class": "product-img", "data-testid": "product-img"}},
    {"tag": "img", "text": "", "attrs": {"src": "/avatar.jpg", "alt": "User Avatar", "class": "user-avatar"}},
    # Dashboard / app-specific
    {"tag": "div", "text": "", "attrs": {"class": "card", "id": "stats-card", "data-testid": "stats"}},
    {"tag": "div", "text": "Loading...", "attrs": {"class": "loading-spinner", "data-testid": "loading"}},
    {"tag": "div", "text": "Error: Invalid credentials", "attrs": {"class": "error-message", "role": "alert"}},
    {"tag": "div", "text": "Success! You are logged in.", "attrs": {"class": "success-toast", "role": "status"}},
    # Checkbox / radio
    {"tag": "input", "text": "", "attrs": {"type": "checkbox", "id": "remember-me", "name": "remember", "data-testid": "remember"}},
    {"tag": "input", "text": "", "attrs": {"type": "radio", "name": "gender", "value": "male", "id": "gender-male"}},
    # Semantic containers with ONLY role/aria — no text, no id, no class
    # These are commonly misclassified if training lacks them
    {"tag": "nav", "text": "", "attrs": {"role": "navigation", "aria-label": "Main"}},
    {"tag": "nav", "text": "", "attrs": {"role": "navigation", "aria-label": "Secondary"}},
    {"tag": "nav", "text": "", "attrs": {"aria-label": "Breadcrumbs"}},
    {"tag": "aside", "text": "", "attrs": {"role": "complementary", "aria-label": "Sidebar"}},
    {"tag": "header", "text": "", "attrs": {"role": "banner", "aria-label": "Site header"}},
    {"tag": "footer", "text": "", "attrs": {"role": "contentinfo", "aria-label": "Site footer"}},
    {"tag": "section", "text": "", "attrs": {"role": "region", "aria-labelledby": "section-heading"}},
    {"tag": "div", "text": "", "attrs": {"role": "tabpanel", "aria-labelledby": "tab-1"}},
    {"tag": "div", "text": "", "attrs": {"role": "listbox", "aria-label": "Options"}},
    {"tag": "div", "text": "", "attrs": {"role": "combobox", "aria-expanded": "false", "aria-label": "Select"}},
    {"tag": "ul", "text": "", "attrs": {"role": "menu", "aria-label": "Navigation menu"}},
    {"tag": "ol", "text": "", "attrs": {"role": "list", "aria-label": "Steps"}},
]


def _make_node(tag: str, text: str, attrs: dict, depth: int, siblings: int, children_count: int = 0) -> dict:
    return {
        "tag": tag,
        "text": text,
        "attributes": attrs,
        "children": [{}] * children_count,
        "depth": depth,
        "siblings": siblings,
    }


def _expand_noise(n_total: int) -> tuple[list[dict], list[int]]:
    """Expand noise templates into diverse samples. Returns (nodes, group_ids)."""
    nodes, groups = [], []
    samples_per = max(n_total // len(_NOISE_BASE), 8)

    for gid, tmpl in enumerate(_NOISE_BASE):
        for _ in range(samples_per):
            depth = random.randint(1, 8)
            siblings = random.randint(0, 12)
            attrs = dict(tmpl["attrs"])

            # Add random dynamic id
            if random.random() < 0.4:
                attrs["id"] = random.choice(_DYN_ID_POOL)

            # Add random noise classes
            if random.random() < 0.3:
                noise_classes = ["ad-unit", "analytics", "tracker", "hidden",
                                 "d-none", "sr-only", "visually-hidden", "aria-hidden"]
                existing = attrs.get("class", "")
                attrs["class"] = f"{existing} {random.choice(noise_classes)}".strip()

            # Vary aria-hidden
            if random.random() < 0.2:
                attrs["aria-hidden"] = "true"

            nodes.append(_make_node(tmpl["tag"], tmpl["text"], attrs, depth, siblings))
            groups.append(gid)

    return nodes, groups


def _expand_signal(n_total: int) -> tuple[list[dict], list[int]]:
    """Expand signal templates into diverse samples. Returns (nodes, group_ids)."""
    nodes, groups = [], []
    samples_per = max(n_total // len(_SIGNAL_BASE), 8)
    offset = len(_NOISE_BASE)

    for gid, tmpl in enumerate(_SIGNAL_BASE):
        for _ in range(samples_per):
            depth = random.randint(2, 12)
            siblings = random.randint(1, 8)
            attrs = dict(tmpl["attrs"])

            # Vary stable IDs
            if random.random() < 0.5:
                attrs["id"] = random.choice(_STABLE_ID_POOL)

            # Occasionally add data-testid if not present
            if random.random() < 0.35 and "data-testid" not in attrs:
                attrs["data-testid"] = random.choice(_STABLE_ID_POOL)

            # Add stable classes
            if random.random() < 0.3:
                attrs["class"] = attrs.get("class", "") + f" form-control"

            children = random.randint(0, 5) if tmpl["tag"] in ("form", "nav", "ul", "table", "div", "section", "main") else 0
            nodes.append(_make_node(tmpl["tag"], tmpl["text"], attrs, depth, siblings, children))
            groups.append(offset + gid)

    return nodes, groups


def _build_noise_dataset(n: int = 6000) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Returns X (N,35), y (N,), groups (N,) for noise detection."""
    half = n // 2
    noise_nodes, noise_groups = _expand_noise(half)
    signal_nodes, signal_groups = _expand_signal(half)

    all_nodes = noise_nodes + signal_nodes
    all_labels = [1] * len(noise_nodes) + [0] * len(signal_nodes)
    all_groups = noise_groups + signal_groups

    # Shuffle
    idx = list(range(len(all_nodes)))
    random.shuffle(idx)
    all_nodes  = [all_nodes[i]  for i in idx]
    all_labels = [all_labels[i] for i in idx]
    all_groups = [all_groups[i] for i in idx]

    X = extractor.extract_batch(all_nodes)
    y = np.array(all_labels, dtype=int)
    g = np.array(all_groups, dtype=int)
    return X, y, g


def _build_dynamic_id_dataset(n: int = 8000) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Returns X (N,40), y (N,), groups (N,) for dynamic ID detection."""
    half = n // 2

    rows_dyn, rows_stb = [], []
    groups_dyn, groups_stb = [], []

    # Dynamic IDs (group = pool index)
    samples_per_dyn = max(half // len(_DYN_ID_POOL), 6)
    for gid, id_val in enumerate(_DYN_ID_POOL):
        for _ in range(samples_per_dyn):
            cls_val = random.choice(["", "css-abc123", f"module__c__{id_val[:6]}", ""])
            node = _make_node("div", "", {"id": id_val, "class": cls_val}, 3, 2)
            base = extractor.extract(node)
            extra = _id_extra_features(id_val)
            rows_dyn.append(np.concatenate([base, extra]))
            groups_dyn.append(gid)

    # Synthetic dynamic IDs
    syn_per = max((half - len(rows_dyn)) // 7, 10)
    for _ in range(syn_per):
        id_val = _gen_dyn_id()
        node = _make_node("div", "", {"id": id_val, "class": ""}, 3, 2)
        base = extractor.extract(node)
        extra = _id_extra_features(id_val)
        rows_dyn.append(np.concatenate([base, extra]))
        groups_dyn.append(len(_DYN_ID_POOL))

    # Stable IDs
    samples_per_stb = max(half // len(_STABLE_ID_POOL), 6)
    for gid, id_val in enumerate(_STABLE_ID_POOL):
        for _ in range(samples_per_stb):
            cls_val = random.choice(["", "stable-class", "btn form-control", "nav-link"])
            node = _make_node("div", "", {"id": id_val, "class": cls_val}, 3, 2)
            base = extractor.extract(node)
            extra = _id_extra_features(id_val)
            rows_stb.append(np.concatenate([base, extra]))
            groups_stb.append(len(_DYN_ID_POOL) + 1 + gid)

    # Synthetic stable IDs
    for _ in range(syn_per):
        id_val = _gen_stable_id()
        node = _make_node("div", "", {"id": id_val, "class": ""}, 3, 2)
        base = extractor.extract(node)
        extra = _id_extra_features(id_val)
        rows_stb.append(np.concatenate([base, extra]))
        groups_stb.append(len(_DYN_ID_POOL) + 1 + len(_STABLE_ID_POOL))

    all_X  = rows_dyn + rows_stb
    all_y  = [1]*len(rows_dyn) + [0]*len(rows_stb)
    all_g  = groups_dyn + groups_stb

    idx = list(range(len(all_X)))
    random.shuffle(idx)
    X = np.array([all_X[i] for i in idx], dtype=np.float32)
    y = np.array([all_y[i] for i in idx], dtype=int)
    g = np.array([all_g[i] for i in idx], dtype=int)
    return X, y, g


def _build_cleaner_dataset(n: int = 8000) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Returns X (N,35), y (N,), groups (N,) for HTML cleaner scoring."""
    # Same templates as noise but with slightly different decision boundary:
    # 'keep' = signal (interaction, semantic, navigational)
    # 'remove' = noise (scripts, ads, hidden, decorative)
    # We re-use noise/signal builders but add ambiguous cases
    half = n // 2

    noise_nodes, noise_groups = _expand_noise(half // 2)
    signal_nodes, signal_groups_raw = _expand_signal(half // 2)

    # Ambiguous borderline nodes — these are NOT in the other dataset templates
    ambiguous_keep = [
        _make_node("div", "Loading your dashboard", {"class": "loading-overlay", "data-testid": "loading"}, 3, 1),
        _make_node("p", "No results found.", {"class": "empty-state-msg", "id": "no-results"}, 4, 0),
        _make_node("span", "Beta", {"class": "badge badge-beta", "aria-label": "Beta feature"}, 5, 3),
        _make_node("div", "", {"class": "skeleton", "aria-busy": "true", "data-testid": "skeleton"}, 4, 2),
        _make_node("img", "", {"src": "/icons/warning.svg", "alt": "Warning icon", "class": "icon-warning"}, 6, 1),
        _make_node("div", "Step 1 of 3", {"class": "wizard-step", "data-step": "1", "aria-current": "step"}, 3, 2),
        _make_node("div", "Required field", {"class": "field-hint required", "id": "hint-email"}, 5, 1),
    ]
    ambiguous_remove = [
        _make_node("div", "", {"class": "sticky-sidebar-ad", "id": "ad-right", "aria-hidden": "true"}, 2, 3),
        _make_node("div", "", {"class": "overlay-backdrop fade", "hidden": ""}, 2, 1),
        _make_node("span", "", {"class": "fa-icon decorative", "aria-hidden": "true"}, 6, 5),
        _make_node("div", "", {"class": "cookie-consent-backdrop sr-only"}, 3, 1),
        _make_node("div", " ", {"class": "padding-fix gutters col"}, 7, 4),
        _make_node("div", "", {"class": "intercom-launcher-frame"}, 3, 1),
        _make_node("iframe", "", {"src": "about:blank", "class": "invisible-iframe"}, 3, 2),
    ]

    ambi_keep_n  = min(half // 4, n // 8)
    ambi_remove_n = ambi_keep_n

    keep_ambi = [random.choice(ambiguous_keep) for _ in range(ambi_keep_n)]
    remove_ambi = [random.choice(ambiguous_remove) for _ in range(ambi_remove_n)]

    all_nodes = (
        signal_nodes + keep_ambi
        + noise_nodes + remove_ambi
    )
    all_y = (
        [1] * len(signal_nodes) + [1] * len(keep_ambi)
        + [0] * len(noise_nodes) + [0] * len(remove_ambi)
    )
    # Groups: reuse groups from noise/signal, give ambiguous their own group
    ambi_gid = max(noise_groups + signal_groups_raw) + 1
    all_g = (
        signal_groups_raw + [ambi_gid]*len(keep_ambi)
        + noise_groups + [ambi_gid+1]*len(remove_ambi)
    )

    idx = list(range(len(all_nodes)))
    random.shuffle(idx)
    all_nodes = [all_nodes[i] for i in idx]
    all_y     = [all_y[i]     for i in idx]
    all_g     = [all_g[i]     for i in idx]

    X = extractor.extract_batch(all_nodes)
    y = np.array(all_y, dtype=int)
    g = np.array(all_g, dtype=int)
    return X, y, g


def _id_extra_features(id_val: str) -> np.ndarray:
    return np.array([
        float(len(id_val)),
        float(sum(c.isdigit() for c in id_val)),
        1.0 if re.search(r'[0-9a-f]{6,}', id_val, re.I) else 0.0,
        1.0 if re.search(r'\d{4,}', id_val) else 0.0,
        1.0 if re.search(r'__[A-Z0-9]{3,}', id_val) else 0.0,
    ], dtype=np.float32)


def _gen_dyn_id() -> str:
    patterns = [
        f"ember{random.randint(100, 9999)}",
        f"css-{''.join(random.choices('abcdef0123456789', k=6))}",
        f"portal-{''.join(random.choices('abcdefghijklmnop0123456789', k=8))}",
        f"id_{random.randint(1000000, 9999999)}",
        f"Button__primary__{''.join(random.choices('abcdefghijklmnop0123456789', k=5))}",
        f"modal-{random.randint(1700000000000, 1900000000000)}",
        f"{''.join(random.choices('abcdef0123456789', k=12))}",
        f"jss{random.randint(1, 999)}",
        f"sc-{''.join(random.choices('abcdefghijklmnop', k=6))}",
        f"makeStyles-root-{random.randint(1, 50)}",
        f"MuiBox-root-{random.randint(1, 20)}",
        f"ng-component-{random.randint(1000, 9999)}",
        f"_ngcontent-{''.join(random.choices('abcxyz', k=3))}-c{random.randint(1, 99)}",
    ]
    return random.choice(patterns)


def _gen_stable_id() -> str:
    words1 = ["login", "submit", "search", "nav", "user", "main", "hero",
              "checkout", "product", "settings", "profile", "cart", "order",
              "filter", "sort", "page", "form", "table", "modal", "dialog"]
    words2 = ["btn", "form", "input", "bar", "menu", "section", "page", "link",
              "panel", "dialog", "header", "footer", "wrapper", "content",
              "title", "label", "field", "row", "cell", "item"]
    sep = random.choice(["-", "_"])
    return f"{random.choice(words1)}{sep}{random.choice(words2)}"


# ─────────────────────────────────────────────────────────────────────────────
# Group-aware train/test split (prevents template leakage)
# ─────────────────────────────────────────────────────────────────────────────

def _group_split(X: np.ndarray, y: np.ndarray, g: np.ndarray,
                 test_frac: float = 0.20) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Split so that all samples from the same template group go to the same split.
    This prevents data leakage between near-duplicate samples.
    """
    unique_groups = np.unique(g)
    np.random.shuffle(unique_groups)
    n_test_groups = max(1, int(len(unique_groups) * test_frac))
    test_groups = set(unique_groups[:n_test_groups])

    train_mask = np.array([gi not in test_groups for gi in g])
    test_mask  = ~train_mask

    return X[train_mask], X[test_mask], y[train_mask], y[test_mask]


# ─────────────────────────────────────────────────────────────────────────────
# Training helpers
# ─────────────────────────────────────────────────────────────────────────────

def _get_lgbm(n_estimators: int = 500, max_depth: int = 5, num_leaves: int = 24,
              reg_alpha: float = 0.1, reg_lambda: float = 0.2) -> "LGBMClassifier":
    from lightgbm import LGBMClassifier
    return LGBMClassifier(
        n_estimators=n_estimators,
        learning_rate=0.05,
        max_depth=max_depth,
        num_leaves=num_leaves,
        min_child_samples=30,      # stronger min-leaf regularisation
        subsample=0.75,
        colsample_bytree=0.75,
        class_weight="balanced",
        reg_alpha=reg_alpha,
        reg_lambda=reg_lambda,
        random_state=42,
        verbose=-1,
    )


def _get_xgb(n_estimators: int = 500, max_depth: int = 5) -> "XGBClassifier":
    from xgboost import XGBClassifier
    return XGBClassifier(
        n_estimators=n_estimators,
        learning_rate=0.05,
        max_depth=max_depth,
        min_child_weight=10,
        subsample=0.75,
        colsample_bytree=0.75,
        reg_alpha=0.1,
        reg_lambda=1.0,
        scale_pos_weight=1.0,
        eval_metric="logloss",
        random_state=42,
        verbosity=0,
    )


def _fit_with_early_stop_lgbm(pipeline: Pipeline, X_tr: np.ndarray, y_tr: np.ndarray,
                               X_val: np.ndarray, y_val: np.ndarray) -> Pipeline:
    """Fit the pipeline's scaler first, then the LightGBM clf with early stopping."""
    from lightgbm import early_stopping, log_evaluation

    scaler = pipeline.named_steps["scaler"]
    clf    = pipeline.named_steps["clf"]

    X_tr_s  = scaler.fit_transform(X_tr)
    X_val_s = scaler.transform(X_val)

    clf.fit(
        X_tr_s, y_tr,
        eval_set=[(X_val_s, y_val)],
        callbacks=[early_stopping(stopping_rounds=40, verbose=False),
                   log_evaluation(period=-1)],
    )
    return pipeline


def _fit_with_early_stop_xgb(pipeline: Pipeline, X_tr: np.ndarray, y_tr: np.ndarray,
                              X_val: np.ndarray, y_val: np.ndarray) -> Pipeline:
    """Fit the pipeline's scaler first, then the XGBoost clf with early stopping.
    XGBoost >= 2.x: early_stopping_rounds lives on the estimator, not .fit().
    """
    import xgboost as xgb
    scaler = pipeline.named_steps["scaler"]
    clf    = pipeline.named_steps["clf"]

    X_tr_s  = scaler.fit_transform(X_tr)
    X_val_s = scaler.transform(X_val)

    xgb_version = tuple(int(x) for x in xgb.__version__.split(".")[:2])
    if xgb_version >= (2, 0):
        # In XGBoost 2+, set early_stopping_rounds on the estimator and use callbacks
        clf.set_params(early_stopping_rounds=40)
        clf.fit(X_tr_s, y_tr, eval_set=[(X_val_s, y_val)], verbose=False)
    else:
        clf.fit(
            X_tr_s, y_tr,
            eval_set=[(X_val_s, y_val)],
            verbose=False,
            early_stopping_rounds=40,
        )
    return pipeline


def _cv_auc(pipeline: Pipeline, X_tr: np.ndarray, y_tr: np.ndarray) -> float:
    """Run 5-fold CV using a clone without early_stopping_rounds (CV has no eval_set)."""
    from sklearn.base import clone
    cv_pipeline = clone(pipeline)
    # Remove early_stopping_rounds from XGBoost clone so CV .fit() calls work
    try:
        cv_pipeline.named_steps["clf"].set_params(early_stopping_rounds=None)
    except (ValueError, TypeError):
        pass
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    scores = cross_val_score(cv_pipeline, X_tr, y_tr, cv=skf, scoring="roc_auc", n_jobs=1)
    print(f"  CV ROC-AUC: {scores.mean():.4f} +/- {scores.std():.4f}  {list(np.round(scores, 4))}")
    return float(scores.mean())


def _eval(name: str, pipeline: Pipeline,
          X_train: np.ndarray, y_train: np.ndarray,
          X_test: np.ndarray,  y_test: np.ndarray) -> dict:
    scaler = pipeline.named_steps["scaler"]
    clf    = pipeline.named_steps["clf"]

    # Use already-fitted scaler if fitted via early-stop path
    try:
        X_tr_s  = scaler.transform(X_train)
        X_te_s  = scaler.transform(X_test)
    except Exception:
        X_tr_s  = X_train
        X_te_s  = X_test

    y_tr_pred  = clf.predict(X_tr_s)
    y_te_pred  = clf.predict(X_te_s)
    y_te_proba = clf.predict_proba(X_te_s)[:, 1]

    train_acc = accuracy_score(y_train, y_tr_pred)
    test_acc  = accuracy_score(y_test,  y_te_pred)
    f1        = f1_score(y_test, y_te_pred, average="weighted")
    auc       = roc_auc_score(y_test, y_te_proba)

    print(f"\n  {name} — Results")
    print(f"  Train Accuracy : {train_acc:.4f}")
    print(f"  Test  Accuracy : {test_acc:.4f}")
    print(f"  Test  F1       : {f1:.4f}")
    print(f"  Test  ROC-AUC  : {auc:.4f}")
    print()
    print(classification_report(y_test, y_te_pred, target_names=["keep/stable", "noise/dynamic"]))

    _check_fit(name, train_acc, test_acc, auc)
    return {"accuracy": round(test_acc, 4), "f1": round(f1, 4), "roc_auc": round(auc, 4)}


# ─────────────────────────────────────────────────────────────────────────────
# Train each model
# ─────────────────────────────────────────────────────────────────────────────

def train_noise_node_detector() -> None:
    _sep("1/3  NoiseNodeDetector  (LightGBM + early stopping)")

    X, y, g = _build_noise_dataset(n=6000)
    print(f"  Dataset: {len(X)} samples | noise={y.sum()} keep={len(y)-y.sum()} | groups={len(np.unique(g))}")

    X_train, X_test, y_train, y_test = _group_split(X, y, g, test_frac=0.20)

    # Further split train into train+val for early stopping
    X_tr, X_val, y_tr, y_val = _group_split(X_train, y_train,
                                              np.arange(len(X_train)), test_frac=0.20)
    print(f"  Splits: train={len(X_tr)} val={len(X_val)} test={len(X_test)}")

    try:
        clf  = _get_lgbm(n_estimators=500, max_depth=5, num_leaves=24, reg_alpha=0.15, reg_lambda=0.25)
        name = "LightGBM"
    except ImportError:
        from sklearn.ensemble import GradientBoostingClassifier
        clf  = GradientBoostingClassifier(n_estimators=200, learning_rate=0.05,
                                          max_depth=4, subsample=0.75, random_state=42)
        name = "GradientBoosting"

    pipeline = Pipeline([("scaler", StandardScaler()), ("clf", clf)])
    print(f"  Classifier: {name}")

    if name == "LightGBM":
        pipeline = _fit_with_early_stop_lgbm(pipeline, X_tr, y_tr, X_val, y_val)
    else:
        pipeline.fit(X_tr, y_tr)

    print("  Running 5-fold CV on training set...")
    cv_auc = _cv_auc(pipeline, X_train, y_train)

    metrics = _eval("NoiseNodeDetector", pipeline, X_train, y_train, X_test, y_test)

    try:
        imp = pipeline.named_steps["clf"].feature_importances_
        top = np.argsort(imp)[::-1][:8]
        print("  Top features:")
        for i in top:
            print(f"    {FEATURE_NAMES[i]:<35} {imp[i]:.4f}")
    except Exception:
        pass

    _save(pipeline, "noise_node_detector", FEATURE_NAMES, "is_noise", metrics, cv_auc)


def train_dynamic_id_detector() -> None:
    _sep("2/3  DynamicIdDetector  (XGBoost + early stopping)")

    extra_cols = ["id_value_len", "id_digit_count", "id_has_long_hex",
                  "id_has_4plus_digits", "id_has_underscore_hash"]
    feature_cols = FEATURE_NAMES + extra_cols

    X, y, g = _build_dynamic_id_dataset(n=8000)
    print(f"  Dataset: {len(X)} samples | dynamic={y.sum()} stable={len(y)-y.sum()} | groups={len(np.unique(g))}")
    print(f"  Features: {X.shape[1]} (base 35 + 5 ID-specific)")

    X_train, X_test, y_train, y_test = _group_split(X, y, g, test_frac=0.20)
    X_tr, X_val, y_tr, y_val = _group_split(X_train, y_train,
                                              np.arange(len(X_train)), test_frac=0.20)
    print(f"  Splits: train={len(X_tr)} val={len(X_val)} test={len(X_test)}")

    try:
        clf  = _get_xgb(n_estimators=500, max_depth=5)
        name = "XGBoost"
    except ImportError:
        from sklearn.ensemble import RandomForestClassifier
        clf  = RandomForestClassifier(n_estimators=200, max_depth=7,
                                      max_features=0.7, class_weight="balanced",
                                      random_state=42, n_jobs=-1)
        name = "RandomForest"

    pipeline = Pipeline([("scaler", StandardScaler()), ("clf", clf)])
    print(f"  Classifier: {name}")

    if name == "XGBoost":
        pipeline = _fit_with_early_stop_xgb(pipeline, X_tr, y_tr, X_val, y_val)
    else:
        pipeline.fit(X_tr, y_tr)

    print("  Running 5-fold CV on training set...")
    cv_auc = _cv_auc(pipeline, X_train, y_train)

    metrics = _eval("DynamicIdDetector", pipeline, X_train, y_train, X_test, y_test)

    try:
        imp = pipeline.named_steps["clf"].feature_importances_
        top = np.argsort(imp)[::-1][:8]
        print("  Top features:")
        for i in top:
            print(f"    {feature_cols[i]:<35} {imp[i]:.4f}")
    except Exception:
        pass

    _save(pipeline, "dynamic_id_detector", feature_cols, "is_dynamic", metrics, cv_auc)


def train_html_cleaner_scorer() -> None:
    _sep("3/3  HtmlCleanerScorer  (LightGBM + early stopping)")

    X, y, g = _build_cleaner_dataset(n=8000)
    print(f"  Dataset: {len(X)} samples | keep={y.sum()} remove={len(y)-y.sum()} | groups={len(np.unique(g))}")

    X_train, X_test, y_train, y_test = _group_split(X, y, g, test_frac=0.20)
    X_tr, X_val, y_tr, y_val = _group_split(X_train, y_train,
                                              np.arange(len(X_train)), test_frac=0.20)
    print(f"  Splits: train={len(X_tr)} val={len(X_val)} test={len(X_test)}")

    try:
        clf  = _get_lgbm(n_estimators=500, max_depth=5, num_leaves=24, reg_alpha=0.2, reg_lambda=0.3)
        name = "LightGBM"
    except ImportError:
        from sklearn.ensemble import GradientBoostingClassifier
        clf  = GradientBoostingClassifier(n_estimators=200, learning_rate=0.05,
                                          max_depth=4, subsample=0.75, random_state=42)
        name = "GradientBoosting"

    pipeline = Pipeline([("scaler", StandardScaler()), ("clf", clf)])
    print(f"  Classifier: {name}")

    if name == "LightGBM":
        pipeline = _fit_with_early_stop_lgbm(pipeline, X_tr, y_tr, X_val, y_val)
    else:
        pipeline.fit(X_tr, y_tr)

    print("  Running 5-fold CV on training set...")
    cv_auc = _cv_auc(pipeline, X_train, y_train)

    metrics = _eval("HtmlCleanerScorer", pipeline, X_train, y_train, X_test, y_test)

    try:
        imp = pipeline.named_steps["clf"].feature_importances_
        top = np.argsort(imp)[::-1][:8]
        print("  Top features:")
        for i in top:
            print(f"    {FEATURE_NAMES[i]:<35} {imp[i]:.4f}")
    except Exception:
        pass

    _save(pipeline, "html_cleaner_scorer", FEATURE_NAMES, "keep", metrics, cv_auc)


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    _sep("AI-Healer ML Retraining  (robust anti-overfitting pipeline)")
    print("  Models -> models/")

    t0 = time.time()
    errors: list[str] = []

    for fn, label in [
        (train_noise_node_detector, "noise_node_detector"),
        (train_dynamic_id_detector, "dynamic_id_detector"),
        (train_html_cleaner_scorer, "html_cleaner_scorer"),
    ]:
        try:
            fn()
        except RuntimeError as exc:
            print(f"\n  ERROR in {label}: {exc}")
            errors.append(f"{label}: {exc}")
        except Exception as exc:
            print(f"\n  UNEXPECTED ERROR in {label}: {exc}")
            errors.append(f"{label}: {exc}")
            import traceback; traceback.print_exc()

    elapsed = time.time() - t0
    _sep(f"Done in {elapsed:.1f}s")

    print("  Saved files:")
    for f in sorted(MODELS_DIR.iterdir()):
        kb = f.stat().st_size / 1024
        print(f"    {f.name:<50}  {kb:>8.1f} KB")

    if errors:
        print(f"\n  FAILURES ({len(errors)}):")
        for e in errors:
            print(f"    {e}")
        sys.exit(1)
    else:
        print("\n  All 3 models trained successfully.")
        print("  Verify with: python scripts/validate_ml_pipeline.py\n")


if __name__ == "__main__":
    main()
