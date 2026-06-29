# Module 13 — Regression & Smoke Test

**Phase:** 3 | **Week:** 12  
**Files:** `scripts/test_full_project.py`, `scripts/smoke_test.py`, `tests/`

---

## What Was Built

The Regression & Smoke Test suite validates that all 14 modules of AI-Healer work correctly together. This is not a unit test suite — it tests the system end-to-end using the live API, including real LLM calls, real DOM processing, and real database writes.

---

## Test Suite Overview

### Smoke Test (`scripts/smoke_test.py`)

A fast 60-second check run before every deployment to confirm the system is operational. Tests only the most critical paths:

```bash
python scripts/smoke_test.py

[1] Health check ............ OK (22ms)
[2] Sync healing (mock DOM) . OK (1.2s)
[3] Test failure analysis ... OK (0.9s)
[4] Job system .............. OK (0.1s)

All 4 smoke tests passed. System is operational.
```

### Full Integration Test (`scripts/test_full_project.py`)

51 test cases covering every API endpoint:

```
Category                      Tests  Status
─────────────────────────────────────────
Health                        1      ✅ 1/1
Ingestion (async)             4      ✅ 4/4
Snapshots                     3      ✅ 3/3
Selectors (CRUD)              8      ✅ 8/8
DOM Analysis                  4      ✅ 4/4
Heal Sync                     6      ✅ 6/6
Heal Async                    5      ✅ 5/5
Test Failure Analysis         8      ✅ 8/8
Jobs                          5      ✅ 5/5
Config                        2      ✅ 2/2
Reports                       3      ✅ 3/3
Error Handling                2      ✅ 2/2
─────────────────────────────────────────
Total                        51      ✅ 51/51
```

---

## Test Categories in Detail

### Selector Healing Tests

Four test scenarios to validate the healing pipeline end-to-end:

```python
# Test 1: ID-based selector (broken IDs replaced with stable alternatives)
broken: "#login-form"
healed: "form[data-testid='login-form']"
confidence: 1.0 ✅

# Test 2: Class-based selector with hash suffix
broken: ".css-3xKyz_btn"
healed: "button[aria-label='Sign In']"
confidence: 0.92 ✅

# Test 3: Positional selector (fragile nth-child)
broken: "div.container > button:nth-child(2)"
healed: "button[data-testid='secondary-action']"
confidence: 0.88 ✅

# Test 4: XPath selector
broken: "//button[@id='submit-1748']"
healed: "//button[@data-testid='login-submit-btn']"
confidence: 0.91 ✅
```

### Test Failure Analysis Tests

Three real-world failure scenarios:

**Scenario 1 — API 404:**
```python
traceback = """requests.exceptions.HTTPError: 404 Client Error: Not Found
  for url: https://api.example.com/v1/users/profile"""

# System detects: api_http_error, framework=requests
# Suggestion: Check if the API endpoint has moved; update the URL
```

**Scenario 2 — Playwright Timeout:**
```python
traceback = """playwright._impl._errors.TimeoutError:
  Waiting for locator("#login-form button.submit-btn") — Timeout 30000ms exceeded"""

# System detects: selector_not_found, framework=playwright
# Suggestion: Switch to data-testid selector, call /heal/sync for replacement
```

**Scenario 3 — Schema Mismatch:**
```python
traceback = """KeyError: 'user_id'
  File "tests/test_api.py", line 45, in test_user_profile
    assert response.json()['user_id'] == expected_id"""

# System detects: assertion_error, type=schema_mismatch
# Suggestion: Print response.json() keys, check API response structure
```

---

## Async Job Verification Pattern

The test suite implements a polling helper for async jobs:

```python
async def wait_for_job(job_id: str, timeout: int = 90) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        response = requests.get(f"{BASE_URL}/api/v1/jobs/{job_id}")
        job = response.json()
        if job["status"] in ("success", "failed"):
            return job
        await asyncio.sleep(2)
    raise TimeoutError(f"Job {job_id} did not complete within {timeout}s")
```

This pattern is reused in the integration guide for teams that want to poll async jobs in their own code.

---

## Test Environment Requirements

```bash
# Start the full Docker stack before running tests
docker-compose up -d

# Verify all 7 containers are healthy
docker-compose ps

# Run smoke test (fast validation)
python scripts/smoke_test.py

# Run full test suite
python scripts/test_full_project.py
```

**Prerequisites:**
- Docker + Docker Compose installed
- `.env` file with `GEMINI_API_KEY` set (for LLM features)
- No other process using ports 8000 (API) or 5555 (Flower)

---

## Regression Guard

The full test suite is the regression guard for the project. Any change to a core module is validated by re-running:

```bash
python scripts/test_full_project.py
# Expected: 51/51 passed
```

A pass rate below 51/51 indicates a regression and the change should not be merged.
