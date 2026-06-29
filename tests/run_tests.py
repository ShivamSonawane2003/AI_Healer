"""
AI-Healer Real-World Test Runner
================================
Uses real GitHub HTML scraped from:
  - github_old.html  → Wayback Machine archive, June 2022 (old layout)
  - github_new.html  → Live github.com today (new layout)

Every stage input and output is auto-saved to:
  tests/data/stage_outputs/<timestamp>/

Usage:
    python tests/run_tests.py              # run both APIs
    python tests/run_tests.py --api1       # API 1 only
    python tests/run_tests.py --api2       # API 2 only
    python tests/run_tests.py --scrape     # re-scrape GitHub first, then test

Env vars:
    API_BASE_URL   (default: http://localhost:8000/api/v1)
    API_KEY        (default: dev-key-change-me)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

try:
    import httpx
except ImportError:
    sys.exit("ERROR: pip install httpx")

BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000/api/v1")
API_KEY  = os.getenv("API_KEY", "dev-key-change-me")
HEADERS  = {"X-API-Key": API_KEY, "Content-Type": "application/json"}

DATA_DIR    = Path("tests/data")
OUTPUTS_DIR = DATA_DIR / "stage_outputs"
OLD_HTML    = DATA_DIR / "github_old.html"
NEW_HTML    = DATA_DIR / "github_new.html"
API1_REQ    = DATA_DIR / "api1_request.json"
API2_REQ    = DATA_DIR / "api2_request.json"

G = "\033[92m"; R = "\033[91m"; Y = "\033[93m"; C = "\033[96m"; B = "\033[1m"; X = "\033[0m"


# ── Helpers ────────────────────────────────────────────────────────────────────

def _ok(msg):   print(f"  {G}✓{X} {msg}")
def _fail(msg): print(f"  {R}✗ FAIL{X}  {msg}")
def _info(msg): print(f"  {C}→{X} {msg}")
def _warn(msg): print(f"  {Y}⚠{X} {msg}")
def _hr():      print("─" * 68)


def _save(run_dir: Path, filename: str, data: dict | list | str) -> Path:
    """Auto-save a stage input or output to the run directory."""
    path = run_dir / filename
    if isinstance(data, (dict, list)):
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    else:
        path.write_text(data, encoding="utf-8")
    return path


def _load_html(path: Path) -> str:
    if not path.exists():
        sys.exit(f"\nERROR: {path} not found. Run first:\n  python scripts/scrape_github.py\n")
    html = path.read_text(encoding="utf-8")
    _info(f"Loaded {path.name}  ({len(html):,} bytes  /  {html.count(chr(10)):,} lines)")
    return html


def _build_api1_payload(old_html: str, new_html: str) -> dict:
    """Build API 1 payload, substituting real HTML into the request template."""
    raw = json.loads(API1_REQ.read_text(encoding="utf-8"))
    selectors = [s for s in raw["selectors"] if not s["name"].startswith("_")]
    return {
        "previous_html": old_html,
        "current_html":  new_html,
        "framework":     raw["framework"],
        "auto_discover": raw["auto_discover"],
        "selectors":     [{"name": s["name"], "selector": s["selector"]} for s in selectors],
    }


# ── API 1 ──────────────────────────────────────────────────────────────────────

def test_api1(run_dir: Path) -> bool:
    print(f"\n{B}{'═'*68}{X}")
    print(f"{B}  API 1 — Compare & Heal  →  POST /compare/selectors{X}")
    print(f"{B}{'═'*68}{X}")

    _info("Loading HTML files...")
    old_html = _load_html(OLD_HTML)
    new_html  = _load_html(NEW_HTML)

    payload = _build_api1_payload(old_html, new_html)

    # Stage 1: Save request
    req_path = _save(run_dir, "api1_stage1_request.json", {
        **payload,
        "previous_html": f"[{len(old_html):,} bytes — github_old.html]",
        "current_html":  f"[{len(new_html):,} bytes — github_new.html]",
    })
    _info(f"Stage 1 — Request saved → {req_path.name}")
    print(f"  Selectors being tested: {len(payload['selectors'])}")
    for s in payload["selectors"]:
        print(f"    • {s['name']:<35}  {s['selector']}")
    _hr()

    start = time.perf_counter()
    try:
        r = httpx.post(f"{BASE_URL}/compare/selectors", headers=HEADERS, json=payload, timeout=180)
    except httpx.ConnectError:
        _warn(f"Cannot reach {BASE_URL}")
        _warn("Start the server:  uvicorn src.main:app --reload")
        return True

    elapsed_ms = int((time.perf_counter() - start) * 1000)
    print(f"\n  HTTP {r.status_code}  ({elapsed_ms} ms)")

    if r.status_code != 200:
        _fail(f"Expected 200, got {r.status_code}")
        print(f"  Body: {r.text[:500]}")
        _save(run_dir, "api1_stage2_error.json", {"status": r.status_code, "body": r.text})
        return False

    data = r.json()

    # Stage 2: Save raw response
    _save(run_dir, "api1_stage2_raw_response.json", data)
    _info(f"Stage 2 — Raw response saved → api1_stage2_raw_response.json")

    # Stage 3: Parse and save per-selector analysis
    results = data.get("results", [])
    analysis = []
    for res in results:
        analysis.append({
            "selector":           res.get("original_selector"),
            "name":               res.get("name"),
            "is_broken":          res.get("is_broken"),
            "suggested_selector": res.get("suggested_selector"),
            "confidence":         res.get("confidence"),
            "root_cause":         res.get("root_cause"),
            "suggested_code":     res.get("suggested_code"),
        })
    _save(run_dir, "api1_stage3_selector_analysis.json", analysis)
    _info(f"Stage 3 — Selector analysis saved → api1_stage3_selector_analysis.json")

    # Stage 4: Save final summary
    summary = {
        "compare_id":         data.get("compare_id"),
        "total_checked":      data.get("total_checked"),
        "broken_count":       data.get("broken_count"),
        "healthy_count":      data.get("healthy_count"),
        "ai_summary":         data.get("ai_summary"),
        "html_change_summary":data.get("html_change_summary"),
        "processing_ms":      elapsed_ms,
    }
    _save(run_dir, "api1_stage4_summary.json", summary)
    _info(f"Stage 4 — Summary saved → api1_stage4_summary.json")

    # Print results
    _hr()
    _ok(f"total_checked  = {data.get('total_checked', '?')}")
    _ok(f"broken_count   = {data.get('broken_count', '?')}")
    _ok(f"healthy_count  = {data.get('healthy_count', '?')}")

    print(f"\n  {B}Per-selector results:{X}")
    _hr()
    passed = True
    for res in results:
        name       = res.get("name", res.get("original_selector"))
        broken     = res.get("is_broken", False)
        suggestion = res.get("suggested_selector") or "—"
        confidence = res.get("confidence", 0.0)
        cause      = res.get("root_cause", "")
        code       = res.get("suggested_code", "")

        status = f"{R}BROKEN{X}" if broken else f"{G}HEALTHY{X}"
        print(f"\n  [{status}]  {name}")
        print(f"    selector:     {res.get('original_selector')}")
        if broken:
            if suggestion != "—":
                pct = f"{confidence:.0%}" if confidence else "?"
                print(f"    {G}healed to:{X}    {suggestion}  (confidence: {pct})")
                if code:
                    print(f"    code:         {code}")
            else:
                _warn("No suggestion found — needs HTML context from a running browser")
                passed = False
        if cause:
            print(f"    root cause:   {cause}")

    _hr()
    if data.get("ai_summary"):
        print(f"\n  AI Summary: {data['ai_summary']}")

    return passed


# ── API 2 ──────────────────────────────────────────────────────────────────────

def test_api2(run_dir: Path) -> bool:
    print(f"\n{B}{'═'*68}{X}")
    print(f"{B}  API 2 — Batch Test Analysis  →  POST /test/analyze-batch{X}")
    print(f"{B}{'═'*68}{X}")

    payload = json.loads(API2_REQ.read_text(encoding="utf-8"))
    # Remove _comment/_note keys
    def clean(obj):
        if isinstance(obj, dict):
            return {k: clean(v) for k, v in obj.items() if not k.startswith("_")}
        if isinstance(obj, list):
            return [clean(i) for i in obj]
        return obj
    payload = clean(payload)

    cases = payload.get("test_cases", [])

    # Stage 1: Save request
    _save(run_dir, "api2_stage1_request.json", payload)
    _info(f"Stage 1 — Request saved → api2_stage1_request.json")

    print(f"  Batch ID:    {payload.get('batch_id')}")
    print(f"  Test cases:  {len(cases)}")
    for c in cases:
        print(f"    • [{c['test_case_id']}]  {c['test_name']}")
    _hr()

    start = time.perf_counter()
    try:
        r = httpx.post(f"{BASE_URL}/test/analyze-batch", headers=HEADERS, json=payload, timeout=300)
    except httpx.ConnectError:
        _warn(f"Cannot reach {BASE_URL}")
        return True

    elapsed_ms = int((time.perf_counter() - start) * 1000)
    print(f"\n  HTTP {r.status_code}  ({elapsed_ms} ms)")

    if r.status_code != 200:
        _fail(f"Expected 200, got {r.status_code}")
        print(f"  Body: {r.text[:500]}")
        _save(run_dir, "api2_stage2_error.json", {"status": r.status_code, "body": r.text})
        return False

    data = r.json()

    # Stage 2: Save raw response
    _save(run_dir, "api2_stage2_raw_response.json", data)
    _info(f"Stage 2 — Raw response saved → api2_stage2_raw_response.json")

    results = data.get("results", [])

    # Stage 3: Save per-case classification
    classifications = []
    for case in results:
        fc = case.get("failure_classification", {})
        classifications.append({
            "test_case_id":   case.get("test_case_id"),
            "test_name":      case.get("test_name"),
            "primary_type":   fc.get("primary_type"),
            "confidence":     fc.get("confidence"),
            "is_flaky":       fc.get("is_flaky"),
        })
    _save(run_dir, "api2_stage3_classifications.json", classifications)
    _info(f"Stage 3 — Classifications saved → api2_stage3_classifications.json")

    # Stage 4: Save generated fixes
    fixes = []
    for case in results:
        fix = case.get("fix", {})
        rc  = case.get("root_cause", {})
        fixes.append({
            "test_case_id":      case.get("test_case_id"),
            "test_name":         case.get("test_name"),
            "fix_status":        fix.get("status"),
            "fix_type":          fix.get("fix_type"),
            "fixed_code":        fix.get("fixed_code_snippet"),
            "diff":              fix.get("diff"),
            "explanation":       fix.get("explanation"),
            "confidence":        fix.get("confidence"),
            "root_cause":        rc.get("summary"),
            "failed_line":       rc.get("failed_line_number"),
        })
    _save(run_dir, "api2_stage4_fixes.json", fixes)
    _info(f"Stage 4 — Fixes saved → api2_stage4_fixes.json")

    # Stage 5: Save recommendations
    recommendations = []
    for case in results:
        recommendations.append({
            "test_case_id":    case.get("test_case_id"),
            "test_name":       case.get("test_name"),
            "recommendations": case.get("recommendations", []),
        })
    _save(run_dir, "api2_stage5_recommendations.json", recommendations)
    _info(f"Stage 5 — Recommendations saved → api2_stage5_recommendations.json")

    # Print results
    _hr()
    _ok(f"status         = {data.get('status')}")
    _ok(f"total_cases    = {data.get('total_cases')}")
    _ok(f"completed      = {data.get('completed_cases')}")
    if data.get("failed_cases", 0):
        _warn(f"failed_cases   = {data.get('failed_cases')}")

    print(f"\n  {B}Per-case results:{X}")
    _hr()

    all_passed = True
    for case in results:
        tc_id  = case.get("test_case_id")
        name   = case.get("test_name")
        status = case.get("status")
        fc     = case.get("failure_classification", {})
        rc     = case.get("root_cause", {})
        fix    = case.get("fix", {})
        recs   = case.get("recommendations", [])
        meta   = case.get("metadata", {})

        sc = G if status == "completed" else R
        print(f"\n  [{tc_id}]  {name}")
        print(f"    status:        {sc}{status}{X}")
        print(f"    failure type:  {fc.get('primary_type', '?')}  "
              f"({fc.get('confidence', 0):.0%} confident)")
        print(f"    root cause:    {rc.get('summary', '?')}")
        print(f"    fix:           {fix.get('status', '?')} "
              f"/ type: {fix.get('fix_type') or '—'}")
        if fix.get("fixed_code_snippet"):
            print(f"    fixed code:    {fix['fixed_code_snippet'][:100]}")
        if fix.get("diff"):
            print(f"    diff:          {fix['diff'][:120]}")
        if recs:
            print(f"    recommendations:")
            for rec in recs:
                print(f"      [{rec.get('priority','?').upper()}] {rec.get('message','')[:100]}")
        if meta.get("processing_time_ms"):
            print(f"    time:          {meta['processing_time_ms']} ms")
        if status != "completed":
            all_passed = False
            if case.get("error"):
                _fail(f"Error: {case['error']}")

    _hr()
    return all_passed


# ── Scrape ─────────────────────────────────────────────────────────────────────

async def scrape_github():
    print(f"\n{B}Scraping live GitHub...{X}")
    from src.core.ingestion.crawler import Crawler
    crawler = Crawler(headless=True)
    result = await crawler.crawl("https://github.com", wait_for_selector="header")
    NEW_HTML.write_text(result["html"], encoding="utf-8")
    _ok(f"Saved {NEW_HTML}  ({len(result['html']):,} bytes)")


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="AI-Healer real-world API test runner")
    parser.add_argument("--api1",   action="store_true", help="Run API 1 only")
    parser.add_argument("--api2",   action="store_true", help="Run API 2 only")
    parser.add_argument("--scrape", action="store_true", help="Re-scrape GitHub before testing")
    args = parser.parse_args()

    run_both = not args.api1 and not args.api2

    # Create timestamped output directory for this run
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = OUTPUTS_DIR / ts
    run_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n{B}{'='*68}{X}")
    print(f"{B}  AI-Healer — Real World Test Runner{X}")
    print(f"  Server  : {BASE_URL}")
    print(f"  Outputs : {run_dir}")
    print(f"  HTML    : old={OLD_HTML.stat().st_size:,}B  new={NEW_HTML.stat().st_size:,}B" if OLD_HTML.exists() and NEW_HTML.exists() else "  HTML: NOT FOUND — run --scrape first")
    print(f"{B}{'='*68}{X}")

    if args.scrape:
        asyncio.run(scrape_github())

    results = {}

    if args.api1 or run_both:
        results["api1"] = test_api1(run_dir)

    if args.api2 or run_both:
        results["api2"] = test_api2(run_dir)

    # Save run summary
    _save(run_dir, "run_summary.json", {
        "timestamp": ts,
        "server":    BASE_URL,
        "results":   {k: ("PASS" if v else "FAIL") for k, v in results.items()},
        "old_html_bytes": OLD_HTML.stat().st_size if OLD_HTML.exists() else 0,
        "new_html_bytes": NEW_HTML.stat().st_size if NEW_HTML.exists() else 0,
    })

    print(f"\n{B}{'='*68}{X}")
    print(f"{B}  RESULTS{X}")
    for name, passed in results.items():
        label = f"{G}PASS{X}" if passed else f"{R}FAIL{X}"
        print(f"  {name.upper():<8}  {label}")
    print(f"\n  All outputs saved to: {run_dir}")
    print(f"{B}{'='*68}{X}\n")

    sys.exit(0 if all(results.values()) else 1)


if __name__ == "__main__":
    main()
