# AI-Healer API Documentation

> **Base URL**: `http://localhost:8000/api/v1`  
> **Interactive Docs**: `http://localhost:8000/docs`

---

## Authentication

All endpoints except `/health/` require an API key.

```
X-API-Key: 6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633
```

Or via Bearer:
```
Authorization: Bearer 6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633
```

---

## Error Codes

| Code | Meaning | What to do |
|------|---------|------------|
| `200` | Success | Read the response body |
| `202` | Job queued | Poll `GET /jobs/{job_id}` for result |
| `403` | Invalid API key | Check `X-API-Key` header |
| `404` | Not found | Check the ID in the URL |
| `422` | Validation error | A required field is missing or wrong type — check `detail` in response |
| `503` | Server not ready | Database or model still loading — retry in a few seconds |

All errors return:
```json
{ "detail": "Human-readable error message" }
```

---

## Core Endpoints

| # | Method | Path | Returns | Purpose |
|---|--------|------|---------|---------|
| 1 | GET | `/health/` | `200` | Server + model status |
| 2 | POST | `/ingest/url` | `202` + job_id | Crawl & store a live page |
| 3 | POST | `/compare/selectors` | `200` | Find broken selectors — inline HTML |
| 4 | POST | `/compare/html/upload` | `200` | Find broken selectors — file upload |
| 5 | POST | `/heal/sync` | `200` | Fix broken selectors immediately |
| 6 | POST | `/test/analyze` | `200` | Analyze failing test → code fix |
| 7 | GET | `/jobs/{job_id}` | `200` | Poll background job status |

---

## 1. Health Check

Check if the server, database, and AI model are all running.

**`GET /api/v1/health/`** — No auth required

```bash
curl http://localhost:8000/api/v1/health/
```

### Response — `200 OK`

```json
{
  "status": "ok",
  "version": "1.0.0",
  "timestamp": "2026-06-20T07:00:00Z",
  "db": "ok",
  "agent_model": "loaded"
}
```

### Response Field Explanation

| Field | Type | What it means |
|-------|------|---------------|
| `status` | string | `"ok"` — everything healthy. `"degraded"` — one or more services have an issue |
| `version` | string | Current version of the AI-Healer server |
| `timestamp` | string | ISO 8601 timestamp of when this response was generated |
| `db` | string | `"ok"` if PostgreSQL is reachable. Returns the error message if it is not |
| `agent_model` | string | `"loaded"` — Mistral model in RAM, ready to heal. `"loading"` — still downloading or loading. `"not_loaded"` — model unavailable, cloud LLM fallback will be used |

> If `agent_model` is `"not_loaded"` the API still works — it falls back to Gemini/OpenAI cloud LLM.

---

## 2. Ingest URL

Crawl a live web page with a headless browser, capture its full DOM and optionally a screenshot, and store it as a baseline snapshot for future comparison.

**`POST /api/v1/ingest/url`**

```bash
curl -X POST http://localhost:8000/api/v1/ingest/url \
  -H "X-API-Key: 6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com/login",
    "capture_screenshot": false
  }'
```

### Request Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `url` | string | ✅ Yes | Page to crawl |
| `capture_screenshot` | boolean | No (default: `false`) | Save a screenshot alongside the HTML |
| `wait_for_selector` | string | No | Wait for this CSS selector to appear before capturing (useful for SPAs) |
| `username` | string | No | Login username — for pages behind authentication |
| `password` | string | No | Login password |
| `username_selector` | string | No | CSS selector of the username input field |
| `password_selector` | string | No | CSS selector of the password input field |
| `submit_selector` | string | No | CSS selector of the login submit button |

### Response — `202 Accepted`

```json
{
  "job_id": "c3f2a1b0-1234-5678-abcd-ef0123456789",
  "message": "Ingestion job queued"
}
```

### Response Field Explanation

| Field | Type | What it means |
|-------|------|---------------|
| `job_id` | string (UUID) | Unique ID of the background crawl job. Use this to poll `GET /jobs/{job_id}` |
| `message` | string | Confirmation that the job was accepted and queued |

> The crawl runs in the background. Poll `GET /jobs/{job_id}` until `status` is `"success"`. The `result_json` in the job response will contain the `snapshot_id` you can use for future comparisons.

---

## 3. Compare HTML Snapshots ⭐

The primary AI feature. Submit the HTML of a page before and after a UI change. The engine:
1. Diffs the two DOM trees
2. Tests every selector you provide against the new HTML
3. Auto-discovers important elements that broke (buttons, inputs, forms, links) if `auto_discover` is true
4. Runs a 3-agent AI pipeline to explain the root cause and suggest replacement selectors

**`POST /api/v1/compare/selectors`**

```bash
curl -X POST http://localhost:8000/api/v1/compare/selectors \
  -H "X-API-Key: 6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633" \
  -H "Content-Type: application/json" \
  -d '{
    "previous_html": "<html>...</html>",
    "current_html": "<html>...</html>",
    "selectors": [
      { "name": "Login Button", "selector": "#login-btn", "selector_type": "css" },
      { "name": "Email Field",  "selector": "#email",     "selector_type": "css" }
    ],
    "framework": "playwright",
    "auto_discover": true
  }'
```

### Request Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `previous_html` | string | ✅ Yes | Complete HTML of the page when all selectors were working |
| `current_html` | string | ✅ Yes | Complete HTML of the page in its current (broken) state |
| `selectors` | array | No | List of selectors you already know about to verify |
| `selectors[].name` | string | ✅ Yes | Human-readable label for this selector (e.g. `"Login Button"`) |
| `selectors[].selector` | string | ✅ Yes | The CSS selector or XPath string |
| `selectors[].selector_type` | string | No | `"css"` \| `"xpath"` \| `"text"` — default `"css"` |
| `framework` | string | No | Your test framework: `"playwright"` \| `"selenium"` \| `"cypress"` \| `"puppeteer"` — affects the code snippets in the response |
| `auto_discover` | boolean | No (default: `true`) | When `true`, the engine also scans the HTML for important elements not in your list and reports any that are broken |

### Response — `200 OK`

```json
{
  "compare_id": "9f3a21b0-uuid",
  "url": "https://example.com/login",
  "framework": "playwright",
  "total_checked": 5,
  "broken_count": 2,
  "healthy_count": 3,
  "results": [
    {
      "name": "Login Button",
      "original_selector": "#login-btn",
      "is_broken": true,
      "reason": "No element matches '#login-btn' in current HTML",
      "root_cause": "id renamed",
      "suggested_selector": "#loginButton",
      "confidence": 0.95,
      "previous_element_html": "<button id=\"login-btn\">Login</button>",
      "current_best_match_html": "<button id=\"loginButton\">Login</button>",
      "suggested_code": "page.click('#loginButton')",
      "test_diagnostic": "The login button ID was renamed from 'login-btn' to 'loginButton' in the latest build. Update your test to use '#loginButton'.",
      "source": "explicit"
    },
    {
      "name": "Email Field",
      "original_selector": "#email",
      "is_broken": false,
      "reason": "Selector matches element in current HTML",
      "root_cause": null,
      "suggested_selector": null,
      "confidence": 1.0,
      "source": "explicit"
    }
  ],
  "ai_summary": "2 of 5 selectors broke. The login button and password field IDs were renamed in the latest deploy.",
  "html_change_summary": "3 elements modified, 1 element removed, 2 class name changes detected"
}
```

### Response Field Explanation

| Field | Type | What it means |
|-------|------|---------------|
| `compare_id` | string | Database ID of this comparison run — use it to look up the job later |
| `total_checked` | integer | Total number of selectors evaluated (your list + auto-discovered) |
| `broken_count` | integer | How many selectors are broken in the current HTML |
| `healthy_count` | integer | How many selectors still work fine |
| `results` | array | One object per selector checked |
| `results[].name` | string | The label you gave this selector (or `null` for auto-discovered ones) |
| `results[].original_selector` | string | The selector as you originally provided it |
| `results[].is_broken` | boolean | `true` if this selector fails to find any element in `current_html` |
| `results[].reason` | string | One-line technical explanation of why it is broken (or why it still works) |
| `results[].root_cause` | string | Category of the breakage: `"id renamed"` \| `"class changed"` \| `"element moved"` \| `"removed"` \| `"restructured"` — `null` if not broken |
| `results[].suggested_selector` | string | AI-recommended replacement selector — `null` if not broken or no fix found |
| `results[].confidence` | float | How confident the AI is in the suggested fix. `1.0` = certain, `0.0` = guessing |
| `results[].previous_element_html` | string | The raw HTML of the element as it appeared in `previous_html` |
| `results[].current_best_match_html` | string | The raw HTML of the closest matching element found in `current_html` |
| `results[].suggested_code` | string | Ready-to-paste code snippet using `suggested_selector` in your framework's syntax |
| `results[].test_diagnostic` | string | Plain-English paragraph explaining what changed and what the QA engineer should update |
| `results[].source` | string | `"explicit"` — you provided this selector. `"auto_discovered"` — engine found it on its own |
| `ai_summary` | string | AI-written paragraph summarising all the changes across the entire page |
| `html_change_summary` | string | Structural diff summary — how many elements were added, removed, or modified |

---

## 4. Compare HTML — File Upload ⭐

Same as endpoint 3 but accepts two `.html` files via multipart upload instead of inline strings in the JSON body. Useful when HTML files are already saved on disk.

**`POST /api/v1/compare/html/upload`**

```bash
curl -X POST http://localhost:8000/api/v1/compare/html/upload \
  -H "X-API-Key: 6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633" \
  -F "previous_file=@login_before.html" \
  -F "current_file=@login_after.html" \
  -F "framework=playwright" \
  -F "auto_discover=true" \
  -F 'selectors=[{"name":"Login","selector":"#login-btn","selector_type":"css"}]'
```

### Form Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `previous_file` | file | ✅ Yes | The HTML file saved when everything was working |
| `current_file` | file | ✅ Yes | The HTML file in its current broken state |
| `framework` | string | No | `"playwright"` \| `"selenium"` \| `"cypress"` \| `"puppeteer"` |
| `auto_discover` | boolean | No (default: `true`) | Auto-find broken elements not in your list |
| `selectors` | string | No | JSON array of selector objects — same structure as endpoint 3 |

### Postman Setup

```
POST http://localhost:8000/api/v1/compare/html/upload
Headers:
  X-API-Key: 6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633
  (do NOT manually set Content-Type — Postman sets it automatically for form-data)
Body → form-data:
  previous_file  → File → select login_before.html
  current_file   → File → select login_after.html
  framework      → Text → playwright
  auto_discover  → Text → true
```

### Response

Response is identical to endpoint 3 — see the full field explanation table above.

---

## 5. Heal Selectors — Sync ⭐

Submit one or more broken selectors alongside the latest HTML of the page. The AI engine finds the element in the current DOM and returns a working replacement selector **immediately** — no job polling needed.

**`POST /api/v1/heal/sync`**

```bash
curl -X POST http://localhost:8000/api/v1/heal/sync \
  -H "X-API-Key: 6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633" \
  -H "Content-Type: application/json" \
  -d '{
    "html": "<html>...</html>",
    "url": "https://example.com/login",
    "selectors": [
      { "selector": "#login-btn", "framework": "playwright", "selector_type": "css" },
      { "selector": "#old-email", "framework": "playwright", "selector_type": "css" }
    ]
  }'
```

### Request Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `html` | string | ✅ Yes | Full HTML of the page in its current state |
| `selectors` | array | ✅ Yes (min 1) | The broken selectors to heal |
| `selectors[].selector` | string | ✅ Yes | The broken CSS or XPath selector string |
| `selectors[].framework` | string | No (default: `"auto"`) | `"playwright"` \| `"selenium"` \| `"cypress"` — affects the code in the response |
| `selectors[].selector_type` | string | No (default: `"auto"`) | `"css"` \| `"xpath"` \| `"id"` \| `"testid"` |
| `url` | string | No | Page URL — gives the AI extra context about the page purpose |
| `apply_to_file` | string | No | Absolute path to a source file on the server — if provided, the healed selectors are written back into that file automatically |

### Response — `200 OK`

```json
{
  "url": "https://example.com/login",
  "selectors_analyzed": 2,
  "selectors_healed": 2,
  "selectors_failed": 0,
  "results": [
    {
      "original_selector": "#login-btn",
      "new_selector": "#loginButton",
      "confidence": 0.97,
      "strategy": "ml",
      "selector_type": "css",
      "is_broken": true,
      "was_healed": true,
      "reasoning": "Original ID '#login-btn' not found in DOM. Matched button element with updated ID 'loginButton' using text and position similarity."
    },
    {
      "original_selector": "#old-email",
      "new_selector": null,
      "confidence": 0.0,
      "strategy": "rule",
      "selector_type": "css",
      "is_broken": true,
      "was_healed": false,
      "reasoning": "No matching element found. The email input may have been removed from this page."
    }
  ],
  "file_patch_applied": false,
  "file_patch_diff": ""
}
```

### Response Field Explanation

| Field | Type | What it means |
|-------|------|---------------|
| `selectors_analyzed` | integer | Total number of selectors submitted for healing |
| `selectors_healed` | integer | Number of selectors for which a working replacement was found |
| `selectors_failed` | integer | Number of selectors where no fix could be determined |
| `results` | array | One object per selector submitted |
| `results[].original_selector` | string | The broken selector exactly as you submitted it |
| `results[].new_selector` | string | The working replacement to use in your tests. `null` if healing failed |
| `results[].confidence` | float | How confident the AI is: `0.9+` = high confidence, `0.7–0.9` = medium, below `0.7` = review manually |
| `results[].strategy` | string | Which engine found the fix — `"ml"` (machine learning model), `"llm"` (Mistral/cloud LLM), `"rule"` (pattern matching) |
| `results[].selector_type` | string | Type of the returned `new_selector`: `"css"` \| `"xpath"` \| `"id"` \| `"testid"` |
| `results[].is_broken` | boolean | `true` if the original selector does not match any element in the current HTML |
| `results[].was_healed` | boolean | `true` if a working `new_selector` was found. `false` means the element may be gone or the AI could not locate a match |
| `results[].reasoning` | string | Human-readable explanation of what the AI did — why it chose `new_selector`, what changed in the DOM, and what signals it used |
| `file_patch_applied` | boolean | `true` if `apply_to_file` was set and the source file was patched successfully |
| `file_patch_diff` | string | Unified diff of changes written to the source file — empty string if no file patching was done |

---

## 6. Test Failure Analysis ⭐

Submit a failing Python test's full traceback and source code. The engine detects the framework, parses the error, identifies the root cause, and returns ranked fix suggestions — each with a minimal code diff ready to apply.

**`POST /api/v1/test/analyze`**

```bash
curl -X POST http://localhost:8000/api/v1/test/analyze \
  -H "X-API-Key: 6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633" \
  -H "Content-Type: application/json" \
  -d '{
    "traceback": "FAILED tests/test_login.py::test_submit\nNoSuchElementException: Unable to locate element #submit-btn",
    "test_code": "def test_submit(page):\n    page.click(\"#submit-btn\")\n    assert page.url == \"/dashboard\"",
    "framework": "playwright",
    "test_name": "test_submit"
  }'
```

### Request Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `traceback` | string | ✅ Yes | The full Python traceback text — paste the entire error output |
| `test_code` | string | ✅ Yes | Source code of the failing test function |
| `framework` | string | No (default: `"auto"`) | `"pytest"` \| `"playwright"` \| `"selenium"` \| `"requests"` — auto-detected if not set |
| `test_name` | string | No | Name of the test function — used in the response for labelling |
| `test_file_path` | string | No | File path of the test (e.g. `tests/test_login.py`) |
| `api_response_body` | string | No | If the test failed on an API call, paste the raw response body here for deeper analysis |
| `api_status_code` | integer | No | HTTP status code returned by the failing API call |
| `api_url` | string | No | URL of the API endpoint that returned an unexpected response |

### Response — `200 OK`

```json
{
  "test_name": "test_submit",
  "failure_type": "NoSuchElementException",
  "failure_summary": "Element '#submit-btn' not found on page",
  "root_cause_analysis": "The submit button ID was renamed from 'submit-btn' to 'submitBtn' in the latest build. The Playwright test is still looking for the old ID which no longer exists in the DOM.",
  "suggestions": [
    {
      "title": "Update selector to new ID",
      "root_cause": "Element ID renamed in latest build",
      "fix_description": "Replace '#submit-btn' with '#submitBtn' everywhere in this test",
      "code_diff": "--- a/tests/test_login.py\n+++ b/tests/test_login.py\n@@ -1 +1 @@\n-    page.click('#submit-btn')\n+    page.click('#submitBtn')",
      "confidence": 0.94,
      "fix_type": "code",
      "affects_lines": [2]
    },
    {
      "title": "Use stable data-testid instead",
      "root_cause": "ID attributes change across builds — data-testid is more stable",
      "fix_description": "Switch to data-testid selector for long-term stability",
      "code_diff": "--- a/tests/test_login.py\n+++ b/tests/test_login.py\n@@ -1 +1 @@\n-    page.click('#submit-btn')\n+    page.click('[data-testid=\"submit\"]')",
      "confidence": 0.81,
      "fix_type": "code",
      "affects_lines": [2]
    }
  ],
  "framework_detected": "playwright",
  "failed_line": "page.click('#submit-btn')",
  "failed_at": "tests/test_login.py:2",
  "api_issue_detected": false
}
```

### Response Field Explanation

| Field | Type | What it means |
|-------|------|---------------|
| `test_name` | string | Name of the failing test as provided or auto-detected |
| `failure_type` | string | The exception class that caused the failure (e.g. `NoSuchElementException`, `AssertionError`, `TimeoutError`) |
| `failure_summary` | string | One-line plain-English description of what went wrong |
| `root_cause_analysis` | string | Detailed paragraph explaining the underlying reason for the failure — what changed and why the test broke |
| `suggestions` | array | Ranked list of fix suggestions — best/highest confidence fix is always first |
| `suggestions[].title` | string | Short label for this fix option |
| `suggestions[].root_cause` | string | One-line reason why this fix addresses the failure |
| `suggestions[].fix_description` | string | Plain-English description of what to change |
| `suggestions[].code_diff` | string | Minimal unified diff — copy this and apply it to your test file to fix the issue |
| `suggestions[].confidence` | float | `0.9+` = very confident this fixes it, `0.7–0.9` = likely, below `0.7` = possible alternative |
| `suggestions[].fix_type` | string | Category of fix: `"code"` (selector/logic change), `"assertion"` (wrong expected value), `"import"` (missing import), `"config"` (env/config issue), `"api_contract"` (backend changed its response shape) |
| `suggestions[].affects_lines` | array of int | Line numbers in the test file that need to change |
| `framework_detected` | string | Test framework the engine identified from the traceback (`"playwright"`, `"selenium"`, etc.) |
| `failed_line` | string | The exact line of test code that caused the error |
| `failed_at` | string | File and line number: `"tests/test_login.py:2"` |
| `api_issue_detected` | boolean | `true` if the engine detected that the root cause is a backend API contract change (response shape, status code, or field rename) rather than a selector issue |

---

## 7. Poll Job Status

Any endpoint that returns `202 Accepted` queues a background job and gives you a `job_id`. Use this endpoint to check whether the job finished and read its result.

**`GET /api/v1/jobs/{job_id}`**

```bash
curl http://localhost:8000/api/v1/jobs/c3f2a1b0-1234-5678-abcd-ef0123456789 \
  -H "X-API-Key: 6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633"
```

### Response — `200 OK`

```json
{
  "id": "c3f2a1b0-1234-5678-abcd-ef0123456789",
  "job_type": "ingestion",
  "status": "success",
  "target_id": "snapshot-uuid-here",
  "result_json": {
    "snapshot_id": "snapshot-uuid-here",
    "url": "https://example.com/login",
    "dom_hash": "sha256-abc123"
  },
  "error_message": null,
  "created_at": "2026-06-20T07:00:00Z",
  "updated_at": "2026-06-20T07:00:30Z"
}
```

### Response Field Explanation

| Field | Type | What it means |
|-------|------|---------------|
| `id` | string (UUID) | The job ID — same value you used in the URL |
| `job_type` | string | What kind of job this is: `"ingestion"`, `"analysis"`, `"healing"`, `"validation"` |
| `status` | string | Current state of the job — see table below |
| `target_id` | string | ID of the resource this job created or acted on (e.g. `snapshot_id` for ingestion jobs) |
| `result_json` | object | Full result data once the job succeeds — content varies by `job_type` |
| `error_message` | string | Set only when `status` is `"failed"` — describes what went wrong |
| `created_at` | string | ISO 8601 timestamp when the job was queued |
| `updated_at` | string | ISO 8601 timestamp of the last status change |

### Job Status Values

| Status | Meaning | What to do |
|--------|---------|------------|
| `"pending"` | Job is queued but has not started yet | Keep polling every 2–3 seconds |
| `"running"` | Job is actively executing | Keep polling |
| `"success"` | Job completed successfully | Read `result_json` for the output |
| `"failed"` | Job encountered an error | Read `error_message` for the reason |

---

## Typical Integration Workflow

```
1. Store baseline HTML
   POST /ingest/url  →  { job_id }
   GET  /jobs/{job_id}  →  wait for status: "success"

2. UI changes are deployed, tests start failing

3. Compare old vs new HTML to find what broke
   POST /compare/selectors  →  { broken_count, results[].suggested_selector }
   (or upload files)
   POST /compare/html/upload

4. Heal the broken selector
   POST /heal/sync  →  { results[].new_selector, confidence, reasoning }

5. If a test is still failing, get a code fix
   POST /test/analyze  →  { suggestions[].code_diff }
   Apply the diff to your test file.
```

---

## Postman Quick Setup

### Collection Variables
| Variable | Value |
|----------|-------|
| `base_url` | `http://localhost:8000/api/v1` |
| `api_key` | `6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633` |

### Collection Auth
- Type: `API Key`
- Key: `X-API-Key`
- Value: `{{api_key}}`
- Add to: `Header`

### Environment Variables
```
base_url    = http://localhost:8000/api/v1
api_key     = 6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633
job_id      = (paste after creating a job)
```
