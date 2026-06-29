
---

## API 1 — Compare & Heal

> Send the old page + new page + selectors. Get back which ones broke and the fix.

### Endpoints

| Method | Endpoint | Use When |
|--------|----------|----------|
| `POST` | `/api/v1/compare/html/` | Compare two HTML snapshots (JSON body or multipart/form-data with files or paths) |


---

### Sample Request (JSON)

```json
POST /api/v1/compare/html/
X-API-Key: 6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633
Content-Type: application/json

{
  "previous_html": "<html>...</html>",
  "current_html":  "<html>...</html>",
  "selectors": [
    { "name": "Login Button", "selector": "#login-btn" },
    { "name": "Email Field",  "selector": "#email" }
  ],
  "framework": "playwright",
  "auto_discover": true
}
```

### Sample Request (Multipart Upload)

```bash
POST /api/v1/compare/html/
X-API-Key: 6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633

Form-data:
  previous_file = @/path/to/previous.html
  current_file  = @/path/to/current.html
  selectors     = []
  framework     = playwright
  auto_discover = true
```

### Sample Request (Server-side Paths)

```bash
POST /api/v1/compare/html/
X-API-Key: 6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633

Form-data:
  previous_html_path = /app/data/previous.html
  current_html_path  = /app/data/current.html
  selectors          = []
  framework          = playwright
  auto_discover      = true
```

---

### Flow

```
When we call this api and send: old page + new page + selectors
                    ↓
         Clean both pages
         Remove scripts, ads, noise using trained ML model (XGBoost and LightGBM)
                    ↓
         Scan old page for extra elements
         (buttons, inputs, links not in your list)
         Test those too
                    ↓
         For each broken selector:
         Search new page for a match
                    ↓
         ┌─────────────────────────────────────────────┐
         │           3-AGENT PIPELINE                  │
         │                                             │
         │  INVESTIGATOR AGENT                         │
         │  Reads both pages                           │
         │  Collects context around broken selector    │
         │                ↓                            │
         │  HEALER AGENT (AI)                          │
         │  Reads the context                          │
         │  Suggests a replacement selector            │
         │  Explains why in plain English              │
         │                ↓                            │
         │  VALIDATOR AGENT                            │
         │  Tests if the suggestion actually works     │
         │  Works → Fix confirmed ✓                    │
         │  Fails → Send back to Healer (max 3x)      │
         └─────────────────────────────────────────────┘
                    ↓
         Save results to database
                    ↓
         You receive:
         → Which selectors broke and why
         → The replacement selector
         → Confidence score
         → Ready-to-use code snippet
```

---

### Sample Response

```json
HTTP 200 OK

{
  "compare_id": "job-uuid-1234",
  "total_checked": 2,
  "broken_count": 1,
  "healthy_count": 1,
  "results": [
    {
      "name": "Login Button",
      "original_selector": "#login-btn",
      "is_broken": true,
      "root_cause": "id renamed",
      "suggested_selector": "#loginButton",
      "confidence": 0.95,
      "suggested_code": "page.click('#loginButton')",
      "test_diagnostic": "The login button ID was renamed from 'login-btn' to 'loginButton'."
    },
    {
      "name": "Email Field",
      "original_selector": "#email",
      "is_broken": false,
      "confidence": 1.0
    }
  ],
  "ai_summary": "1 selector broke. The login button ID was renamed.",
  "html_change_summary": "2 elements modified"
}
```

---

---

## API 2 — Test Case Analysis

> Send one or more failed tests with logs. Get back what failed, why, and the fix.

### Endpoints

| Method | Endpoint | Use When |
|--------|----------|----------|
| `POST` | `/api/v1/test/analyze-batch` | Submit one or more failed test cases |
| `GET`  | `/api/v1/test/analyze-batch/{batch_id}` | Check results (for large batches) |
| `GET`  | `/api/v1/test/analyze-batch/{batch_id}/case/{test_case_id}` | Get result for one specific test |

---

### Sample Request

```json
POST /api/v1/test/analyze-batch
X-API-Key: your-api-key

{
  "batch_id": "ci-run-001",
  "test_cases": [
    {
      "test_case_id": "TC-001",
      "test_name": "test_login_flow",
      "traceback": "TimeoutError: Timeout 30000ms exceeded waiting for selector '#login-btn'",
      "test_code": "def test_login(page):\n    page.goto('https://staging.example.com')\n    page.click('#login-btn')",
      "framework": "playwright",
      "artifacts": {
        "playwright_log": "waiting for selector '#login-btn' - not found",
        "network_log": "[{\"url\": \"/api/login\", \"status\": 500}]",
        "console_log": "Error: Cannot read property 'click' of null"
      }
    }
  ],
  "options": {
    "generate_fix": true,
    "heal_selectors": true
  }
}
```

---

### Flow

```
When we call this api and send: error message + logs + artifacts
                    ↓
         ┌──────────────────────────────────────┐
         │ 1–5 tests  → Run all at once         │
         │              Answer back immediately │
         │ 6+ tests   → Run in background       │
         │              You get a tracking ID   │
         └──────────────────────────────────────┘
                    ↓
         Read all artifacts sent:
         ┌──────────────────────────────────────────┐
         │ Error message  → What crashed, which line │
         │ Test code      → What the test was doing  │
         │ Playwright log → Which action timed out   │
         │ Network log    → Did any API call fail?   │
         │ Console log    → Any browser errors?      │
         └──────────────────────────────────────────┘
                    ↓
         Classify the failure type:
         ┌──────────────────────────────────────────┐
         │ Selector broken   → Element not found     │
         │ API failure       → Backend error         │
         │ Timeout           → Page too slow         │
         │ Assertion failure → Wrong value           │
         │ Flaky test        → Random pass/fail      │
         │ Syntax / Import   → Code mistake          │
         └──────────────────────────────────────────┘
                    ↓
         ╔══════════════════════════════════════════╗
         ║           DECISION AGENT                 ║
         ║                                          ║
         ║  Reads the failure type and artifacts    ║
         ║  Decides what to do next:                ║
         ║                                          ║
         ║  Is it a selector issue?                 ║
         ║    Yes → Call API 1 healing pipeline     ║
         ║                                          ║
         ║  Is it fixable by code?                  ║
         ║    Yes → Send to LLM Agent               ║
         ║    No  → Send to Validator directly      ║
         ╚══════════════════════════════════════════╝
                    ↓
         ┌──────────────────────────────────────────┐
         │  LLM AGENT                               │
         │  Reads root cause + artifacts            │
         │  Generates the fix or explanation        │
         │  Sends fix to Validator                  │
         └──────────────────────────────────────────┘
                    ↓
         ┌──────────────────────────────────────────┐
         │  VALIDATOR                               │
         │  Tests if the fix is correct             │
         │  OK  → Include in response ✓             │
         │  Fail → Send back to LLM (max 3x)        │
         └──────────────────────────────────────────┘
                    ↓
         Add 1–3 recommendations
                    ↓
         Save to database
                    ↓
         You receive for every test:
         → What type of failure
         → The exact line that failed
         → Why it failed (plain English)
         → The fix with code diff
         → Recommendations
```

---

### Sample Response

```json
HTTP 200 OK

{
  "batch_id": "ci-run-001",
  "status": "completed",
  "total_cases": 1,
  "completed_cases": 1,
  "results": [
    {
      "test_case_id": "TC-001",
      "test_name": "test_login_flow",
      "status": "completed",

      "failure_classification": {
        "primary_type": "selector_broken",
        "confidence": 0.94
      },

      "root_cause": {
        "summary": "The selector '#login-btn' no longer exists. The ID was renamed to '#loginButton'.",
        "failed_line_number": 3,
        "failed_code_snippet": "page.click('#login-btn')"
      },

      "fix": {
        "status": "generated",
        "fixed_code_snippet": "page.click('#loginButton')",
        "diff": "-    page.click('#login-btn')\n+    page.click('#loginButton')",
        "explanation": "The button ID changed. Use '#loginButton' instead.",
        "confidence": 0.95
      },

      "recommendations": [
        {
          "priority": "high",
          "message": "Use data-testid attributes so selectors do not break when IDs change."
        }
      ]
    }
  ]
}
```


## Pipeline Flow

```
Request → Artifact Parser → Decision Agent (9 rules) → LLM Diagnostic → Fix Generator → Response
```

1. **Artifact Parser** extracts structured data from raw logs (HTTP statuses, selectors, exceptions)
2. **Decision Agent** classifies using 9 rules in priority order (network_log > playwright_log > console_log > traceback)
3. **LLM Diagnostic** analyzes all artifacts and produces evidence-based root cause explanation
4. **Fix Generator** routes to the appropriate fix strategy based on classification
5. **Validator** checks generated code fixes for syntax correctness, retries if invalid