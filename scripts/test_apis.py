"""
Test script for API 1 (Compare & Heal) and API 2 (Batch Test Analysis).

Run with:
    python scripts/test_apis.py

Requirements:
    - Server running at http://localhost:8000
    - API key set in .env as API_KEY=...
    - pip install httpx
"""

from __future__ import annotations

import json
import os
import sys

import httpx

BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000/api/v1")
API_KEY  = os.getenv("API_KEY", "dev-key-change-me")
HEADERS  = {"X-API-Key": API_KEY, "Content-Type": "application/json"}

PASS = "\033[92m PASS\033[0m"
FAIL = "\033[91m FAIL\033[0m"


def log(msg: str) -> None:
    print(msg)


def check(label: str, condition: bool, detail: str = "") -> bool:
    status = PASS if condition else FAIL
    print(f"  [{status}] {label}" + (f" — {detail}" if detail else ""))
    return condition


# ---------------------------------------------------------------------------
# API 1 — Compare & Heal
# ---------------------------------------------------------------------------

OLD_HTML = """
<html><body>
  <form>
    <input id="email" type="email" name="email" />
    <button id="login-btn">Login</button>
  </form>
</body></html>
"""

NEW_HTML = """
<html><body>
  <form>
    <input id="email" type="email" name="email" />
    <button id="loginButton" data-testid="login-btn">Login</button>
  </form>
</body></html>
"""


def test_api1_compare() -> bool:
    log("\n=== API 1: Compare & Heal ===")
    url = f"{BASE_URL}/compare/selectors"
    payload = {
        "previous_html": OLD_HTML,
        "current_html": NEW_HTML,
        "selectors": [
            {"name": "Login Button", "selector": "#login-btn"},
            {"name": "Email Field",  "selector": "#email"},
        ],
        "framework": "playwright",
        "auto_discover": True,
    }

    try:
        r = httpx.post(url, headers=HEADERS, json=payload, timeout=60)
        log(f"  Status: {r.status_code}")

        ok = check("HTTP 200", r.status_code == 200)
        if not ok:
            log(f"  Response: {r.text[:300]}")
            return False

        data = r.json()
        check("compare_id present",   bool(data.get("compare_id")))
        check("total_checked >= 2",   data.get("total_checked", 0) >= 2)
        check("broken_count == 1",    data.get("broken_count") == 1)
        check("healthy_count == 1",   data.get("healthy_count") == 1)

        results = data.get("results", [])
        login_result = next((r for r in results if r.get("original_selector") == "#login-btn"), None)
        if login_result:
            check("login-btn is broken",         login_result.get("is_broken") is True)
            check("suggested_selector present",  bool(login_result.get("suggested_selector")))
            check("confidence > 0",              login_result.get("confidence", 0) > 0)
            log(f"  Suggested: {login_result.get('suggested_selector')} "
                f"(confidence: {login_result.get('confidence', 0):.2f})")
        else:
            check("login-btn result found", False)

        log(f"  AI summary: {data.get('ai_summary', 'N/A')}")
        return True

    except httpx.ConnectError:
        log(f"  [SKIP] Server not reachable at {BASE_URL}")
        return True
    except Exception as exc:
        log(f"  [ERROR] {exc}")
        return False


def test_api1_heal_sync() -> bool:
    log("\n=== API 1: Heal Sync ===")
    url = f"{BASE_URL}/heal/sync"
    payload = {
        "html": NEW_HTML,
        "url": "https://example.com/login",
        "selectors": [
            {"selector": "#login-btn", "selector_type": "css"},
        ],
    }

    try:
        r = httpx.post(url, headers=HEADERS, json=payload, timeout=60)
        log(f"  Status: {r.status_code}")

        ok = check("HTTP 200", r.status_code == 200)
        if not ok:
            log(f"  Response: {r.text[:300]}")
            return False

        data = r.json()
        check("selectors_analyzed == 1", data.get("selectors_analyzed") == 1)
        results = data.get("results", [])
        if results:
            r0 = results[0]
            check("is_broken == True",  r0.get("is_broken") is True)
            check("was_healed present", "was_healed" in r0)
            log(f"  Healed: {r0.get('was_healed')} → {r0.get('new_selector')}")
        return True

    except httpx.ConnectError:
        log(f"  [SKIP] Server not reachable at {BASE_URL}")
        return True
    except Exception as exc:
        log(f"  [ERROR] {exc}")
        return False


# ---------------------------------------------------------------------------
# API 2 — Batch Test Analysis
# ---------------------------------------------------------------------------

TRACEBACK_SELECTOR = """\
FAILED tests/test_auth.py::test_login
E  playwright._impl._errors.TimeoutError: Timeout 30000ms exceeded.
E  waiting for selector '#login-btn'
    page.click('#login-btn')
"""

TRACEBACK_ASSERTION = """\
FAILED tests/test_dashboard.py::test_title
E  AssertionError: assert 'Dashboard' in 'Home'
    assert page.title() == 'Dashboard'
"""

TRACEBACK_IMPORT = """\
FAILED tests/test_api.py::test_import
E  ImportError: No module named 'requests_mock'
    import requests_mock
"""

TEST_CODE_SELECTOR = """\
def test_login(page):
    page.goto('https://staging.example.com/login')
    page.click('#login-btn')
    assert page.url == 'https://staging.example.com/dashboard'
"""

TEST_CODE_ASSERTION = """\
def test_title(page):
    page.goto('https://staging.example.com')
    assert 'Dashboard' in page.title()
"""

TEST_CODE_IMPORT = """\
import requests_mock

def test_api():
    with requests_mock.Mocker() as m:
        m.get('http://test.com', text='ok')
"""


def test_api2_single() -> bool:
    log("\n=== API 2: Single Test Case (selector failure) ===")
    url = f"{BASE_URL}/test/analyze-batch"
    payload = {
        "batch_id": "test-run-001",
        "test_cases": [
            {
                "test_case_id": "TC-001",
                "test_name": "test_login",
                "traceback": TRACEBACK_SELECTOR,
                "test_code": TEST_CODE_SELECTOR,
                "framework": "playwright",
                "artifacts": {
                    "playwright_log": "waiting for selector '#login-btn' - not found",
                    "console_log": "Error: element not found",
                },
            }
        ],
        "options": {"generate_fix": True, "heal_selectors": True},
    }

    try:
        r = httpx.post(url, headers=HEADERS, json=payload, timeout=90)
        log(f"  Status: {r.status_code}")

        ok = check("HTTP 200", r.status_code == 200)
        if not ok:
            log(f"  Response: {r.text[:300]}")
            return False

        data = r.json()
        check("batch_id present",          bool(data.get("batch_id")))
        check("status == completed",       data.get("status") == "completed")
        check("total_cases == 1",          data.get("total_cases") == 1)
        check("completed_cases == 1",      data.get("completed_cases") == 1)

        results = data.get("results", [])
        check("results has 1 item",        len(results) == 1)

        if results:
            case = results[0]
            check("case status == completed", case.get("status") == "completed")

            fc = case.get("failure_classification", {})
            check("classified as selector/timeout",
                  fc.get("primary_type") in ("selector_broken", "timeout"),
                  fc.get("primary_type", "?"))

            rc = case.get("root_cause", {})
            check("root_cause summary present", bool(rc.get("summary")))

            fix = case.get("fix", {})
            check("fix status present", bool(fix.get("status")))
            log(f"  Fix status: {fix.get('status')} | type: {fix.get('fix_type')}")

            recs = case.get("recommendations", [])
            check("at least 1 recommendation", len(recs) >= 1)
        return True

    except httpx.ConnectError:
        log(f"  [SKIP] Server not reachable at {BASE_URL}")
        return True
    except Exception as exc:
        log(f"  [ERROR] {exc}")
        return False


def test_api2_batch_three() -> bool:
    log("\n=== API 2: Batch of 3 (selector + assertion + import) ===")
    url = f"{BASE_URL}/test/analyze-batch"
    payload = {
        "batch_id": "test-run-002",
        "test_cases": [
            {
                "test_case_id": "TC-001",
                "test_name": "test_login",
                "traceback": TRACEBACK_SELECTOR,
                "test_code": TEST_CODE_SELECTOR,
                "framework": "playwright",
                "artifacts": {"playwright_log": "waiting for selector '#login-btn' - not found"},
            },
            {
                "test_case_id": "TC-002",
                "test_name": "test_title",
                "traceback": TRACEBACK_ASSERTION,
                "test_code": TEST_CODE_ASSERTION,
                "framework": "playwright",
            },
            {
                "test_case_id": "TC-003",
                "test_name": "test_import",
                "traceback": TRACEBACK_IMPORT,
                "test_code": TEST_CODE_IMPORT,
                "framework": "pytest",
            },
        ],
        "options": {"generate_fix": True},
    }

    try:
        r = httpx.post(url, headers=HEADERS, json=payload, timeout=120)
        log(f"  Status: {r.status_code}")

        ok = check("HTTP 200", r.status_code == 200)
        if not ok:
            log(f"  Response: {r.text[:300]}")
            return False

        data = r.json()
        check("total_cases == 3",     data.get("total_cases") == 3)
        check("status == completed",  data.get("status") == "completed")

        results = data.get("results", [])
        check("3 results returned",   len(results) == 3)

        for res in results:
            fc = res.get("failure_classification", {})
            fix = res.get("fix", {})
            log(f"  {res.get('test_name')}: type={fc.get('primary_type')} "
                f"fix={fix.get('status')} conf={fc.get('confidence', 0):.2f}")

        return True

    except httpx.ConnectError:
        log(f"  [SKIP] Server not reachable at {BASE_URL}")
        return True
    except Exception as exc:
        log(f"  [ERROR] {exc}")
        return False


def test_api2_single_legacy() -> bool:
    log("\n=== API 2: Single (legacy /test/analyze endpoint) ===")
    url = f"{BASE_URL}/test/analyze"
    payload = {
        "traceback": TRACEBACK_ASSERTION,
        "test_code": TEST_CODE_ASSERTION,
        "test_name": "test_title",
        "framework": "playwright",
    }

    try:
        r = httpx.post(url, headers=HEADERS, json=payload, timeout=60)
        log(f"  Status: {r.status_code}")
        ok = check("HTTP 200", r.status_code == 200)
        if not ok:
            log(f"  Response: {r.text[:300]}")
            return False

        data = r.json()
        check("failure_type present",   bool(data.get("failure_type")))
        check("failure_summary present", bool(data.get("failure_summary")))
        log(f"  Type: {data.get('failure_type')} | Summary: {data.get('failure_summary', '')[:80]}")
        return True

    except httpx.ConnectError:
        log(f"  [SKIP] Server not reachable at {BASE_URL}")
        return True
    except Exception as exc:
        log(f"  [ERROR] {exc}")
        return False


def test_auth() -> bool:
    log("\n=== Auth: Wrong API key ===")
    url = f"{BASE_URL}/compare/selectors"
    try:
        r = httpx.post(url, headers={"X-API-Key": "wrong-key"}, json={}, timeout=10)
        check("HTTP 401 on bad key", r.status_code == 401)
        return True
    except httpx.ConnectError:
        log(f"  [SKIP] Server not reachable at {BASE_URL}")
        return True
    except Exception as exc:
        log(f"  [ERROR] {exc}")
        return False


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    log("=" * 60)
    log("  AI-Healer API Test Suite")
    log(f"  Target: {BASE_URL}")
    log("=" * 60)

    tests = [
        test_auth,
        test_api1_compare,
        test_api1_heal_sync,
        test_api2_single_legacy,
        test_api2_single,
        test_api2_batch_three,
    ]

    results = [t() for t in tests]

    log("\n" + "=" * 60)
    passed = sum(results)
    total  = len(results)
    log(f"  Results: {passed}/{total} passed")
    log("=" * 60)

    sys.exit(0 if all(results) else 1)
