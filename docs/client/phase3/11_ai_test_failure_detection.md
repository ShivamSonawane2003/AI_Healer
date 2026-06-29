# Module 11 — AI Test Failure Detection

**Phase:** 3 | **Week:** 11  
**Files:** `src/api/v1/test_analyze.py`, `src/core/test_analysis/`, `src/api/schemas/test_analyze.py`

---

## What Was Built

The AI Test Failure Detection system analyzes Python test crashes and provides actionable fix suggestions — without modifying any user code. When a test fails due to an API error, a broken UI element, a timeout, or a code bug, the engineer submits the traceback and test code to the system and receives a root cause analysis with specific, minimal code changes.

---

## Why This Feature Exists

Test failures in a real-world QA pipeline are expensive to debug:

- A Playwright test that fails with `TimeoutError: Waiting for locator...` could mean: the element selector broke, the page loaded too slowly, the element is now behind a login wall, or a network request is blocking render
- An API test that fails with `AssertionError: 404 != 200` could mean: the endpoint moved, authentication expired, the test data was deleted, or the server is down
- Without context-aware analysis, engineers spend 20–60 minutes reading traceback text manually

The AI Test Failure Detection system reads the same information and surfaces the most likely root cause in seconds.

---

## System Architecture

```
POST /api/v1/test/analyze
        ↓
[1] TracebackParser (pure Python — no LLM)
    - Parse frame-by-frame stack trace
    - Identify failed file + line number
    - Detect test framework (pytest/playwright/selenium/requests/unittest)
    - Detect API issues (HTTP errors, connection failures)
        ↓
[2] TestFixGenerator (LLM — via FallbackLLMProvider)
    - Build structured prompt with: test code + traceback + detected context
    - Call LLM: "Analyze this failure and suggest minimal Python fixes"
    - Parse JSON response: failure_type, root_cause, suggestions[]
        ↓
[3] TestFailureAnalyzer (merge + normalise)
    - Merge deterministic parsing results with LLM suggestions
    - Validate and normalise suggestion confidence scores
        ↓
Response: TestAnalysisResponse (JSON)
```

---

## Input Format

```json
POST /api/v1/test/analyze
{
  "traceback": "Traceback (most recent call last):\n  File \"tests/test_login.py\", line 24, in test_login_flow\n    page.click(\"#login-form button.submit-btn\")\n...",
  "test_code": "def test_login_flow(page):\n    page.goto('https://app.example.com/login')\n    page.click('#login-form button.submit-btn')\n    assert page.url == '...'",
  "test_file_path": "tests/test_login.py",
  "test_name": "test_login_flow",
  "framework": "auto",
  "api_status_code": null,
  "api_url": null
}
```

---

## Output Format

```json
{
  "test_name": "test_login_flow",
  "failure_type": "selector_not_found",
  "failure_summary": "Playwright failed to find element '#login-form button.submit-btn' on the login page",
  "root_cause_analysis": "The CSS selector '#login-form button.submit-btn' no longer matches any element in the DOM. This typically occurs when the application is redeployed and auto-generated class names change.",
  "framework_detected": "playwright",
  "failed_line": "page.click('#login-form button.submit-btn')",
  "failed_at": "tests/test_login.py:24",
  "api_issue_detected": false,
  "suggestions": [
    {
      "title": "Replace with stable data-testid selector",
      "root_cause": "Class-based selector is fragile — CSS module class names change on every build",
      "fix_description": "Switch to data-testid attribute which is explicitly designed for testing and does not change between builds",
      "code_diff": "- page.click('#login-form button.submit-btn')\n+ page.click(\"button[data-testid='login-submit-btn']\")",
      "confidence": 0.88,
      "fix_type": "selector",
      "affects_lines": [24]
    }
  ]
}
```

---

## TracebackParser — Deterministic Phase

The parser uses only Python stdlib (no LLM, no external dependencies):

```python
_RE_FRAME = re.compile(
    r'File ["\']([^"\']+)["\'],\s+line (\d+),\s+in (\w+)',
)
```

**Framework detection** — signal string matching:

| Framework | Signal Strings |
|-----------|---------------|
| pytest | `_pytest`, `conftest` |
| playwright | `playwright`, `async_playwright`, `Page.` |
| selenium | `selenium`, `webdriver`, `WebDriver` |
| requests | `requests.exceptions`, `HTTPError`, `ConnectionError` |
| unittest | `unittest`, `TestCase` |

**API issue detection** — exception type matching:

```python
API_EXCEPTION_TYPES = {
    "HTTPError", "ConnectionError", "Timeout",
    "JSONDecodeError", "AssertionError",  # when checking status codes
}
```

---

## Supported Failure Types

| Failure Type | Example Exception | Detected By |
|-------------|-------------------|-------------|
| `selector_not_found` | `TimeoutError: Waiting for locator` | Traceback text |
| `api_http_error` | `HTTPError: 404 Client Error` | Exception type |
| `api_connection_error` | `ConnectionRefusedError` | Exception type |
| `assertion_error` | `AssertionError: 404 != 200` | Exception type |
| `attribute_error` | `AttributeError: 'NoneType'` | Exception type |
| `import_error` | `ImportError: No module named` | Exception type |
| `timeout_error` | `asyncio.TimeoutError` | Exception type |
| `unknown` | Anything else | Fallback |

---

## What This System Does NOT Do

The system deliberately does NOT:
- Modify any user files
- Run user code
- Auto-apply any patches
- Make network requests to the user's application

All suggestions are advisory. The engineer reads the analysis and decides whether to apply the suggested change. This is a firm design constraint of the project.
