# Module 10 — Script Integration

**Phase:** 3 | **Week:** 10  
**Files:** `scripts/`, `src/api/v1/heal.py` (`/heal/sync`), `src/api/v1/ingest.py`

---

## What Was Built

Script Integration connects AI-Healer to real-world test suites. This module added the synchronous healing endpoint (`/heal/sync`), a Python SDK helper, and demonstration scripts that show exactly how a QA engineer integrates AI-Healer into an existing Playwright or Selenium test workflow.

---

## The Core Integration Endpoint: `/heal/sync`

Unlike the async `/heal/` endpoint that returns a job ID, `/heal/sync` returns the healed selector immediately in the same HTTP response — making it usable inside test code without any polling loop.

```python
# Before: test fails when selector breaks
page.click("#login-form button.submit-btn")

# After: test heals itself
from ai_healer_client import heal_selector

working_selector = heal_selector(
    broken_selector="#login-form button.submit-btn",
    page_html=page.content(),
    url=page.url,
)
page.click(working_selector)  # Uses AI-healed selector
```

---

## Playwright Integration Pattern

```python
# tests/conftest.py — drop-in integration for existing Playwright test suites

import pytest
from ai_healer_sdk import AiHealerSDK

@pytest.fixture(scope="session")
def healer():
    return AiHealerSDK(base_url="http://localhost:8000")

@pytest.fixture
def smart_page(page, healer):
    """Wraps Playwright page with auto-healing click."""
    class HealingPage:
        def click(self, selector, **kwargs):
            try:
                page.click(selector, timeout=2000, **kwargs)
            except Exception:
                healed = healer.heal(selector, page.content(), page.url)
                page.click(healed, **kwargs)

    return HealingPage()
```

With this fixture, existing Playwright tests gain self-healing without changing a single test file.

---

## Selenium Integration Pattern

```python
# For Selenium-based test suites

from ai_healer_sdk import heal_selector_sync

class HealingDriver:
    def __init__(self, driver):
        self.driver = driver

    def find_element_healed(self, by, selector):
        try:
            return self.driver.find_element(by, selector)
        except NoSuchElementException:
            html = self.driver.page_source
            url = self.driver.current_url
            healed = heal_selector_sync(selector, html, url)
            return self.driver.find_element(by, healed)
```

---

## AI-Healer Python SDK

The SDK wraps the API calls so test code stays readable:

```python
class AiHealerSDK:
    def __init__(self, base_url: str = "http://localhost:8000"):
        self.base_url = base_url

    def heal(self, broken_selector: str, page_html: str, url: str) -> str:
        """Returns healed selector string. Raises HealingFailedError on failure."""
        response = requests.post(
            f"{self.base_url}/api/v1/heal/sync",
            json={
                "broken_selector": broken_selector,
                "html_content": page_html,
                "url": url,
            },
            timeout=30,
        )
        data = response.json()
        if data["status"] == "healed":
            return data["healed_selector"]
        raise HealingFailedError(data.get("message", "Healing failed"))

    def ingest(self, url: str, wait_for_complete: bool = True) -> str:
        """Crawl a URL and store its DOM. Returns job_id."""
        ...

    def analyze(self, snapshot_id: str) -> dict:
        """Analyze a snapshot for broken selectors. Returns analysis result."""
        ...
```

---

## Demonstration Scripts

### `scripts/test_full_project.py` — Integration Test Suite

A comprehensive test script with 51 test cases covering all API endpoints:

```
Test Categories:
  ✅ Health check
  ✅ URL ingestion (async job flow)
  ✅ Snapshot listing and retrieval
  ✅ Selector creation and tracking
  ✅ DOM analysis job flow
  ✅ Selector healing (sync endpoint)
  ✅ Async heal job flow
  ✅ Test failure analysis
  ✅ Job status retrieval
  ✅ Config endpoint
  ✅ Error handling (404, 422 responses)

Run: python scripts/test_full_project.py
Expected: 51/51 passed
```

### `scripts/demo_healing.py` — Live Demo

Demonstrates the complete healing flow with a real web page:

```bash
python scripts/demo_healing.py \
  --url "https://example.com/login" \
  --selector "#login-form button.submit"

# Output:
# [1/4] Ingesting URL... done (job: a1b2c3d4)
# [2/4] Analyzing selectors... 1 broken found
# [3/4] Healing broken selector...
# [4/4] Result:
#   Broken:  #login-form button.submit
#   Healed:  button[data-testid="login-submit-btn"]
#   Confidence: 0.94
#   Explanation: Found submit button via stable data-testid attribute
```

---

## Pre-Test HTML Comparison: `/compare/selectors`

Before running a test suite, you can snapshot the page and compare it against a known-good HTML baseline. If the page has changed in ways that will break selectors, AI-Healer reports exactly which selectors are broken and suggests replacements — **before any test fails**.

### Why use this instead of waiting for test failures?

| Approach | When you find out | Info quality |
|----------|------------------|-------------|
| Wait for test failure | After the test crashes | Stack trace only — no suggestion |
| `/heal/sync` inside test | At runtime (slow path) | Single selector, healed on demand |
| `/compare/selectors` pre-flight | Before test suite starts | All broken selectors at once, with root cause + code snippets |

### Quick example: snapshot-based pre-flight check

```python
import requests, pathlib, json

HEALER_URL = "http://localhost:8000"

def preflight_check(previous_html: str, current_html: str, selectors: list[dict]) -> dict:
    """
    Call before running a test suite.
    Returns the full comparison report — broken selectors, root causes, suggested code.
    """
    response = requests.post(
        f"{HEALER_URL}/api/v1/compare/selectors",
        json={
            "previous_html": previous_html,
            "current_html": current_html,
            "selectors": selectors,
            "framework": "playwright",
            "auto_discover": True,
        },
        timeout=60,
    )
    response.raise_for_status()
    return response.json()


# --- Usage ---

# Load your baseline HTML (saved when tests last passed)
previous_html = pathlib.Path("snapshots/login_baseline.html").read_text()

# Fetch current page HTML (e.g. via requests or Playwright)
current_html = requests.get("https://app.example.com/login").text

# The selectors your test suite uses
selectors = [
    {"name": "login-button",   "selector": "#login-form button.submit-btn"},
    {"name": "username-input", "selector": "input[name='username']"},
    {"name": "error-banner",   "selector": ".alert-error"},
]

report = preflight_check(previous_html, current_html, selectors)

print(f"Checked {report['total_checked']} selectors: "
      f"{report['broken_count']} broken, {report['healthy_count']} healthy")
print(report["ai_summary"])

for r in report["results"]:
    if r["is_broken"]:
        print(f"\n[BROKEN] {r['name']} — {r['original_selector']}")
        print(f"  Root cause:        {r['root_cause']}")
        print(f"  Suggested selector: {r['suggested_selector']} (confidence {r['confidence']:.0%})")
        print(f"  Previous code:     {r['previous_working_code']}")
        print(f"  Suggested code:    {r['suggested_code']}")
```

### Playwright conftest: block the suite when selectors are pre-broken

```python
# tests/conftest.py

import pytest
import requests
from pathlib import Path

HEALER_URL = "http://localhost:8000"
SELECTORS = [
    {"name": "login-button",   "selector": "#login-form button.submit-btn"},
    {"name": "username-input", "selector": "input[name='username']"},
]

@pytest.fixture(scope="session", autouse=True)
def preflight_selector_check(playwright):
    """Fail fast if page HTML has changed in ways that break selectors."""
    baseline = Path("snapshots/login_baseline.html").read_text()

    browser = playwright.chromium.launch()
    page = browser.new_page()
    page.goto("https://app.example.com/login")
    current_html = page.content()
    browser.close()

    resp = requests.post(
        f"{HEALER_URL}/api/v1/compare/selectors",
        json={
            "previous_html": baseline,
            "current_html": current_html,
            "selectors": SELECTORS,
            "framework": "playwright",
            "auto_discover": True,
        },
        timeout=60,
    )
    report = resp.json()

    if report["broken_count"] > 0:
        broken = [r for r in report["results"] if r["is_broken"]]
        details = "\n".join(
            f"  • {r['name']}: {r['original_selector']} → {r.get('suggested_selector', 'no suggestion')}"
            for r in broken
        )
        pytest.exit(
            f"Pre-flight check: {report['broken_count']} selector(s) already broken.\n"
            f"{details}\n\n"
            f"AI summary: {report['ai_summary']}\n"
            "Update selectors before running the suite.",
            returncode=1,
        )
```

### SDK method: `compare`

Add to `AiHealerSDK`:

```python
def compare(
    self,
    previous_html: str,
    current_html: str,
    selectors: list[dict] | None = None,
    url: str | None = None,
    framework: str | None = None,
    auto_discover: bool = True,
) -> dict:
    """
    Compare two HTML snapshots.
    Returns full report: broken selectors, root causes, AI summary, suggested fixes.
    """
    response = requests.post(
        f"{self.base_url}/api/v1/compare/selectors",
        json={
            "previous_html": previous_html,
            "current_html": current_html,
            "selectors": selectors or [],
            "url": url,
            "framework": framework,
            "auto_discover": auto_discover,
        },
        timeout=60,
    )
    response.raise_for_status()
    return response.json()
```

### What the response includes per broken selector

| Field | What it contains |
|-------|-----------------|
| `is_broken` | `true` if selector finds nothing in current_html |
| `root_cause` | `id renamed` / `class changed` / `element removed` / `restructured` |
| `suggested_selector` | Best replacement found by rule-based + LLM |
| `confidence` | 0.0–1.0 — how confident the suggestion is |
| `previous_working_code` | Full HTML element from the baseline (LLM-extracted) |
| `current_broken_code` | Current state of that element, or `"REMOVED"` if gone |
| `suggested_code` | The element the test should now target |
| `source` | `explicit` (you listed it) or `auto_discovered` (engine found it) |

---

## `/heal/sync` Implementation

The synchronous endpoint runs the full healing pipeline within a single request:

```
POST /api/v1/heal/sync
{
  "broken_selector": "#login-form button.submit-btn",
  "html_content": "<html>...(current DOM)...</html>",
  "url": "https://app.example.com/login"
}

Response (200ms–2s):
{
  "status": "healed",
  "broken_selector": "#login-form button.submit-btn",
  "healed_selector": "button[data-testid='login-submit-btn']",
  "confidence": 0.94,
  "explanation": "Found submit button via stable data-testid attribute in the login form",
  "selector_type": "css"
}
```

No job ID, no polling — the healed selector is ready immediately.
