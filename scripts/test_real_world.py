"""
Real-world API test using GitHub HTML snapshots.

Usage:
    python scripts/test_real_world.py

Requirements:
    - Server running: uvicorn src.main:app --reload
    - pip install httpx
    - Set API_KEY in .env (or leave default for dev mode)

What this tests:
    API 1 — Compare old GitHub header vs new GitHub header.
             Expects sign-in button, search input, nav links to be BROKEN.
    API 2 — 5 real Playwright test failures against GitHub.
             Tests: selector changed, search changed, assertion, ambiguous match, API rate limit.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx

# ── Config ────────────────────────────────────────────────────────────────────
BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000/api/v1")
API_KEY  = os.getenv("API_KEY", "dev-key-change-me")
HEADERS  = {"X-API-Key": API_KEY, "Content-Type": "application/json"}
TIMEOUT  = 120  # seconds — healing can take time with local LLM

DATA_DIR = Path(__file__).parent.parent / "tests" / "data"

PASS = "\033[92mPASS\033[0m"
FAIL = "\033[91mFAIL\033[0m"
INFO = "\033[94mINFO\033[0m"

results: list[bool] = []


def check(label: str, condition: bool, detail: str = "") -> bool:
    mark = PASS if condition else FAIL
    print(f"    [{mark}] {label}" + (f"  →  {detail}" if detail else ""))
    results.append(condition)
    return condition


def section(title: str) -> None:
    print(f"\n{'═' * 62}")
    print(f"  {title}")
    print(f"{'═' * 62}")


def load_html(filename: str) -> str:
    path = DATA_DIR / filename
    if not path.exists():
        print(f"  [{FAIL}] File not found: {path}")
        sys.exit(1)
    return path.read_text(encoding="utf-8")


# ── API 1 — Compare & Heal ────────────────────────────────────────────────────

def test_api1_compare_github() -> None:
    section("API 1 · Compare GitHub old vs new HTML")

    old_html = load_html("github_old.html")
    new_html = load_html("github_new.html")

    payload = {
        "previous_html": old_html,
        "current_html":  new_html,
        "framework": "playwright",
        "auto_discover": True,
        "selectors": [
            {"name": "Sign In Button",       "selector": "#user-links a"},
            {"name": "Search Input",          "selector": "input#query-builder-test"},
            {"name": "Features Nav Link",     "selector": "a.HeaderMenu-link[href='/features']"},
            {"name": "Hero Sign Up CTA",      "selector": "#hero-cta-signup"},
            {"name": "Star Button (repo 1)",  "selector": "#repo-1 .btn.btn-sm"},
            {"name": "Enterprise Nav Link",   "selector": "a.HeaderMenu-link[href='/enterprise']"},
            {"name": "Pricing Nav Link",      "selector": "a.HeaderMenu-link[href='/pricing']"},
        ],
    }

    try:
        print(f"\n  POST {BASE_URL}/compare/selectors")
        r = httpx.post(f"{BASE_URL}/compare/selectors", headers=HEADERS, json=payload, timeout=TIMEOUT)
        print(f"  Status: {r.status_code}")

        if not check("HTTP 200", r.status_code == 200, r.text[:200] if r.status_code != 200 else ""):
            return

        data = r.json()
        check("compare_id present",  bool(data.get("compare_id")))
        check("total_checked == 7",  data.get("total_checked") == 7,
              f"got {data.get('total_checked')}")
        check("broken_count >= 5",   data.get("broken_count", 0) >= 5,
              f"got {data.get('broken_count')}")

        print(f"\n  ── Per-selector results ──")
        for sel in data.get("results", []):
            status  = "BROKEN  " if sel.get("is_broken") else "healthy "
            suggest = sel.get("suggested_selector") or "—"
            conf    = sel.get("confidence", 0.0)
            print(f"    [{status}] {sel.get('name', sel.get('original_selector'))}")
            print(f"              old: {sel.get('original_selector')}")
            if sel.get("is_broken"):
                print(f"              new: {suggest}  (confidence {conf:.0%})")

        if data.get("ai_summary"):
            print(f"\n  AI summary: {data['ai_summary']}")

    except httpx.ConnectError:
        print(f"  [SKIP] Cannot reach {BASE_URL}  — is the server running?")


def test_api1_heal_sync_github() -> None:
    section("API 1 · Heal Sync — fix search input selector")

    new_html = load_html("github_new.html")

    payload = {
        "html": new_html,
        "url": "https://github.com",
        "selectors": [
            {"selector": "input#query-builder-test", "selector_type": "css"},
            {"selector": "#user-links a",             "selector_type": "css"},
            {"selector": "#hero-cta-signup",          "selector_type": "css"},
        ],
    }

    try:
        print(f"\n  POST {BASE_URL}/heal/sync")
        r = httpx.post(f"{BASE_URL}/heal/sync", headers=HEADERS, json=payload, timeout=TIMEOUT)
        print(f"  Status: {r.status_code}")

        if not check("HTTP 200", r.status_code == 200, r.text[:200] if r.status_code != 200 else ""):
            return

        data = r.json()
        check("selectors_analyzed == 3", data.get("selectors_analyzed") == 3,
              f"got {data.get('selectors_analyzed')}")

        print(f"\n  ── Heal results ──")
        for res in data.get("results", []):
            healed  = res.get("was_healed")
            broken  = res.get("is_broken")
            new_sel = res.get("new_selector") or "—"
            old_sel = res.get("original_selector")
            conf    = res.get("confidence", 0.0)
            print(f"    original: {old_sel}")
            print(f"    broken:   {broken}   healed: {healed}   confidence: {conf:.0%}")
            if healed:
                print(f"    fixed:    {new_sel}")
            print()

    except httpx.ConnectError:
        print(f"  [SKIP] Cannot reach {BASE_URL}  — is the server running?")


# ── API 2 — Batch Test Failure Analysis ───────────────────────────────────────

def test_api2_batch_github() -> None:
    section("API 2 · Batch — 5 real GitHub Playwright failures")

    payload_path = DATA_DIR / "api2_payload.json"
    payload = json.loads(payload_path.read_text(encoding="utf-8"))

    try:
        print(f"\n  POST {BASE_URL}/test/analyze-batch")
        print(f"  Sending {len(payload['test_cases'])} test cases...")
        r = httpx.post(f"{BASE_URL}/test/analyze-batch", headers=HEADERS, json=payload, timeout=TIMEOUT)
        print(f"  Status: {r.status_code}")

        if not check("HTTP 200", r.status_code == 200, r.text[:300] if r.status_code != 200 else ""):
            return

        data = r.json()
        check("batch_id present",           bool(data.get("batch_id")))
        check("status == completed",        data.get("status") == "completed",
              data.get("status"))
        check("total_cases == 5",           data.get("total_cases") == 5,
              f"got {data.get('total_cases')}")
        check("completed_cases == 5",       data.get("completed_cases") == 5,
              f"got {data.get('completed_cases')}")

        print(f"\n  ── Per-case results ──")
        for case in data.get("results", []):
            tc_id   = case.get("test_case_id")
            name    = case.get("test_name")
            status  = case.get("status")
            fc      = case.get("failure_classification") or {}
            rc      = case.get("root_cause") or {}
            fix     = case.get("fix") or {}
            recs    = case.get("recommendations") or []

            ftype   = fc.get("primary_type", "unknown")
            conf    = fc.get("confidence", 0.0)
            summary = rc.get("summary", "—")
            fix_st  = fix.get("status", "—")
            snippet = fix.get("fixed_code_snippet")

            print(f"\n  [{tc_id}] {name}")
            print(f"    status:          {status}")
            print(f"    failure_type:    {ftype}  (confidence {conf:.0%})")
            print(f"    root_cause:      {summary[:120]}")
            print(f"    fix_status:      {fix_st}")
            if snippet:
                print(f"    fixed_snippet:   {snippet[:120]}")
            for rec in recs:
                print(f"    recommendation:  [{rec.get('priority','?').upper()}] {rec.get('message','')[:100]}")

    except httpx.ConnectError:
        print(f"  [SKIP] Cannot reach {BASE_URL}  — is the server running?")


# ── Ingest GitHub via the project itself ─────────────────────────────────────

def test_ingest_github_live() -> None:
    section("BONUS · Ingest live github.com using the project crawler")

    payload = {
        "url": "https://github.com",
        "wait_for_selector": "header",
        "capture_screenshot": False,
    }

    try:
        print(f"\n  POST {BASE_URL}/ingest/url")
        r = httpx.post(f"{BASE_URL}/ingest/url", headers=HEADERS, json=payload, timeout=30)
        print(f"  Status: {r.status_code}")

        if not check("HTTP 202 (accepted)", r.status_code == 202, r.text[:200] if r.status_code != 202 else ""):
            return

        data = r.json()
        job_id = data.get("job_id")
        check("job_id present", bool(job_id), job_id)
        print(f"\n  Job ID: {job_id}")
        print(f"  Poll status: GET {BASE_URL}/jobs/{job_id}")
        print(f"  The crawler will open github.com with Playwright and save the live HTML snapshot.")

    except httpx.ConnectError:
        print(f"  [SKIP] Cannot reach {BASE_URL}  — is the server running?")


# ── Runner ────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("╔══════════════════════════════════════════════════════════╗")
    print("║   AI-Healer · Real World Test · GitHub.com              ║")
    print(f"║   Target: {BASE_URL:<47}║")
    print("╚══════════════════════════════════════════════════════════╝")

    test_api1_compare_github()
    test_api1_heal_sync_github()
    test_api2_batch_github()
    test_ingest_github_live()

    print(f"\n{'═' * 62}")
    passed = sum(results)
    total  = len(results)
    color  = "\033[92m" if passed == total else "\033[91m"
    print(f"  {color}Results: {passed}/{total} checks passed\033[0m")
    print(f"{'═' * 62}\n")
    sys.exit(0 if passed == total else 1)
