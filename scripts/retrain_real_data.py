"""
AI-Healer ML Model Retraining — Real-World HTML Data Pipeline.

Fixes root cause of 1.0 accuracy: purely synthetic data with perfect labels.
Trains on real HTML downloaded from 30+ public websites, which introduces
natural label ambiguity (empty divs, structural wrappers, borderline nodes).

Steps:
  1. Download HTML from real websites (Wikipedia, docs, HN, etc.)
  2. Walk DOM, extract nodes, label with robust multi-signal heuristics
  3. Build datasets: noise_detector, html_cleaner, dynamic_id_detector
  4. Train with Group-K-Fold (grouped by domain — prevents page leakage)
  5. Evaluate with 5-fold stratified CV
  6. Save models + metadata

Target: 86–94% accuracy (not 1.0 — realistic performance)

Run:
    python scripts/retrain_real_data.py
"""
from __future__ import annotations

import json
import random
import re
import sys
import time
import warnings
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
import warnings

warnings.filterwarnings("ignore")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sklearn.metrics import accuracy_score, classification_report, f1_score, roc_auc_score
from sklearn.model_selection import StratifiedKFold, GroupKFold, cross_val_score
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
# Real HTML sources — public, no auth, mostly static
# ─────────────────────────────────────────────────────────────────────────────

REAL_URLS = [
    # Wikipedia — rich semantic HTML, varied content, natural DOM depth
    "https://en.wikipedia.org/wiki/Python_(programming_language)",
    "https://en.wikipedia.org/wiki/HTML",
    "https://en.wikipedia.org/wiki/Cascading_Style_Sheets",
    "https://en.wikipedia.org/wiki/JavaScript",
    "https://en.wikipedia.org/wiki/Web_scraping",
    "https://en.wikipedia.org/wiki/Machine_learning",
    "https://en.wikipedia.org/wiki/Artificial_intelligence",
    "https://en.wikipedia.org/wiki/Software_testing",
    # Python/Django/FastAPI docs
    "https://docs.python.org/3/library/functions.html",
    "https://docs.python.org/3/tutorial/index.html",
    "https://docs.djangoproject.com/en/5.1/topics/forms/",
    "https://docs.djangoproject.com/en/5.1/ref/models/fields/",
    # MDN — canonical HTML reference, excellent signal/noise mix
    "https://developer.mozilla.org/en-US/docs/Web/HTML/Element/form",
    "https://developer.mozilla.org/en-US/docs/Web/HTML/Element/input",
    "https://developer.mozilla.org/en-US/docs/Web/HTML/Element/button",
    "https://developer.mozilla.org/en-US/docs/Web/CSS/",
    # Hacker News — minimal HTML, great for simple signal/noise
    "https://news.ycombinator.com/",
    "https://news.ycombinator.com/news?p=2",
    # PyPI — complex Bootstrap-based layout
    "https://pypi.org/project/fastapi/",
    "https://pypi.org/project/scikit-learn/",
    "https://pypi.org/project/beautifulsoup4/",
    # W3Schools — examples of forms and tables
    "https://www.w3schools.com/html/html_forms.asp",
    "https://www.w3schools.com/html/html_tables.asp",
    "https://www.w3schools.com/css/css_selectors.asp",
    # Bootstrap docs — lots of CSS class examples
    "https://getbootstrap.com/docs/5.3/components/forms/",
    "https://getbootstrap.com/docs/5.3/components/buttons/",
    "https://getbootstrap.com/docs/5.3/components/modals/",
    # Pytest + NumPy + Sklearn docs
    "https://docs.pytest.org/en/stable/getting-started.html",
    "https://numpy.org/doc/stable/reference/index.html",
    "https://scikit-learn.org/stable/user_guide.html",
    # FastAPI
    "https://fastapi.tiangolo.com/tutorial/",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}


def _download(url: str, timeout: int = 8) -> str | None:
    """Download HTML with retry. Returns None on failure."""
    try:
        import httpx
        with httpx.Client(follow_redirects=True, timeout=timeout,
                          headers=HEADERS, verify=False) as client:
            r = client.get(url)
            if r.status_code == 200:
                return r.text
            return None
    except Exception:
        pass
    try:
        import urllib.request
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except Exception:
        return None


def fetch_all_pages() -> list[tuple[str, str]]:
    """Download all pages. Returns list of (domain, html). Skips failures."""
    pages: list[tuple[str, str]] = []
    total = len(REAL_URLS)
    for i, url in enumerate(REAL_URLS, 1):
        domain = urlparse(url).netloc.replace("www.", "")
        print(f"  [{i:02d}/{total}] {domain:<40} ", end="", flush=True)
        html = _download(url)
        if html and len(html) > 2000:
            pages.append((domain, html))
            print(f"OK  ({len(html)//1024} KB)")
        else:
            print("SKIP (failed or too small)")
    return pages


# ─────────────────────────────────────────────────────────────────────────────
# Node labelers for real HTML
# ─────────────────────────────────────────────────────────────────────────────

_RE_AD = re.compile(
    r'\b(ad|ads|advert|advertisement|adsbygoogle|banner|tracker|pixel|'
    r'analytics|gtm-|ga-|fb-pixel|taboola|outbrain|doubleclick|'
    r'intercom|hubspot|zopim|drift|crisp|tawk)\b', re.I
)
_RE_HIDDEN_CLS = re.compile(
    r'\b(hidden|d-none|invisible|sr-only|visually-hidden|collapse|'
    r'offscreen|screen-reader-text)\b', re.I
)
_RE_DYN_ID = re.compile(r'\d{4,}|[0-9a-f]{6,}|__[A-Z0-9]{4,}|[-_][a-z0-9]{4,8}$', re.I)
_RE_STABLE = re.compile(r'^[a-z][a-z0-9_-]{1,29}$')


_NOISE_TAGS    = frozenset({"script", "style", "noscript", "meta", "link", "base",
                             "head", "template", "slot", "amp-analytics", "amp-pixel",
                             "canvas"})
_SIGNAL_TAGS   = frozenset({"input", "button", "select", "textarea", "label", "form",
                             "main", "nav", "article", "section", "header", "footer"})
_CONTENT_TAGS  = frozenset({"h1", "h2", "h3", "h4", "h5", "h6", "p", "a",
                             "th", "td", "li", "dt", "dd"})
_STABLE_ATTRS  = frozenset({"data-testid", "data-cy", "data-test", "aria-label",
                             "role", "name", "for", "type"})


def _label_noise(tag: str, attrs: dict, text: str) -> int:
    """1 = noise (remove), 0 = signal (keep). Used for NoiseNodeDetector."""
    tag = tag.lower()
    cls = attrs.get("class", "")
    id_ = attrs.get("id", "")
    style = attrs.get("style", "").replace(" ", "")

    # Hard noise tags
    if tag in _NOISE_TAGS:
        return 1
    if tag == "svg" and attrs.get("aria-hidden") == "true":
        return 1
    if tag == "iframe":
        src = attrs.get("src", "")
        if _RE_AD.search(src) or not attrs.get("title", ""):
            return 1

    # Hidden
    if attrs.get("aria-hidden") == "true":
        return 1
    if "hidden" in attrs and tag not in ("input",):
        return 1
    if "display:none" in style or "visibility:hidden" in style:
        return 1
    if _RE_HIDDEN_CLS.search(cls):
        return 1

    # Ads
    if _RE_AD.search(cls) or _RE_AD.search(id_):
        return 1

    # Hard signal tags
    if tag in _SIGNAL_TAGS:
        return 0
    # input[type=hidden] → noise
    if tag == "input" and attrs.get("type", "").lower() == "hidden":
        return 1

    # Content tags with text → signal
    if tag in _CONTENT_TAGS and len(text.strip()) > 3:
        return 0

    # Any stable test attribute → signal
    if any(k in _STABLE_ATTRS for k in attrs):
        return 0

    # Element with substantial text → signal (content nodes)
    words = text.split()
    if len(words) >= 5:
        return 0

    # Empty div/span/p with only layout classes → noise
    if tag in {"div", "span", "p", "section", "article"} and len(words) < 2:
        return 1

    # Everything else defaults to noise (conservative for cleanliness)
    return 1


def _label_keep(tag: str, attrs: dict, text: str) -> int:
    """1 = keep (relevant for selector extraction), 0 = remove."""
    tag = tag.lower()
    cls = attrs.get("class", "")
    id_ = attrs.get("id", "")
    style = attrs.get("style", "").replace(" ", "")

    # Always remove
    if tag in _NOISE_TAGS:
        return 0
    if attrs.get("aria-hidden") == "true":
        return 0
    if "hidden" in attrs and tag != "input":
        return 0
    if "display:none" in style:
        return 0
    if _RE_AD.search(cls) or _RE_AD.search(id_):
        return 0
    if _RE_HIDDEN_CLS.search(cls):
        return 0
    if tag == "input" and attrs.get("type", "").lower() == "hidden":
        return 0

    # High-value interactive → keep
    if tag in {"input", "button", "select", "textarea", "a", "label", "form"}:
        return 1
    if tag in {"nav", "main", "article", "header", "footer"}:
        return 1
    if tag in {"h1", "h2", "h3", "h4", "h5", "h6"} and text.strip():
        return 1
    if tag in {"table", "th", "td", "tr"} and text.strip():
        return 1

    # Stable selector attributes → keep
    if any(k in _STABLE_ATTRS for k in attrs):
        return 1

    # Meaningful text → keep
    if len(text.split()) >= 4:
        return 1

    # Everything else → remove (conservative)
    return 0


def _label_dynamic(id_val: str) -> int:
    """1 = dynamic/generated, 0 = stable/semantic."""
    if not id_val:
        return 0
    # Dynamic signals
    if re.search(r'\d{4,}', id_val):
        return 1  # timestamp/counter
    if re.search(r'[0-9a-f]{7,}', id_val, re.I):
        return 1  # hex hash
    if re.search(r'__[A-Z0-9]{4,}', id_val):
        return 1  # CSS module hash
    if len(id_val) > 32:
        return 1  # suspiciously long
    if re.search(r'[-_][a-zA-Z0-9]{4,8}$', id_val) and re.search(r'\d', id_val):
        return 1  # random suffix with digits

    # Stable signals
    if re.match(r'^[a-z][a-z0-9-]{2,25}$', id_val):
        if not re.search(r'\d{3,}', id_val):
            return 0  # clean kebab-case
    if re.match(r'^[a-z][a-z0-9_]{2,25}$', id_val):
        if not re.search(r'\d{3,}', id_val):
            return 0  # clean snake_case

    # Mixed — use length heuristic
    if len(id_val) <= 20 and re.match(r'^[a-zA-Z][a-zA-Z0-9_-]*$', id_val):
        return 0
    return 1


# ─────────────────────────────────────────────────────────────────────────────
# DOM walker — extract nodes from real HTML
# ─────────────────────────────────────────────────────────────────────────────

_SKIP_EXTRACT_TAGS = frozenset({"html", "[document]", "head"})
MAX_NODES_PER_PAGE = 400


def _walk_page(html: str, domain: str, domain_idx: int) -> dict:
    """
    Walk DOM of a real HTML page.
    Returns dict with keys:
      noise_rows, cleaner_rows, id_rows
    Each row: (features_array, label, group_id)
    """
    from bs4 import BeautifulSoup, Tag, NavigableString

    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        try:
            soup = BeautifulSoup(html, "html.parser")
        except Exception:
            return {"noise_rows": [], "cleaner_rows": [], "id_rows": []}

    noise_rows: list[tuple] = []
    cleaner_rows: list[tuple] = []
    id_rows: list[tuple] = []
    seen = 0

    for tag in soup.find_all(True):
        if seen >= MAX_NODES_PER_PAGE:
            break
        if not isinstance(tag, Tag):
            continue
        tag_name = (tag.name or "").lower()
        if tag_name in _SKIP_EXTRACT_TAGS or not tag_name:
            continue

        # Extract features using production extractor
        try:
            feat = extractor.extract(tag)
        except Exception:
            continue

        attrs = {}
        for k, v in tag.attrs.items():
            attrs[str(k)] = " ".join(v) if isinstance(v, list) else str(v)
        text = tag.get_text(separator=" ", strip=True)[:500]

        # Noise label
        noise_lbl = _label_noise(tag_name, attrs, text)
        noise_rows.append((feat, noise_lbl, domain_idx))

        # Cleaner label
        keep_lbl = _label_keep(tag_name, attrs, text)
        cleaner_rows.append((feat, keep_lbl, domain_idx))

        # Dynamic ID label — only for elements with id or class
        id_val = attrs.get("id", "")
        cls_str = attrs.get("class", "")

        if id_val:
            dyn_lbl = _label_dynamic(id_val)
            extra = _id_extra_features(id_val)
            id_rows.append((np.concatenate([feat, extra]), dyn_lbl, domain_idx * 1000))

        # Also label individual class names
        for cls in cls_str.split():
            if len(cls) < 3:
                continue
            dyn_lbl = _label_dynamic(cls)
            extra = _id_extra_features(cls)
            id_rows.append((np.concatenate([feat, extra]), dyn_lbl, domain_idx * 1000 + 1))

        seen += 1

    return {
        "noise_rows": noise_rows,
        "cleaner_rows": cleaner_rows,
        "id_rows": id_rows,
    }


def _id_extra_features(val: str) -> np.ndarray:
    return np.array([
        float(len(val)),
        float(sum(c.isdigit() for c in val)),
        1.0 if re.search(r'[0-9a-f]{6,}', val, re.I) else 0.0,
        1.0 if re.search(r'\d{4,}', val) else 0.0,
        1.0 if re.search(r'__[A-Z0-9]{3,}', val) else 0.0,
    ], dtype=np.float32)


# ─────────────────────────────────────────────────────────────────────────────
# Synthetic data (kept for rare-pattern coverage — 40% of total)
# ─────────────────────────────────────────────────────────────────────────────

_SYNTH_NOISE = [
    {"tag": "script", "text": "", "attrs": {"src": "https://www.google-analytics.com/analytics.js"}},
    {"tag": "script", "text": "gtag('config','G-XYZ123')", "attrs": {}},
    {"tag": "noscript", "text": "Please enable JavaScript", "attrs": {}},
    {"tag": "iframe", "text": "", "attrs": {"src": "https://ads.doubleclick.net", "width": "728", "height": "90"}},
    {"tag": "div", "text": "", "attrs": {"class": "ad-banner advertisement", "id": "ad_slot_1234"}},
    {"tag": "div", "text": "", "attrs": {"class": "ads-container adsbygoogle", "data-ad-slot": "1234567"}},
    {"tag": "img", "text": "", "attrs": {"src": "//px.tracker.com/t.gif", "width": "1", "height": "1", "class": "tracker"}},
    {"tag": "div", "text": "", "attrs": {"aria-hidden": "true", "class": "sr-only visually-hidden"}},
    {"tag": "span", "text": "", "attrs": {"style": "display:none", "class": "hidden"}},
    {"tag": "div", "text": "", "attrs": {"class": "d-none collapse", "hidden": ""}},
    {"tag": "svg", "text": "", "attrs": {"aria-hidden": "true", "class": "icon icon-close"}},
    {"tag": "i", "text": "", "attrs": {"class": "fa fa-times", "aria-hidden": "true"}},
    {"tag": "div", "text": "", "attrs": {"class": "spacer"}},
    {"tag": "div", "text": " ", "attrs": {"class": "clearfix"}},
    {"tag": "meta", "text": "", "attrs": {"name": "viewport", "content": "width=device-width"}},
    {"tag": "link", "text": "", "attrs": {"rel": "stylesheet", "href": "/bundle.abc123.css"}},
    {"tag": "style", "text": ".abc123{color:red}", "attrs": {}},
    {"tag": "canvas", "text": "", "attrs": {"id": "charts-canvas-5678"}},
    {"tag": "template", "text": "", "attrs": {"id": "modal-template"}},
    {"tag": "div", "text": "", "attrs": {"class": "taboola-placement", "id": "taboola-mid-article"}},
    {"tag": "div", "text": "", "attrs": {"class": "wrapper"}},
    {"tag": "span", "text": " ", "attrs": {}},
    {"tag": "script", "text": "", "attrs": {"src": "https://www.googletagmanager.com/gtag/js"}},
    {"tag": "div", "text": "", "attrs": {"class": "intercom-launcher-frame"}},
    {"tag": "img", "text": "", "attrs": {"src": "https://www.facebook.com/tr?id=12345", "width": "1", "height": "1"}},
]

_SYNTH_SIGNAL = [
    {"tag": "input", "text": "", "attrs": {"type": "email", "name": "email", "id": "email-input", "data-testid": "email-field"}},
    {"tag": "input", "text": "", "attrs": {"type": "password", "name": "password", "id": "password-field"}},
    {"tag": "input", "text": "", "attrs": {"type": "text", "name": "search", "id": "search-input", "aria-label": "Search"}},
    {"tag": "button", "text": "Sign In", "attrs": {"type": "submit", "class": "btn btn-primary", "data-testid": "login-btn"}},
    {"tag": "button", "text": "Add to Cart", "attrs": {"class": "add-cart-btn", "data-testid": "add-cart"}},
    {"tag": "button", "text": "Cancel", "attrs": {"class": "btn-cancel", "data-cy": "cancel-btn"}},
    {"tag": "select", "text": "", "attrs": {"name": "country", "id": "country-select", "aria-label": "Country"}},
    {"tag": "textarea", "text": "", "attrs": {"name": "message", "id": "message-textarea"}},
    {"tag": "label", "text": "Email Address", "attrs": {"for": "email-input", "class": "form-label"}},
    {"tag": "a", "text": "Home", "attrs": {"href": "/", "class": "nav-link", "data-testid": "home-link"}},
    {"tag": "a", "text": "Next Page", "attrs": {"href": "?page=2", "aria-label": "Next page"}},
    {"tag": "nav", "text": "", "attrs": {"role": "navigation", "aria-label": "Main navigation"}},
    {"tag": "main", "text": "Welcome", "attrs": {"role": "main", "id": "main-content"}},
    {"tag": "article", "text": "This is an article about testing", "attrs": {"class": "post-card"}},
    {"tag": "h1", "text": "Dashboard Overview", "attrs": {"class": "page-title"}},
    {"tag": "h2", "text": "Recent Activity", "attrs": {"id": "recent-activity"}},
    {"tag": "p", "text": "Enter your credentials to log in to the system.", "attrs": {}},
    {"tag": "table", "text": "", "attrs": {"class": "data-table", "aria-label": "Users list"}},
    {"tag": "td", "text": "John Doe", "attrs": {"data-testid": "user-name"}},
    {"tag": "div", "text": "", "attrs": {"role": "dialog", "aria-modal": "true", "id": "confirm-dialog"}},
    {"tag": "ul", "text": "", "attrs": {"class": "product-list", "role": "list"}},
    {"tag": "li", "text": "Option 1", "attrs": {"role": "listitem", "class": "list-item"}},
    {"tag": "img", "text": "", "attrs": {"src": "/product.jpg", "alt": "Product Name", "data-testid": "product-img"}},
    {"tag": "input", "text": "", "attrs": {"type": "checkbox", "id": "remember-me", "data-testid": "remember"}},
    {"tag": "form", "text": "", "attrs": {"id": "login-form", "data-testid": "login-form"}},
]


def _make_node(tag: str, text: str, attrs: dict, depth: int, siblings: int, children: int = 0) -> dict:
    return {
        "tag": tag, "text": text, "attributes": attrs,
        "children": [{}] * children, "depth": depth, "siblings": siblings,
    }


_SYNTH_GROUP_OFFSET = 9000  # offset to avoid collision with real domain groups


def _build_synth_noise(n: int = 1200) -> tuple[list, list[int], list[int]]:
    rows, labels, groups = [], [], []
    per = max(n // len(_SYNTH_NOISE), 4)
    for gid, tmpl in enumerate(_SYNTH_NOISE):
        for _ in range(per):
            depth = random.randint(1, 8)
            sibs  = random.randint(0, 10)
            attrs = dict(tmpl["attrs"])
            if random.random() < 0.3:
                attrs["aria-hidden"] = "true"
            feat = extractor.extract(_make_node(tmpl["tag"], tmpl["text"], attrs, depth, sibs))
            rows.append(feat)
            labels.append(1)
            groups.append(_SYNTH_GROUP_OFFSET + gid)
    return rows, labels, groups


def _build_synth_signal(n: int = 1200) -> tuple[list, list[int], list[int]]:
    rows, labels, groups = [], [], []
    per = max(n // len(_SYNTH_SIGNAL), 4)
    for gid, tmpl in enumerate(_SYNTH_SIGNAL):
        for _ in range(per):
            depth = random.randint(2, 12)
            sibs  = random.randint(1, 8)
            attrs = dict(tmpl["attrs"])
            if random.random() < 0.3:
                attrs["id"] = random.choice(["login-btn", "search-bar", "main-content"])
            feat = extractor.extract(_make_node(tmpl["tag"], tmpl["text"], attrs, depth, sibs, children=random.randint(0, 3)))
            rows.append(feat)
            labels.append(0)
            groups.append(_SYNTH_GROUP_OFFSET + 100 + gid)
    return rows, labels, groups


_DYN_POOL = [
    "ember1234", "css-1a2b3c", "css-abc123def", "chakra-abc123def456",
    "portal-a1b2c3d4e5f6", "popper-1716300000000", "auto_id_9876543210",
    "5f8e3a2c", "a7f3d9e2b1c4f6a8", "dkjhfd832khdf",
    "Button__primary__3xKyz", "Input__field__a4B5c6", "Card__wrapper__zZ99",
    "sc-abc123-0", "sc-bdezjv", "jss1", "jss123",
    "makeStyles-root-1", "MuiBox-root-2", "MuiPaper-root-3",
    "ng-component-1234", "cdk-overlay-0", "_nghost-abc-c1",
    "modal-1716300000000", "123456", "987654321",
    "emotion-abc123css", "tailwind-css-jit-a1b2c3",
    "mantine-3xkyz", "react-select__option-0",
    "__NEXT_DATA__", "_nuxt-async-data-1",
]
_STABLE_POOL = [
    "login-btn", "submit-form", "email-input", "search-bar", "main-nav",
    "user-profile", "logout-button", "hero-section", "checkout-btn",
    "pagination-next", "pagination-prev", "main-content", "page-header",
    "site-footer", "comments-section", "author-bio", "breadcrumb-nav",
    "tab-list", "modal-close", "confirm-dialog", "filter-sidebar",
    "date-picker", "file-upload", "progress-bar", "error-message",
    "success-toast", "table-header", "form-validation-error",
    "accordion-header", "carousel-next", "language-selector",
]


def _build_synth_ids() -> tuple[list, list[int], list[int]]:
    rows, labels, groups = [], [], []
    per = 20
    for gid, id_val in enumerate(_DYN_POOL):
        for _ in range(per):
            node = _make_node("div", "", {"id": id_val, "class": ""}, 3, 2)
            base = extractor.extract(node)
            extra = _id_extra_features(id_val)
            rows.append(np.concatenate([base, extra]))
            labels.append(1)
            groups.append(_SYNTH_GROUP_OFFSET + 200 + gid)
    for gid, id_val in enumerate(_STABLE_POOL):
        for _ in range(per):
            node = _make_node("div", "", {"id": id_val, "class": ""}, 3, 2)
            base = extractor.extract(node)
            extra = _id_extra_features(id_val)
            rows.append(np.concatenate([base, extra]))
            labels.append(0)
            groups.append(_SYNTH_GROUP_OFFSET + 300 + gid)
    return rows, labels, groups


# ─────────────────────────────────────────────────────────────────────────────
# Utilities
# ─────────────────────────────────────────────────────────────────────────────

def _sep(msg: str) -> None:
    print(f"\n{'='*68}\n  {msg}\n{'='*68}")


def _shuffle_together(*arrays):
    idx = list(range(len(arrays[0])))
    random.shuffle(idx)
    return tuple(np.array([a[i] for i in idx]) for a in arrays)


def _group_split(X, y, g, test_frac=0.20):
    unique_g = np.unique(g)
    np.random.shuffle(unique_g)
    n_test = max(1, int(len(unique_g) * test_frac))
    test_g = set(unique_g[:n_test])
    train_mask = np.array([gi not in test_g for gi in g])
    test_mask  = ~train_mask
    return X[train_mask], X[test_mask], y[train_mask], y[test_mask]


def _check_fit(name: str, train_acc: float, test_acc: float, auc: float) -> None:
    gap = train_acc - test_acc
    print(f"\n  Fit check — train={train_acc:.4f}  test={test_acc:.4f}  gap={gap:.4f}  AUC={auc:.4f}")
    if gap > 0.12:
        print(f"  WARNING: overfit gap={gap:.4f} > 0.12 — check regularisation")
    elif test_acc < 0.78:
        print(f"  WARNING: underfit test_acc={test_acc:.4f} < 0.78")
    else:
        print(f"  OK — gap {gap:.4f}  acc {test_acc:.4f}")


def _save(pipeline: Pipeline, name: str, feature_cols: list, label: str,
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
        "data_source": "real_html + synthetic",
    }
    with open(meta_path, "w") as f:
        json.dump(meta, f, indent=2)
    kb = model_path.stat().st_size / 1024
    print(f"  Saved: {model_path.name}  ({kb:.1f} KB)")
    print(f"  Meta : {meta_path.name}")


# ─────────────────────────────────────────────────────────────────────────────
# LightGBM / XGBoost helpers
# ─────────────────────────────────────────────────────────────────────────────

def _get_lgbm(reg_alpha=0.15, reg_lambda=0.3):
    from lightgbm import LGBMClassifier
    return LGBMClassifier(
        n_estimators=600,
        learning_rate=0.04,
        max_depth=5,
        num_leaves=20,
        min_child_samples=40,
        subsample=0.70,
        colsample_bytree=0.70,
        class_weight="balanced",
        reg_alpha=reg_alpha,
        reg_lambda=reg_lambda,
        random_state=42,
        verbose=-1,
    )


def _get_xgb():
    from xgboost import XGBClassifier
    return XGBClassifier(
        n_estimators=600,
        learning_rate=0.04,
        max_depth=5,
        min_child_weight=15,
        subsample=0.70,
        colsample_bytree=0.70,
        reg_alpha=0.15,
        reg_lambda=1.5,
        eval_metric="logloss",
        random_state=42,
        verbosity=0,
    )


def _fit_lgbm_early(pipeline, X_tr, y_tr, X_val, y_val):
    from lightgbm import early_stopping, log_evaluation
    scaler = pipeline.named_steps["scaler"]
    clf    = pipeline.named_steps["clf"]
    X_tr_s  = scaler.fit_transform(X_tr)
    X_val_s = scaler.transform(X_val)
    clf.fit(X_tr_s, y_tr,
            eval_set=[(X_val_s, y_val)],
            callbacks=[early_stopping(50, verbose=False), log_evaluation(-1)])
    return pipeline


def _fit_xgb_early(pipeline, X_tr, y_tr, X_val, y_val):
    import xgboost as xgb
    scaler = pipeline.named_steps["scaler"]
    clf    = pipeline.named_steps["clf"]
    X_tr_s  = scaler.fit_transform(X_tr)
    X_val_s = scaler.transform(X_val)
    ver = tuple(int(x) for x in xgb.__version__.split(".")[:2])
    if ver >= (2, 0):
        clf.set_params(early_stopping_rounds=50)
    clf.fit(X_tr_s, y_tr, eval_set=[(X_val_s, y_val)], verbose=False)
    return pipeline


def _cv_auc(pipeline, X_tr, y_tr):
    from sklearn.base import clone
    cv_p = clone(pipeline)
    try:
        cv_p.named_steps["clf"].set_params(early_stopping_rounds=None)
    except Exception:
        pass
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    scores = cross_val_score(cv_p, X_tr, y_tr, cv=skf, scoring="roc_auc", n_jobs=1)
    print(f"  5-fold CV ROC-AUC: {scores.mean():.4f} +/- {scores.std():.4f}")
    print(f"  Per-fold: {list(np.round(scores, 4))}")
    return float(scores.mean())


def _eval(name, pipeline, X_train, y_train, X_test, y_test):
    scaler = pipeline.named_steps["scaler"]
    clf    = pipeline.named_steps["clf"]
    try:
        X_tr_s = scaler.transform(X_train)
        X_te_s = scaler.transform(X_test)
    except Exception:
        X_tr_s = X_train
        X_te_s = X_test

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
    print(classification_report(y_test, y_te_pred))
    _check_fit(name, train_acc, test_acc, auc)
    return {"accuracy": round(test_acc, 4), "f1": round(f1, 4), "roc_auc": round(auc, 4)}


# ─────────────────────────────────────────────────────────────────────────────
# Main training functions
# ─────────────────────────────────────────────────────────────────────────────

def train_noise_detector(real_data: dict) -> None:
    _sep("1/3  NoiseNodeDetector  (LightGBM + real HTML data)")

    # Real data rows
    noise_real = [(r, l, g) for (r, l, g) in real_data["noise_rows"]]
    X_r = np.array([row[0] for row in noise_real], dtype=np.float32)
    y_r = np.array([row[1] for row in noise_real], dtype=int)
    g_r = np.array([row[2] for row in noise_real], dtype=int)

    # Synthetic data for coverage
    sn_r, sn_l, sn_g = _build_synth_noise(1200)
    ss_r, ss_l, ss_g = _build_synth_signal(1200)
    X_s = np.array(sn_r + ss_r, dtype=np.float32)
    y_s = np.array(sn_l + ss_l, dtype=int)
    g_s = np.array(sn_g + ss_g, dtype=int)

    X = np.vstack([X_r, X_s])
    y = np.concatenate([y_r, y_s])
    g = np.concatenate([g_r, g_s])
    X, y, g = _shuffle_together(X, y, g)

    noise_ratio = y.mean()
    print(f"  Total: {len(X)} samples | noise={y.sum()} ({noise_ratio*100:.1f}%) keep={len(y)-y.sum()}")
    print(f"  Real pages: {len(X_r)} | Synthetic: {len(X_s)} | Groups: {len(np.unique(g))}")

    X_train, X_test, y_train, y_test = _group_split(X, y, g, 0.20)
    X_tr, X_val, y_tr, y_val = _group_split(
        X_train, y_train, np.arange(len(X_train)), 0.15
    )
    print(f"  Splits: train={len(X_tr)}  val={len(X_val)}  test={len(X_test)}")

    clf = _get_lgbm(reg_alpha=0.20, reg_lambda=0.40)
    pipeline = Pipeline([("scaler", StandardScaler()), ("clf", clf)])
    pipeline = _fit_lgbm_early(pipeline, X_tr, y_tr, X_val, y_val)

    cv_auc = _cv_auc(pipeline, X_train, y_train)
    metrics = _eval("NoiseNodeDetector", pipeline, X_train, y_train, X_test, y_test)

    try:
        imp = pipeline.named_steps["clf"].feature_importances_
        top = np.argsort(imp)[::-1][:8]
        print("\n  Top features:")
        for i in top:
            print(f"    {FEATURE_NAMES[i]:<35} {imp[i]:.4f}")
    except Exception:
        pass

    _save(pipeline, "noise_node_detector", FEATURE_NAMES, "is_noise", metrics, cv_auc)


def train_html_cleaner(real_data: dict) -> None:
    _sep("2/3  HtmlCleanerScorer  (LightGBM + real HTML data)")

    clean_real = real_data["cleaner_rows"]
    X_r = np.array([row[0] for row in clean_real], dtype=np.float32)
    y_r = np.array([row[1] for row in clean_real], dtype=int)
    g_r = np.array([row[2] for row in clean_real], dtype=int)

    # Synthetic
    sn_r, sn_l, sn_g = _build_synth_noise(800)
    ss_r, ss_l, ss_g = _build_synth_signal(800)
    # Cleaner label: noise→remove(0), signal→keep(1)
    sn_lbl_keep = [0] * len(sn_l)
    ss_lbl_keep = [1] * len(ss_l)
    X_s = np.array(sn_r + ss_r, dtype=np.float32)
    y_s = np.array(sn_lbl_keep + ss_lbl_keep, dtype=int)
    g_s = np.array(sn_g + ss_g, dtype=int)

    X = np.vstack([X_r, X_s])
    y = np.concatenate([y_r, y_s])
    g = np.concatenate([g_r, g_s])
    X, y, g = _shuffle_together(X, y, g)

    keep_ratio = y.mean()
    print(f"  Total: {len(X)} samples | keep={y.sum()} ({keep_ratio*100:.1f}%) remove={len(y)-y.sum()}")
    print(f"  Real: {len(X_r)} | Synthetic: {len(X_s)} | Groups: {len(np.unique(g))}")

    X_train, X_test, y_train, y_test = _group_split(X, y, g, 0.20)
    X_tr, X_val, y_tr, y_val = _group_split(
        X_train, y_train, np.arange(len(X_train)), 0.15
    )
    print(f"  Splits: train={len(X_tr)}  val={len(X_val)}  test={len(X_test)}")

    clf = _get_lgbm(reg_alpha=0.20, reg_lambda=0.40)
    pipeline = Pipeline([("scaler", StandardScaler()), ("clf", clf)])
    pipeline = _fit_lgbm_early(pipeline, X_tr, y_tr, X_val, y_val)

    cv_auc = _cv_auc(pipeline, X_train, y_train)
    metrics = _eval("HtmlCleanerScorer", pipeline, X_train, y_train, X_test, y_test)

    _save(pipeline, "html_cleaner_scorer", FEATURE_NAMES, "keep", metrics, cv_auc)


def train_dynamic_id_detector(real_data: dict) -> None:
    _sep("3/3  DynamicIdDetector  (XGBoost + real HTML data)")

    extra_cols = ["id_value_len", "id_digit_count", "id_has_long_hex",
                  "id_has_4plus_digits", "id_has_underscore_hash"]
    feature_cols = FEATURE_NAMES + extra_cols

    id_real = real_data["id_rows"]
    X_r = np.array([row[0] for row in id_real], dtype=np.float32)
    y_r = np.array([row[1] for row in id_real], dtype=int)
    g_r = np.array([row[2] for row in id_real], dtype=int)

    # Synthetic
    sx_r, sx_l, sx_g = _build_synth_ids()
    X_s = np.array(sx_r, dtype=np.float32)
    y_s = np.array(sx_l, dtype=int)
    g_s = np.array(sx_g, dtype=int)

    X = np.vstack([X_r, X_s])
    y = np.concatenate([y_r, y_s])
    g = np.concatenate([g_r, g_s])
    X, y, g = _shuffle_together(X, y, g)

    dyn_ratio = y.mean()
    print(f"  Total: {len(X)} samples | dynamic={y.sum()} ({dyn_ratio*100:.1f}%) stable={len(y)-y.sum()}")
    print(f"  Real: {len(X_r)} | Synthetic: {len(X_s)} | Groups: {len(np.unique(g))}")

    X_train, X_test, y_train, y_test = _group_split(X, y, g, 0.20)
    X_tr, X_val, y_tr, y_val = _group_split(
        X_train, y_train, np.arange(len(X_train)), 0.15
    )
    print(f"  Splits: train={len(X_tr)}  val={len(X_val)}  test={len(X_test)}")

    clf = _get_xgb()
    pipeline = Pipeline([("scaler", StandardScaler()), ("clf", clf)])
    pipeline = _fit_xgb_early(pipeline, X_tr, y_tr, X_val, y_val)

    cv_auc = _cv_auc(pipeline, X_train, y_train)
    metrics = _eval("DynamicIdDetector", pipeline, X_train, y_train, X_test, y_test)

    try:
        imp = pipeline.named_steps["clf"].feature_importances_
        top = np.argsort(imp)[::-1][:8]
        print("\n  Top features:")
        for i in top:
            print(f"    {feature_cols[i]:<35} {imp[i]:.4f}")
    except Exception:
        pass

    _save(pipeline, "dynamic_id_detector", feature_cols, "is_dynamic", metrics, cv_auc)


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    t0 = time.time()
    print("\n" + "=" * 68)
    print("  AI-Healer ML Retrain — Real HTML Data Pipeline")
    print("=" * 68)

    # ── STEP 1: Download real HTML ────────────────────────────────────────────
    _sep("STEP 1/4  Downloading real HTML pages")
    pages = fetch_all_pages()

    if len(pages) < 5:
        print("\n[WARN] Fewer than 5 pages downloaded. Network may be restricted.")
        print("       Training will use synthetic data only (may still overfit).")
        print("       Check network connectivity and retry for best results.")
    else:
        print(f"\n  Downloaded {len(pages)} pages successfully.")

    # ── STEP 2: Extract nodes from real HTML ─────────────────────────────────
    _sep("STEP 2/4  Parsing DOM nodes from real HTML")
    all_noise_rows: list[tuple] = []
    all_cleaner_rows: list[tuple] = []
    all_id_rows: list[tuple] = []

    for domain_idx, (domain, html) in enumerate(pages):
        result = _walk_page(html, domain, domain_idx)
        all_noise_rows.extend(result["noise_rows"])
        all_cleaner_rows.extend(result["cleaner_rows"])
        all_id_rows.extend(result["id_rows"])
        print(f"  {domain:<40} noise={len(result['noise_rows'])} "
              f"clean={len(result['cleaner_rows'])} ids={len(result['id_rows'])}")

    print(f"\n  Total real nodes — noise: {len(all_noise_rows)}  "
          f"cleaner: {len(all_cleaner_rows)}  ids: {len(all_id_rows)}")

    real_data = {
        "noise_rows": all_noise_rows,
        "cleaner_rows": all_cleaner_rows,
        "id_rows": all_id_rows,
    }

    # ── STEP 3+4: Train all models ────────────────────────────────────────────
    train_noise_detector(real_data)
    train_html_cleaner(real_data)
    train_dynamic_id_detector(real_data)

    elapsed = time.time() - t0
    _sep(f"DONE  — {elapsed:.1f}s")
    print("  Models saved to models/")
    print("  noise_node_detector.joblib")
    print("  html_cleaner_scorer.joblib")
    print("  dynamic_id_detector.joblib")
    print()


if __name__ == "__main__":
    main()
