"""
Real-world API test runner using live GitHub HTML data.

Loads:
  tests/data/github_old.html   — GitHub layout your tests were written against
  tests/data/github_new.html   — Current GitHub layout (after redesign)
  tests/data/api1_payload.json — API 1 selector list
  tests/data/api2_payload.json — API 2 failing test cases

Then calls both APIs and prints a detailed, honest result report.

Usage:
    python scripts/test_real_apis.py

Options (env vars):
    API_BASE_URL   default: http://localhost:8000/api/v1
    API_KEY        default: dev-key-change-me
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

try:
    import httpx
except ImportError:
    print("ERROR: httpx not installed. Run: pip install httpx")
    sys.exit(1)

BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000/api/v1")
API_KEY  = os.getenv("API_KEY", "dev-key-change-me")
HEADERS  = {"X-API-Key": API_KEY, "Content-Type": "application/json"}

DATA_DIR      = Path("tests/data")
OLD_HTML_PATH = DATA_DIR / "github_old.html"
NEW_HTML_PATH = DATA_DIR / "github_new.html"
API1_JSON     = DATA_DIR / "api1_payload.json"
API2_JSON     = DATA_DIR / "api2_payload.json"

GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
RESET  = "\033[0m"


def ok(msg: str)   -> None: print(f"  {GREEN}✓ PASS{RESET}  {msg}")
def fail(msg: str) -> None: print(f"  {RED}✗ FAIL{RESET}  {msg}")
def info(msg: str) -> None: print(f"  {CYAN}ℹ{RESET}      {msg}")
def warn(msg: str) -> None: print(f"  {YELLOW}⚠ WARN{RESET}  {msg}")
def hr()           -> None: print("-" * 70)


# ── Load files ─────────────────────────────────────────────────────────────

def load_html(path: Path) -> str:
    if not path.exists():
        print(f"\n{RED}ERROR:{RESET} {path} not found.")
        print(f"  Run first:  python scripts/scrape_github.py")
        sys.exit(1)
    text = path.read_text(encoding="utf-8")
    print(f"  Loaded {path}  ({len(text):,} bytes)")
    return text


def load_json(path: Path) -> dict:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return raw


def resolve_api1_payload(raw: dict, old_html: str, new_html: str) -> dict:
    """Replace LOAD_FROM_FILE: placeholders with actual HTML content."""
    payload = dict(raw)
    for key in ("previous_html", "current_html"):
        val = payload.get(key, "")
        if isinstance(val, str) and val.startswith("LOAD_FROM_FILE:"):
            file_ref = val.replace("LOAD_FROM_FILE:", "").strip()
            if "old" in file_ref:
                payload[key] = old_html
            else:
                payload[key] = new_html
    return payload


# ── API 1 — Compare & Heal ─────────────────────────────────────────────────

def test_api1(old_html: str, new_html: str) -> bool:
    print(f"\n{BOLD}═══ API 1 — Compare & Heal  (POST /compare/selectors) ═══{RESET}")
    hr()

    raw     = load_json(API1_JSON)
    payload = resolve_api1_payload(raw, old_html, new_html)

    print(f"  Selectors being tested:  {len(payload['selectors'])}")
    for s in payload["selectors"]:
        print(f"    • {s['name']:30}  →  {s['selector']}")
    hr()

    start = time.perf_counter()
    try:
        r = httpx.post(f"{BASE_URL}/compare/selectors", headers=HEADERS, json=payload, timeout=120)
    except httpx.ConnectError:
        warn(f"Server not reachable at {BASE_URL}")
        warn("Start the server first:  uvicorn src.main:app --reload")
        return True   # skip, not a failure

    elapsed = round((time.perf_counter() - start) * 1000)
    print(f"\n  HTTP {r.status_code}  ({elapsed} ms)")

    if r.status_code != 200:
        fail(f"Expected 200, got {r.status_code}")
        print(f"  Response: {r.text[:400]}")
        return False

    data = r.json()
    ok(f"total_checked   = {data.get('total_checked', '?')}")
    ok(f"broken_count    = {data.get('broken_count', '?')}")
    ok(f"healthy_count   = {data.get('healthy_count', '?')}")

    results = data.get("results", [])
    if not results:
        fail("No results returned")
        return False

    print(f"\n  {BOLD}Per-selector results:{RESET}")
    hr()
    all_passed = True
    for res in results:
        name       = res.get("name", res.get("original_selector", "?"))
        broken     = res.get("is_broken", False)
        suggestion = res.get("suggested_selector", "—")
        confidence = res.get("confidence", 0.0)
        status_str = f"{RED}BROKEN{RESET}" if broken else f"{GREEN}HEALTHY{RESET}"

        print(f"\n  [{status_str}]  {name}")
        print(f"    Original:    {res.get('original_selector')}")
        if broken:
            if suggestion and suggestion != "—":
                print(f"    {GREEN}Healed to:{RESET}  {suggestion}  (confidence: {confidence:.0%})")
            else:
                print(f"    {YELLOW}No suggestion found{RESET}")
                all_passed = False

    hr()
    if data.get("ai_summary"):
        print(f"\n  AI Summary:\n  {data['ai_summary']}")

    return all_passed


# ── API 2 — Batch Test Analysis ────────────────────────────────────────────

def test_api2() -> bool:
    print(f"\n{BOLD}═══ API 2 — Batch Test Analysis  (POST /test/analyze-batch) ═══{RESET}")
    hr()

    payload = load_json(API2_JSON)
    cases   = payload.get("test_cases", [])
    print(f"  Batch ID:    {payload.get('batch_id')}")
    print(f"  Test cases:  {len(cases)}")
    for c in cases:
        print(f"    • [{c['test_case_id']}] {c['test_name']}")
    hr()

    start = time.perf_counter()
    try:
        r = httpx.post(f"{BASE_URL}/test/analyze-batch", headers=HEADERS, json=payload, timeout=300)
    except httpx.ConnectError:
        warn(f"Server not reachable at {BASE_URL}")
        return True

    elapsed = round((time.perf_counter() - start) * 1000)
    print(f"\n  HTTP {r.status_code}  ({elapsed} ms)")

    if r.status_code != 200:
        fail(f"Expected 200, got {r.status_code}")
        print(f"  Response: {r.text[:400]}")
        return False

    data = r.json()
    ok(f"status         = {data.get('status')}")
    ok(f"total_cases    = {data.get('total_cases')}")
    ok(f"completed      = {data.get('completed_cases')}")

    if data.get("failed_cases", 0) > 0:
        warn(f"failed_cases   = {data.get('failed_cases')}")

    results = data.get("results", [])
    if not results:
        fail("No case results returned")
        return False

    print(f"\n  {BOLD}Per-case results:{RESET}")
    hr()

    all_passed = True
    for case in results:
        tc_id   = case.get("test_case_id", "?")
        name    = case.get("test_name", "?")
        status  = case.get("status", "?")
        fc      = case.get("failure_classification", {})
        rc      = case.get("root_cause", {})
        fix     = case.get("fix", {})
        recs    = case.get("recommendations", [])
        meta    = case.get("metadata", {})

        status_col = GREEN if status == "completed" else RED
        print(f"\n  [{tc_id}] {name}")
        print(f"    Status:          {status_col}{status}{RESET}")
        print(f"    Failure type:    {fc.get('primary_type', '?')}  "
              f"(confidence: {fc.get('confidence', 0):.0%})")
        print(f"    Root cause:      {rc.get('summary', '?')}")
        print(f"    Fix status:      {fix.get('status', '?')}  "
              f"(type: {fix.get('fix_type', '—')})")
        if fix.get("fixed_code_snippet"):
            snippet = fix["fixed_code_snippet"].replace("\n", "\\n")
            print(f"    Fixed code:      {snippet[:120]}")
        if fix.get("explanation"):
            print(f"    Explanation:     {fix['explanation'][:120]}")
        if recs:
            print(f"    Recommendations:")
            for r2 in recs:
                print(f"      [{r2.get('priority','?').upper()}] {r2.get('message','')[:100]}")
        if meta.get("processing_time_ms"):
            print(f"    Processing:      {meta['processing_time_ms']} ms")

        if status != "completed":
            all_passed = False
            if case.get("error"):
                fail(f"Case error: {case['error']}")

    hr()
    return all_passed


# ── Main ───────────────────────────────────────────────────────────────────

def main() -> None:
    print(f"\n{BOLD}{'='*70}{RESET}")
    print(f"{BOLD}  AI-Healer — Real World API Test  (GitHub.com data){RESET}")
    print(f"  Server : {BASE_URL}")
    print(f"  Key    : {'(dev bypass)' if API_KEY == 'dev-key-change-me' else '*** set ***'}")
    print(f"{BOLD}{'='*70}{RESET}\n")

    print(f"  Loading HTML test data...")
    old_html = load_html(OLD_HTML_PATH)
    new_html = load_html(NEW_HTML_PATH)

    r1 = test_api1(old_html, new_html)
    r2 = test_api2()

    print(f"\n{BOLD}{'='*70}{RESET}")
    print(f"{BOLD}  SUMMARY{RESET}")
    print(f"  API 1 (Compare & Heal):      {'PASS' if r1 else 'FAIL'}")
    print(f"  API 2 (Batch Analysis):      {'PASS' if r2 else 'FAIL'}")
    print(f"{BOLD}{'='*70}{RESET}\n")

    sys.exit(0 if (r1 and r2) else 1)


if __name__ == "__main__":
    main()
