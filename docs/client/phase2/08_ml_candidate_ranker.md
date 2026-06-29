# Module 8 — ML Candidate Ranker

**Phase:** 2 | **Week:** 8  
**Files:** `src/core/healing/candidate_ranker.py`, `src/ml/selector_ranker.py`, `src/core/healing/selector_scorer.py`

---

## What Was Built

The ML Candidate Ranker is the final decision layer of the healing pipeline. After the RAG Pipeline and LLM generate one or more candidate replacement selectors, the Ranker scores each candidate for stability, specificity, and reliability — then returns the best one with a confidence score.

This prevents the system from returning a technically-correct-but-fragile selector like `div:nth-child(3) > span` when a more stable alternative like `button[data-testid="submit"]` is also available.

---

## Why Ranking Matters

The LLM can generate multiple candidate selectors in a single response:

```json
{
  "candidates": [
    {"selector": "#btn-1748291029",                 "llm_confidence": 0.85},
    {"selector": "button[data-testid='submit-btn']", "llm_confidence": 0.82},
    {"selector": "form .submit-btn",                 "llm_confidence": 0.78},
    {"selector": "button:nth-child(2)",              "llm_confidence": 0.76}
  ]
}
```

The LLM's confidence scores reflect its certainty that the element matches — **not** the long-term stability of the selector. A high-confidence match on `#btn-1748291029` is worthless if that ID is auto-generated and changes on every page load.

The Ranker applies domain knowledge about selector stability that the LLM does not inherently possess.

---

## Scoring Dimensions

Each candidate is scored across five dimensions:

### 1. Attribute Stability Score (0.0–1.0)
Rates the primary attribute used in the selector:

| Attribute Type | Score | Reason |
|---------------|-------|--------|
| `data-testid` | 1.00 | Purpose-built for testing |
| `aria-label` | 0.95 | Accessibility — intentionally stable |
| `role` | 0.90 | Semantic role — rarely changes |
| `name` (on inputs) | 0.85 | Form field names — semantically meaningful |
| `type` (on inputs) | 0.80 | Input type — structural, rarely changes |
| Named class (BEM) | 0.70 | `.LoginForm__submit` — stable convention |
| Generic class | 0.40 | `.btn-primary` — may be shared, renamed |
| Positional (nth-child) | 0.10 | DOM position changes when siblings added |
| Timestamp/hash ID | 0.05 | Auto-generated — breaks immediately |

### 2. Specificity Score (0.0–1.0)
Measures how uniquely the selector identifies one element:
- Penalises selectors that match many elements (e.g., `button` matches all buttons)
- Rewards compound selectors that narrow to one element (`form.login button[type="submit"]`)
- Validated by counting matches in the captured DOM

### 3. Depth Penalty (0.0–1.0)
Long selector chains are fragile:
```css
/* Penalised: breaks if any ancestor changes */
div.container > main > section:first-child > form > div.row > button

/* Preferred: flat and direct */
button[data-testid="login-btn"]
```
Penalty increases with each combinator (`>`, `+`, `~`, ` `) in the selector.

### 4. LLM Confidence Weight
The LLM's own confidence score is included but weighted at 30% of the final score — it is a signal, not the answer.

### 5. DOM Validation Score (0.0 or 1.0)
Binary: does the selector match exactly one element in the current DOM?
- Matches 0 elements: disqualified (score = 0.0)
- Matches 1 element: full score (1.0)
- Matches 2+ elements: penalised (score = 0.3)

---

## Final Score Calculation

```python
final_score = (
    attribute_stability   * 0.35 +
    dom_validation        * 0.25 +
    llm_confidence        * 0.20 +
    specificity           * 0.15 +
    (1.0 - depth_penalty) * 0.05
)
```

The highest-scoring candidate above the confidence threshold (`HEAL_CONFIDENCE_THRESHOLD = 0.75`) is returned as the healed selector.

---

## Example Ranking

Input candidates for broken selector `#login-form button.submit-btn`:

| Candidate | Attr Stability | DOM Match | LLM Conf | Specificity | Depth | **Final** |
|-----------|:-:|:-:|:-:|:-:|:-:|:-:|
| `button[data-testid='submit-btn']` | 1.00 | 1.0 | 0.82 | 0.90 | 0.05 | **0.92** ✅ |
| `form.login .submit-btn` | 0.40 | 1.0 | 0.78 | 0.70 | 0.20 | 0.61 |
| `button:nth-child(2)` | 0.10 | 1.0 | 0.76 | 0.30 | 0.10 | 0.38 |
| `#btn-1748291029` | 0.05 | 1.0 | 0.85 | 1.00 | 0.00 | 0.39 |

**Winner:** `button[data-testid='submit-btn']` with confidence 0.92 — despite not being the LLM's highest-confidence pick.

---

## Integration in the Healing Pipeline

```
LLM generates candidates
        ↓
CandidateRanker.rank(candidates, dom_snapshot)
        ↓
best_candidate = ranked[0]
        ↓
if best_candidate.score ≥ HEAL_CONFIDENCE_THRESHOLD (0.75):
    return healed selector
else:
    return best available with is_low_confidence=True flag
```

The confidence threshold is configurable in `.env`. Setting it lower (e.g., 0.5) returns more results but accepts weaker selectors. Setting it higher (e.g., 0.9) is more conservative — only returns results when very certain.
