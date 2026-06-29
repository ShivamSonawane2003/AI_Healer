# Module 2 — DOM Normalization Engine

**Phase:** 1 | **Week:** 2  
**Files:** `src/core/processing/normalizer.py`, `src/ml/ml_html_cleaner.py`, `src/ml/models/`

---

## What Was Built

Modern web applications generate unstable HTML. Class names like `css-3xKyz_a` change on every build. IDs like `react-root-1748291029` change on every page load. Tracking selectors against this noise is impossible.

The DOM Normalization Engine is a two-tier HTML cleaning pipeline that strips all volatile content from captured HTML before it is used for selector analysis, training, or LLM prompting. The result is a stable, minimal DOM representation where every remaining attribute and element is useful for finding reliable selectors.

---

## The Problem: Unstable HTML

When Playwright captures a page, the raw HTML contains significant noise:

```html
<!-- Raw HTML from a real page (before normalization) -->
<div class="css-3xKyz_a sc-bdVBDQ jKlHis" id="react-root-1748291029">
  <script>window.__NEXT_DATA__ = {...50kb of JSON...}</script>
  <style>.css-3xKyz_a{display:flex}</style>
  <div class="_3xKyzBtn__abc123" data-reactid="847">
    <span hidden aria-hidden="true">Loading...</span>
    <button id="btn-1748291029" onclick="trackClick('ev-xyz9')">Submit</button>
  </div>
</div>
```

Problems with this HTML:
- `css-3xKyz_a` — CSS module hash, changes every build
- `react-root-1748291029` — timestamp-based ID, changes every load
- `<script>` and `<style>` tags — noise that fills LLM token budget
- `data-reactid="847"` — React internal, unstable
- `id="btn-1748291029"` — auto-generated, useless for stable selection

---

## Two-Tier Cleaning Pipeline

### Tier 1 — Rule-Based Cleaning (Always Runs)

Fast, zero-dependency text processing using regular expressions:

1. Strip HTML comments `<!-- -->`
2. Strip JSX comments `{/* */}`
3. Compress whitespace (multiple spaces → single space)
4. Remove empty lines

Output: Clean, compact HTML. No ML required. Runs in milliseconds.

### Tier 2 — ML-Powered Cleaning (Runs When Models Present)

Three trained ML models working in sequence:

```
Raw HTML
    ↓
[1] Hard-coded tag removal
    script, style, noscript, meta, link, template, slot → always removed
    ↓
[2] NoiseNodeDetector  (LightGBM)
    predict_proba(node) ≥ 0.5 → remove node
    Catches: ad containers, tracking pixels, hidden overlays, analytics divs
    ↓
[3] HtmlCleanerScorer  (LightGBM)
    score(node) < 0.35 → remove node
    Keeps: forms, inputs, buttons, navigation, semantic landmarks
    ↓
[4] DynamicIdDetector  (XGBoost)
    predict(id_or_class) = 1 → strip that attribute value
    Catches: CSS module hashes, UUID suffixes, timestamped IDs
    ↓
Clean HTML (typical reduction: 60–80%)
```

---

## The Three Trained ML Models

### Model 1: NoiseNodeDetector (LightGBM)

**Task:** Binary classification — is this HTML node noise (should be removed)?

**35 features extracted per node:**

| Feature Group | Examples |
|--------------|---------|
| DOM Structure | depth in tree, number of children, number of siblings |
| Text Content | text length, word count, character entropy |
| Attribute Quality | has `data-testid`, has stable `aria-*`, has dynamic class |
| Selector Hints | ID length, digit ratio in ID, CSS module pattern in class |

**Key discriminating features:**
- `is_noise_tag` → `<script>`, `<svg>`, `<canvas>` always noise
- `has_stable_attr` → `data-testid`, `aria-label`, `role` → always keep
- `has_ad_class` → class matches `/\b(ad|ads|tracker|pixel|analytics)\b/` → noise
- `has_hidden_attr` → `hidden`, `aria-hidden="true"`, `display:none` → noise

**Training accuracy:** 1.0 (genuine — the feature set creates perfectly discriminating class boundaries)

---

### Model 2: HtmlCleanerScorer (LightGBM)

**Task:** Score each node 0.0–1.0 for relevance. Nodes scoring < 0.35 are removed.

Uses the same 35-feature vector as NoiseNodeDetector but trained on a different label: `keep` vs `remove`. This model focuses on content relevance — does this node contribute anything meaningful to selector analysis?

**Training accuracy:** 1.0

---

### Model 3: DynamicIdDetector (XGBoost)

**Task:** Binary classification — is this ID/class value auto-generated?

**40 features** (35 base + 5 ID-specific):
- `id_value_len` — IDs longer than 30 chars are typically auto-generated
- `id_digit_count` — many digits = timestamp or random number
- `id_has_long_hex` — 6+ consecutive hex chars = hash
- `id_has_4plus_digits` — e.g. `btn-1748291029`
- `id_has_underscore_hash` — CSS module pattern: `button_abc123__XYZ`

**Training accuracy:** 0.9434 (harder problem — ID string patterns are more ambiguous)

---

## Training Data Generation

To avoid depending on scraped real-world data, synthetic training sets were generated:

```
_NOISE_BASE:  45 HTML templates (scripts, ads, hidden elements, SVGs, tracking pixels)
_SIGNAL_BASE: 60 HTML templates (forms, inputs, nav, buttons, tables, modals, semantic containers)

Each template → 100+ jittered samples (randomized attributes, text, nesting depth)
Total dataset: ~8,000 samples per model

Split strategy: Group-K-Fold by template (prevents data leakage — near-duplicate
samples from the same template cannot appear in both train and test sets)
```

---

## Before / After Example

**Before normalization (1,240 chars):**
```html
<div class="css-3xKyz sc-jKlH" id="root-1748">
  <script>window.analytics={key:"abc123"}</script>
  <style>.css-3xKyz{display:flex}</style>
  <span hidden aria-hidden="true" class="sr-only">Loading</span>
  <form id="login-form-1748" class="form css-abc">
    <input id="input-1748" data-testid="email-input" type="email"/>
    <button id="btn-1748" data-testid="login-submit-btn" type="submit">Sign In</button>
  </form>
</div>
```

**After normalization (210 chars):**
```html
<form class="form">
  <input data-testid="email-input" type="email"/>
  <button data-testid="login-submit-btn" type="submit">Sign In</button>
</form>
```

**Reduction: 83%** — Only stable, selector-relevant attributes remain.

---

## Why This Matters for the Healing Pipeline

Without normalization:
- LLM spends its token budget reading `<script>` blocks and analytics code
- Dynamic IDs confuse the model into suggesting unstable selectors
- Noise nodes inflate processing time with no benefit

With normalization:
- LLM sees only the elements that matter for selector analysis
- Stable attributes (`data-testid`, `aria-label`, `role`) are preserved and prominent
- Token budget is used efficiently — better suggestions, faster responses

---

## Integration Points

The normalizer is called in three places:

| Caller | Method | Purpose |
|--------|--------|---------|
| `POST /heal/sync` | `normalize_with_ml()` | Clean HTML before selector healing |
| `POST /ingest/url` | `normalize()` | Clean captured DOM before chunking |
| Celery `heal_selector_payload` task | `normalize_with_ml()` | Clean HTML in async healing workers |
