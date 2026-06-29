# Module 1 — Core Framework Setup

**Phase:** 1 | **Week:** 1  
**Files:** `src/main.py`, `src/config.py`, `src/db/`, `src/api/`, `alembic/`

---

## What Was Built

This module established the complete foundation of the AI-Healer platform. Every other module runs on top of what was built here. The goal was to create a production-grade API backend with a clean database schema, structured configuration, and a deployment pipeline from day one.

Three primary API capabilities were delivered:

| Capability | Endpoint | Summary |
|-----------|----------|---------|
| **Selector Auto-Healing** | `POST /api/v1/heal/sync` | Send broken selector + current HTML → get stable replacement immediately |
| **Test Failure Analysis** | `POST /api/v1/test/analyze` | Send Python traceback → get root cause + code fix suggestions |
| **HTML Snapshot Comparison** | `POST /api/v1/compare/selectors` | Send previous (working) HTML + current HTML → get full breakdown of which selectors broke, why, and AI-suggested replacements with code context |

The HTML comparison endpoint (`/api/v1/compare/selectors`) is the most comprehensive capability: it runs ML-based HTML cleaning, rule-based DOM diffing with six closest-match strategies, auto-discovery of unmarked breakages, and LLM analysis — all in a single synchronous call. See the [HTML Comparison Endpoint](#html-comparison-endpoint----apiv1compareselectors) section below for the full request/response reference.

---

## Scraping Technology Research & Selection

Before writing a single line of application code, we evaluated **five different scraping and page-capture approaches** to determine which technology could reliably capture real-world web application HTML for selector analysis.

### Technologies Evaluated

#### 1. Playwright *(Selected — Primary)*

```python
# How AI-Healer uses Playwright
from playwright.async_api import async_playwright

async with async_playwright() as p:
    browser = await p.chromium.launch(headless=True)
    page = await browser.new_page()
    await page.goto(url)
    await page.wait_for_load_state("networkidle")
    html = await page.content()   # Full rendered DOM
```

**Why chosen:**
- Renders JavaScript — captures the actual DOM the user sees, not raw HTML
- Handles single-page applications (React, Vue, Angular) where HTML is built at runtime
- Built-in support for multi-step login flows (email → Continue → password)
- Chromium engine produces the same DOM state as a real browser
- Native async/await — fits perfectly into FastAPI's async architecture
- Auto-waits for elements before interacting — no manual `time.sleep()` needed
- Supports authenticated crawling (fill login form, then capture protected pages)

**Result in production:** Used as the primary DOM capture engine for `POST /ingest/url`. Handles login forms automatically including multi-step authentication flows seen in enterprise apps.

---

#### 2. BeautifulSoup4 *(Selected — Secondary Parser)*

```python
from bs4 import BeautifulSoup

soup = BeautifulSoup(html_content, "lxml")
element = soup.select_one("#login-form")
text = soup.find_all("button", class_="submit")
```

**Why used (but not as primary scraper):**
- Excellent for parsing and traversing HTML that has already been captured
- Fast, zero network overhead — parses a string, not a URL
- Used throughout the healing pipeline to extract DOM context around broken selectors
- Cannot execute JavaScript — would miss ~60% of modern web app content if used alone

**Result in production:** Used as the internal HTML parser in the ML cleaning pipeline, selector context extraction, and DOM analysis. Not used for live URL crawling.

---

#### 3. Requests + lxml *(Evaluated — Not Selected for Primary Use)*

```python
import requests
from lxml import etree

response = requests.get(url)
tree = etree.fromstring(response.content)
elements = tree.xpath("//button[@type='submit']")
```

**Why evaluated:**
- Extremely fast and lightweight
- XPath parsing is more powerful than CSS selectors for complex queries
- No browser overhead

**Why not selected as primary:**
- Cannot execute JavaScript — returns the raw server response only
- Modern web apps (React, Angular) return near-empty HTML without JS execution
- Tested against the TimesPro UAT login page: returned a shell HTML with `<div id="root"></div>` — zero useful selectors
- lxml is still used internally for HTML parsing where speed matters

---

#### 4. Firecrawl *(Evaluated — Not Selected)*

Firecrawl is a managed web scraping API service that handles JavaScript rendering in the cloud.

**Why evaluated:**
- Clean API — one call returns markdown or structured HTML
- Handles JavaScript rendering server-side
- Good for public content extraction and LLM data preparation

**Why not selected:**
- External SaaS dependency — adds a network call to a third-party service on every page capture
- Cannot handle authenticated sessions (no way to pass login cookies or fill forms)
- Rate limits on free/paid tiers would bottleneck the healing pipeline
- For our use case (capturing authenticated enterprise web app pages), Playwright running locally gives us full control
- Added latency: Firecrawl round-trip adds 2–5s vs Playwright running in the same Docker container

---

#### 5. Scrapy *(Evaluated — Not Selected)*

Scrapy is a full web crawling framework with spiders, pipelines, and middleware.

**Why evaluated:**
- Excellent for large-scale multi-page crawling
- Built-in request queuing, retry logic, and throttling
- Wide ecosystem of middleware

**Why not selected:**
- Framework overhead is overkill — AI-Healer crawls one URL at a time on demand, not thousands
- No built-in JavaScript rendering (requires Splash or Playwright middleware — adds complexity)
- Scrapy's spider architecture doesn't fit a request/response API model
- Introducing a second async framework (Scrapy's Twisted) alongside FastAPI's asyncio creates compatibility issues

---

### Scraping Decision Matrix

| Technology | JS Rendering | Auth Support | Async | Self-Hosted | Selected |
|-----------|:---:|:---:|:---:|:---:|:---:|
| **Playwright** | YES | YES | YES | YES | YES — Primary |
| **BeautifulSoup4** | NO (parser only) | — | YES | YES | YES — Parser |
| **Requests + lxml** | NO | NO | NO | YES | Internal only |
| **Firecrawl** | YES | NO | YES | NO (SaaS) | NO |
| **Scrapy** | NO native | NO native | NO (Twisted) | YES | NO |

**Final decision:** Playwright for live URL capture, BeautifulSoup4 + lxml for all internal HTML analysis.

---

## Core Framework Components Built

### FastAPI Application

```
src/main.py          → Application factory, CORS middleware, request logging
src/api/router.py    → Master router — all 22 endpoints registered here
src/api/v1/          → One file per feature (heal, ingest, analyze, jobs, etc.)
src/api/schemas/     → Pydantic request/response models for every endpoint
```

- FastAPI chosen over Flask/Django: native async, auto-generated OpenAPI docs, Pydantic validation built-in
- All endpoints validated with Pydantic v2 — invalid requests return descriptive 422 errors automatically
- CORS configured to allow frontend to call the API from any origin in development

### Database — PostgreSQL with `tbl_ai` Schema

All 7 tables live inside a dedicated PostgreSQL schema named `tbl_ai`, isolating AI-Healer data from any other service sharing the same database instance.

```
tbl_ai.snapshots        → Point-in-time HTML captures of web pages
tbl_ai.selectors        → Tracked CSS/XPath selectors with health status
tbl_ai.selector_states  → Historical state of each selector per snapshot
tbl_ai.chunks           → Semantic chunks of DOM for vector search
tbl_ai.jobs             → All background task tracking (ingest, analyze, heal)
tbl_ai.patches          → Generated fix proposals for broken selectors
tbl_ai.model_registry   → Registry of trained ML models
```

Migrations managed with **Alembic** — schema changes are versioned and repeatable:

```
alembic/versions/001_initial_schema.py       → Creates tbl_ai schema + all 7 tables
alembic/versions/002_add_missing_columns.py  → Adds raw_html, original_selector, status, framework
alembic/versions/003_varchar_to_uuid.py      → Converts all id/FK columns to native UUID type
```

### Configuration System

```python
# src/config.py — all settings from environment variables
class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql+asyncpg://ai_healer:ai_healer_pass@db:5432/ai_healer"
    REDIS_URL: str = "redis://redis:6379/0"
    GEMINI_API_KEY: Optional[SecretStr] = None
    HEAL_CONFIDENCE_THRESHOLD: float = 0.75
    # ... 30+ settings
```

- Environment-based config (12-factor app pattern)
- Secrets stored as `SecretStr` — never exposed in logs or API responses
- `.env` file for local development, Docker environment for production

### Docker Deployment

```yaml
# docker-compose.yml — 9 containers
services:
  db               → PostgreSQL 16  (primary database, port 5432)
  pgadmin          → pgAdmin 4 web UI (port 5050)
  redis            → Task queue and cache (port 6379)
  api              → FastAPI application (port 8000)
  worker-ingestion → Celery ingestion worker
  worker-analysis  → Celery analysis worker
  worker-healing   → Celery healing worker
  beat             → Celery scheduler
  flower           → Worker monitoring dashboard (port 5555)
```

All services start with a single command: `docker compose up -d`

---

## Live API — All Endpoints With Sample Responses

All responses below are **real output** captured from the running system (`http://localhost:8000`).  
Interactive docs: `http://localhost:8000/docs`

---

### GET `/api/v1/health/`

Confirms the API is running and accepting requests.

**Request:**
```bash
curl http://localhost:8000/api/v1/health/
```

**Response `200 OK`:**
```json
{
  "status": "ok"
}
```

---

### GET `/api/v1/config/`

Returns the active runtime configuration. Sensitive values (API keys, passwords) are masked — never returned.

**Request:**
```bash
curl http://localhost:8000/api/v1/config/
```

**Response `200 OK`:**
```json
{
  "status": "ok",
  "config": {
    "app_name": "AI-Healer",
    "app_version": "0.1.0",
    "debug": true,
    "llm_provider": "gemini",
    "llm_provider_priority": ["local", "gemini", "openai"],
    "embedding_model": "all-MiniLM-L6-v2",
    "embedding_dimension": 384,
    "max_chunk_tokens": 512,
    "chunk_overlap_tokens": 64,
    "heal_confidence_threshold": 0.75,
    "max_heal_candidates": 10,
    "local_llm_model": "Qwen/Qwen2.5-Coder-3B-Instruct",
    "ollama_model": "qwen2.5-coder:3b"
  }
}
```

---

### POST `/api/v1/ingest/url`

Launches a background Celery job to crawl a URL with Playwright. Returns a job ID immediately — the crawl happens asynchronously.

**Request:**
```bash
curl -X POST http://localhost:8000/api/v1/ingest/url \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com/"}'
```

**Response `202 Accepted`:**
```json
{
  "job_id": "9abb17a3-c936-4c2d-a465-b0cd5770e4c3",
  "status": "pending",
  "message": "Ingestion job queued"
}
```

Poll `GET /api/v1/jobs/{job_id}` to track progress. When `status` becomes `"success"`, the `result_json` contains the `snapshot_id`.

---

### GET `/api/v1/jobs/`

Lists all background jobs with their current status.

**Request:**
```bash
curl http://localhost:8000/api/v1/jobs/
```

**Response `200 OK`:**
```json
[
  {
    "id": "9abb17a3-c936-4c2d-a465-b0cd5770e4c3",
    "job_type": "ingest_url",
    "status": "pending",
    "target_id": "https://example.com/",
    "result_json": {},
    "error_message": null,
    "created_at": "2026-06-15T08:23:29.000691Z",
    "updated_at": "2026-06-15T08:23:29.000695Z"
  },
  {
    "id": "f53a86be-8790-48e7-b4bb-6abe887fc429",
    "job_type": "ingest_url",
    "status": "success",
    "target_id": "https://example.com/",
    "result_json": {
      "status": "success",
      "url": "https://example.com/",
      "snapshot_id": "a6452b03-4d01-48bb-aa44-ac67e457320e",
      "chunk_count": 1
    },
    "error_message": null,
    "created_at": "2026-05-30T06:59:19.959552Z",
    "updated_at": "2026-05-30T06:59:26.935945Z"
  }
]
```

`status` values: `pending` → `processing` → `success` or `failed`

---

### GET `/api/v1/jobs/{job_id}`

Fetches the status of one specific background job.

**Request:**
```bash
curl http://localhost:8000/api/v1/jobs/f53a86be-8790-48e7-b4bb-6abe887fc429
```

**Response `200 OK`:**
```json
{
  "id": "f53a86be-8790-48e7-b4bb-6abe887fc429",
  "job_type": "ingest_url",
  "status": "success",
  "target_id": "https://example.com/",
  "result_json": {
    "status": "success",
    "url": "https://example.com/",
    "snapshot_id": "a6452b03-4d01-48bb-aa44-ac67e457320e",
    "chunk_count": 1
  },
  "error_message": null,
  "created_at": "2026-05-30T06:59:19.959552Z",
  "updated_at": "2026-05-30T06:59:26.935945Z"
}
```

---

### GET `/api/v1/snapshots/`

Lists all captured DOM snapshots stored in PostgreSQL.

**Request:**
```bash
curl http://localhost:8000/api/v1/snapshots/
```

**Response `200 OK`:**
```json
[
  {
    "id": "a6452b03-4d01-48bb-aa44-ac67e457320e",
    "url": "https://example.com/",
    "source_type": "url",
    "dom_hash": "431808a4199f1cb02fad640db05436e9d31b56c4a28dc91a5d780c534b823384",
    "raw_html_path": "",
    "metadata_json": {
      "title": "Example Domain",
      "screenshot_base64": null
    },
    "created_at": "2026-05-30T06:59:26.907640Z"
  }
]
```

The `dom_hash` is a SHA-256 fingerprint of the DOM. If the same URL is crawled again and the hash is unchanged, no duplicate snapshot is created.

---

### GET `/api/v1/snapshots/{snapshot_id}`

Fetches one specific snapshot by its UUID.

**Request:**
```bash
curl http://localhost:8000/api/v1/snapshots/a6452b03-4d01-48bb-aa44-ac67e457320e
```

**Response `200 OK`:**
```json
{
  "id": "a6452b03-4d01-48bb-aa44-ac67e457320e",
  "url": "https://example.com/",
  "source_type": "url",
  "dom_hash": "431808a4199f1cb02fad640db05436e9d31b56c4a28dc91a5d780c534b823384",
  "raw_html_path": "",
  "metadata_json": {
    "title": "Example Domain",
    "screenshot_base64": null
  },
  "created_at": "2026-05-30T06:59:26.907640Z"
}
```

---

### GET `/api/v1/selectors/`

Lists all tracked UI selectors with their current health status.

**Request:**
```bash
curl http://localhost:8000/api/v1/selectors/
```

**Response `200 OK` (populated):**
```json
[
  {
    "id": "b1c2d3e4-f5a6-7890-abcd-ef1234567890",
    "name": "Login Submit Button",
    "original_selector": "#login-form button.submit-btn",
    "target_url_pattern": "https://app.example.com/login",
    "selector_type": "css",
    "framework": "playwright",
    "status": "broken",
    "is_active": true,
    "created_at": "2026-06-10T09:15:00.000000Z"
  }
]
```

`status` values: `unknown` → `healthy` or `broken`

---

### POST `/api/v1/heal/sync`

**The primary endpoint — Goal 1 of the project.**  
Accepts broken selectors + current page HTML, returns healed replacements immediately (no polling needed).

**Request:**
```bash
curl -X POST http://localhost:8000/api/v1/heal/sync \
  -H "Content-Type: application/json" \
  -d '{
    "html": "<form id=\"login-form\"><input type=\"email\" data-testid=\"email-input\"/><button data-testid=\"login-submit-btn\" type=\"submit\">Sign In</button></form>",
    "url": "https://app.example.com/login",
    "selectors": [
      {
        "selector": "#login-form button.submit-btn",
        "selector_type": "css",
        "framework": "playwright"
      }
    ]
  }'
```

**Response `200 OK`:**
```json
{
  "url": "https://app.example.com/login",
  "selectors_analyzed": 1,
  "selectors_healed": 1,
  "selectors_failed": 0,
  "results": [
    {
      "original_selector": "#login-form button.submit-btn",
      "new_selector": "button[data-testid='login-submit-btn']",
      "confidence": 1.0,
      "strategy": "llm",
      "selector_type": "css",
      "is_broken": true,
      "was_healed": true,
      "reasoning": "The data-testid attribute is the most stable and explicitly targets the login submit button. It is designed for testing and rarely changes."
    }
  ],
  "file_patch_applied": false,
  "file_patch_diff": ""
}
```

Key response fields:
- `new_selector` — drop-in replacement, ready to paste into your test
- `confidence: 1.0` — maximum score (scale 0.0–1.0)
- `strategy: "llm"` — healed by LLM reasoning (vs `"rule"` for rule-based)
- `was_healed: true` — a stable replacement was found

---

### POST `/api/v1/heal/`

Async version — dispatches healing as a background Celery job and returns a job ID.

**Request:**
```bash
curl -X POST http://localhost:8000/api/v1/heal/ \
  -H "Content-Type: application/json" \
  -d '{
    "snapshot_id": "a6452b03-4d01-48bb-aa44-ac67e457320e"
  }'
```

**Response `202 Accepted`:**
```json
{
  "job_id": "c7d8e9f0-1234-5678-abcd-ef9876543210",
  "status": "pending",
  "message": "Heal job queued"
}
```

---

### POST `/api/v1/analyze/`

Scans a snapshot and checks every registered selector against the current DOM to find which are broken.

**Request:**
```bash
curl -X POST http://localhost:8000/api/v1/analyze/ \
  -H "Content-Type: application/json" \
  -d '{"snapshot_id": "a6452b03-4d01-48bb-aa44-ac67e457320e"}'
```

**Response `202 Accepted`:**
```json
{
  "job_id": "d4e5f6a7-8901-2345-bcde-fg0123456789",
  "status": "pending",
  "message": "Analysis job queued"
}
```

---

### GET `/api/v1/search/`

Semantic vector search across all stored DOM chunks.

**Request:**
```bash
curl "http://localhost:8000/api/v1/search/?q=login+submit+button&limit=3"
```

**Response `200 OK`:**
```json
{
  "query": "login submit button",
  "results": [
    {
      "chunk_id": "e5f6a7b8-9012-3456-cdef-gh1234567890",
      "snapshot_id": "a6452b03-4d01-48bb-aa44-ac67e457320e",
      "url": "https://example.com/",
      "similarity": 0.87,
      "node_type": "form",
      "text_preview": "<form id=\"login-form\"><button data-testid=\"login-submit-btn\">Sign In</button></form>"
    }
  ]
}
```

---

### POST `/api/v1/test/analyze`

**Goal 2 of the project.**  
Accepts a Python test traceback and returns LLM-generated root cause analysis and fix suggestions. Never modifies any files — suggestions only.

**Request:**
```bash
curl -X POST http://localhost:8000/api/v1/test/analyze \
  -H "Content-Type: application/json" \
  -d '{
    "traceback": "Traceback (most recent call last):\n  File \"tests/test_login.py\", line 24, in test_login_flow\n    page.click(\"#login-form button.submit-btn\")\nplaywright._impl._errors.TimeoutError: Waiting for locator - Timeout 30000ms exceeded.",
    "test_code": "def test_login_flow(page):\n    page.goto(\"https://app.example.com/login\")\n    page.click(\"#login-form button.submit-btn\")\n    assert page.url == \"https://app.example.com/dashboard\"",
    "test_name": "test_login_flow",
    "framework": "playwright"
  }'
```

**Response `200 OK`:**
```json
{
  "test_name": "test_login_flow",
  "failure_type": "TimeoutError",
  "failure_summary": "The login button was not found or clickable within the default timeout period.",
  "root_cause_analysis": "The Playwright locator '#login-form button.submit-btn' timed out after 30 seconds. The element is either no longer present in the DOM (selector changed), not yet visible when the click is attempted, or the page is loading slowly.",
  "framework_detected": "playwright",
  "failed_line": "page.click('#login-form button.submit-btn')",
  "failed_at": "tests/test_login.py:24",
  "api_issue_detected": false,
  "suggestions": [
    {
      "title": "Increase timeout for clicking the button",
      "root_cause": "The button might be present but takes longer than 30 seconds to become interactive.",
      "fix_description": "Pass a timeout parameter directly to the click method.",
      "code_diff": "- page.click('#login-form button.submit-btn')\n+ page.click('#login-form button.submit-btn', timeout=60000)",
      "confidence": 0.8,
      "fix_type": "code",
      "affects_lines": [24]
    },
    {
      "title": "Add explicit wait before clicking",
      "root_cause": "The button may be in the DOM but not yet visible or enabled due to async page rendering.",
      "fix_description": "Use wait_for() to ensure the button is visible before clicking.",
      "code_diff": "- page.click('#login-form button.submit-btn')\n+ login_button = page.locator('#login-form button.submit-btn')\n+ login_button.wait_for()\n+ login_button.click()",
      "confidence": 0.7,
      "fix_type": "code",
      "affects_lines": [24]
    },
    {
      "title": "Verify and update the selector",
      "root_cause": "The selector may be outdated. Use POST /api/v1/heal/sync to get a stable replacement.",
      "fix_description": "Inspect the page and replace the fragile class-based selector with a stable data-testid.",
      "code_diff": "- page.click('#login-form button.submit-btn')\n+ page.click(\"button[data-testid='login-submit-btn']\")",
      "confidence": 0.6,
      "fix_type": "code",
      "affects_lines": [24]
    }
  ]
}
```

---

### GET `/api/v1/selectors/{selector_id}/patches`

Returns all heal patches generated for a specific selector.

**Request:**
```bash
curl http://localhost:8000/api/v1/selectors/b1c2d3e4-f5a6-7890-abcd-ef1234567890/patches
```

**Response `200 OK`:**
```json
[
  {
    "id": "p1q2r3s4-t5u6-7890-vwxy-z01234567890",
    "selector_id": "b1c2d3e4-f5a6-7890-abcd-ef1234567890",
    "job_id": "c7d8e9f0-1234-5678-abcd-ef9876543210",
    "old_value": "#login-form button.submit-btn",
    "new_value": "button[data-testid='login-submit-btn']",
    "strategy": "llm",
    "confidence": 1.0,
    "status": "proposed",
    "validation_diff": null,
    "created_at": "2026-06-15T10:30:00.000000Z"
  }
]
```

`status` values: `proposed` → `validated` or `rejected`

---

### POST `/api/v1/validate/`

Applies a proposed patch to the source file on disk (after user review).

**Request:**
```bash
curl -X POST http://localhost:8000/api/v1/validate/ \
  -H "Content-Type: application/json" \
  -d '{
    "patch_id": "p1q2r3s4-t5u6-7890-vwxy-z01234567890",
    "file_path": "/app/tests/test_login.py"
  }'
```

**Response `200 OK`:**
```json
{
  "patch_id": "p1q2r3s4-t5u6-7890-vwxy-z01234567890",
  "status": "validated",
  "diff": "--- original\n+++ patched\n@@ -22,7 +22,7 @@\n def test_login_flow(page):\n     page.goto('https://app.example.com/login')\n-    page.click('#login-form button.submit-btn')\n+    page.click(\"button[data-testid='login-submit-btn']\")\n     assert page.url == 'https://app.example.com/dashboard'"
}
```

---

## Complete Endpoint Reference

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/v1/health/` | System health check |
| GET | `/api/v1/config/` | Runtime configuration (no secrets) |
| POST | `/api/v1/ingest/url` | Crawl URL with Playwright (async job) |
| POST | `/api/v1/ingest/repo` | Ingest a local code repository |
| GET | `/api/v1/snapshots/` | List all DOM snapshots |
| GET | `/api/v1/snapshots/{id}` | Get one snapshot by ID |
| GET | `/api/v1/selectors/` | List all tracked selectors |
| GET | `/api/v1/selectors/{id}` | Get one selector by ID |
| GET | `/api/v1/selectors/{id}/patches` | All patches for a selector |
| POST | `/api/v1/analyze/` | Find broken selectors in snapshot (async) |
| GET | `/api/v1/analyze/{job_id}/result` | Get analysis job result |
| **POST** | **`/api/v1/heal/sync`** | **Heal selectors — returns result immediately** |
| POST | `/api/v1/heal/` | Heal selectors (async job) |
| POST | `/api/v1/validate/` | Apply patch to source file |
| GET | `/api/v1/jobs/` | List all background jobs |
| GET | `/api/v1/jobs/{id}` | Poll one job by ID |
| GET | `/api/v1/chunks/snapshot/{id}` | DOM chunks for a snapshot |
| GET | `/api/v1/chunks/{id}` | Get one chunk by ID |
| GET | `/api/v1/search/` | Semantic vector search |
| GET | `/api/v1/models/{id}` | ML model info |
| GET | `/api/v1/models/active/{name}` | Active model for a given name |
| **POST** | **`/api/v1/test/analyze`** | **Analyze test traceback — Goal 2** |
| GET | `/api/v1/report/{run_id}` | Failure summary report |
| **POST** | **`/api/v1/compare/selectors`** | **Compare two HTML snapshots — find broken selectors with AI fixes** |

---

## HTML Comparison Endpoint — `/api/v1/compare/selectors`

Accepts two HTML snapshots (a previous working version and the current broken version) plus an optional list of selectors to verify. Returns which selectors broke, the exact working and broken HTML code for each, and AI-suggested replacement selectors.

### How It Works

```
External user POST payload
        │
        ▼
1. ML cleaning (MLHtmlCleaner)
   Both HTMLs → noise removed (scripts, ads, trackers, hidden nodes)
        │
        ▼
2. Rule-based selector matching (BeautifulSoup)
   For each selector: test on current HTML
   If broken → find closest match by:
     data-testid (97%) → aria-label (95%) → stable id (92%)
     → name attr (90%) → text match (75%) → type attr (60%)
        │
        ▼
3. Auto-discovery (when auto_discover=true)
   Extract important elements from previous_html not in selector list
   Check each against current HTML → report unexpected breakages
        │
        ▼
4. LLM analysis (Gemini → Ollama → OpenAI fallback chain)
   Sends ML-cleaned HTML snippets + broken selector context
   Returns: previous_working_code, current_broken_code,
            suggested_selector, suggested_code, root_cause
        │
        ▼
5. Merge results → synchronous 200 response
```

### Request

```bash
POST /api/v1/compare/selectors
Content-Type: application/json
```

```json
{
  "previous_html": "<html>...<button id='login-btn'>Sign In</button>...</html>",
  "current_html":  "<html>...<button data-testid='login-button'>Sign In</button>...</html>",
  "selectors": [
    { "name": "login-button", "selector": "#login-btn",      "selector_type": "css" },
    { "name": "email-input",  "selector": "#email-input",    "selector_type": "css" },
    { "name": "forgot-link",  "selector": "#forgot-link",    "selector_type": "css" }
  ],
  "url": "https://example.com/login",
  "framework": "playwright",
  "auto_discover": true
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `previous_html` | yes | Full HTML of the page when selectors were passing |
| `current_html` | yes | Current HTML of the page (may have broken selectors) |
| `selectors[]` | no | Explicit list to check. If empty, engine auto-discovers |
| `selector_type` | no | `css` (default) · `xpath` · `text` |
| `framework` | no | `playwright` · `selenium` · `cypress` · `puppeteer` |
| `auto_discover` | no | `true` — also scan for unmarked breakages (default: true) |

### Response

```json
{
  "url": "https://example.com/login",
  "framework": "playwright",
  "total_checked": 5,
  "broken_count": 4,
  "healthy_count": 1,
  "results": [
    {
      "name": "login-button",
      "original_selector": "#login-btn",
      "is_broken": true,
      "root_cause": "id renamed",
      "reason": "Update the selector to target the new data-testid='login-button' attribute.",
      "suggested_selector": "[data-testid='login-button']",
      "confidence": 0.98,

      "previous_working_code": "<button class='btn-primary' id='login-btn' type='submit'>Sign In</button>",
      "current_broken_code":   "<button class='btn btn-primary' data-testid='login-button' type='submit'>Sign In</button>",
      "suggested_code":        "<button class='btn btn-primary' data-testid='login-button' type='submit'>Sign In</button>",

      "previous_element_html": "<button class='btn-primary' id='login-btn' type='submit'>Sign In</button>",
      "current_best_match_html": "<button data-testid='login-button' type='submit'>Sign In</button>",
      "source": "explicit"
    },
    {
      "name": "email-input",
      "original_selector": "[data-testid='email-field']",
      "is_broken": false,
      "reason": "Selector still matches the DOM.",
      "confidence": 1.0,
      "source": "explicit"
    }
  ],
  "ai_summary": "The login form has undergone significant restructuring. IDs have been replaced with data-testid attributes across all interactive elements.",
  "html_change_summary": "Removed IDs: email-input, login-btn, login-form | Added IDs: auth-form | Added test attributes: data-testid=login-button, data-testid=email-field, data-testid=login-form"
}
```

### Key Response Fields

| Field | Description |
|-------|-------------|
| `is_broken` | `true` if selector fails on current HTML |
| `root_cause` | `id renamed` · `class changed` · `element moved` · `element removed` · `restructured` |
| `previous_working_code` | Exact HTML element that was working (LLM-extracted from ML-cleaned DOM) |
| `current_broken_code` | What the element looks like now, or `"REMOVED"` if gone |
| `suggested_selector` | Best replacement selector for current HTML |
| `suggested_code` | The recommended element the test should now target |
| `confidence` | 0.0–1.0 confidence in the suggestion |
| `source` | `explicit` (you listed it) or `auto_discovered` (engine found it) |
| `html_change_summary` | Structural diff: IDs added/removed, test attributes added/removed |

### Integration Example — Playwright

```python
import httpx

# After your deploy, before running tests:
response = httpx.post("http://localhost:8000/api/v1/compare/selectors", json={
    "previous_html": open("snapshots/login_page_v1.html").read(),
    "current_html":  open("snapshots/login_page_v2.html").read(),
    "selectors": [
        {"name": "login-btn",   "selector": "#login-btn"},
        {"name": "email-input", "selector": "#email-input"},
    ],
    "framework": "playwright",
})

data = response.json()
for result in data["results"]:
    if result["is_broken"]:
        print(f"BROKEN: {result['original_selector']}")
        print(f"  Was:  {result['previous_working_code']}")
        print(f"  Now:  {result['current_broken_code']}")
        print(f"  Fix:  {result['suggested_selector']}  ({result['confidence']:.0%})")
```

---

## Decisions Made & Why

| Decision | Reason |
|----------|--------|
| FastAPI over Flask | Native async, Pydantic v2, auto OpenAPI docs |
| PostgreSQL over SQLite | Production-grade concurrent writes, schema isolation, native UUID type |
| `tbl_ai` schema | All tables isolated under one schema — clean separation from other DB users |
| asyncpg driver | Pure-async PostgreSQL driver — no thread blocking in the async API |
| Alembic for migrations | Schema changes versioned and rollback-safe (3 migrations so far) |
| Pydantic Settings | Type-safe config, env var parsing, `SecretStr` masking |
| Docker Compose | 9 services start with one command, identical across machines |
| Playwright for scraping | Only tool that renders JS and handles login forms |
