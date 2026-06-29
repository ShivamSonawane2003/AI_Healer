# AI-Healer — Complete Project Guide

**Version:** 1.0.0 | **Stack:** Python · FastAPI · PostgreSQL · Celery · Redis · ChromaDB · LightGBM · XGBoost · Gemini AI  
**Author:** AI-Healer Team | **Last Updated:** 2026-06-16

---

## Table of Contents

1. [What Is AI-Healer?](#1-what-is-ai-healer)
2. [The Problem It Solves](#2-the-problem-it-solves)
3. [How It Works — Big Picture](#3-how-it-works--big-picture)
4. [Project Structure](#4-project-structure)
5. [Technology Stack Explained](#5-technology-stack-explained)
6. [Core Capabilities](#6-core-capabilities)
   - 6.1 [Selector Auto-Healing](#61-selector-auto-healing)
   - 6.2 [Test Failure Analysis](#62-test-failure-analysis)
   - 6.3 [HTML Comparison & Broken Selector Detection](#63-html-comparison--broken-selector-detection)
7. [Every API Endpoint Explained](#7-every-api-endpoint-explained)
8. [ML Models — How They Work](#8-ml-models--how-they-work)
9. [LLM System — How AI Decisions Are Made](#9-llm-system--how-ai-decisions-are-made)
10. [RAG Pipeline — How Context Is Retrieved](#10-rag-pipeline--how-context-is-retrieved)
11. [Background Workers — Celery Jobs](#11-background-workers--celery-jobs)
12. [Database — Tables & Relationships](#12-database--tables--relationships)
13. [Docker Deployment](#13-docker-deployment)
14. [Configuration — Every Setting Explained](#14-configuration--every-setting-explained)
15. [Code Walkthrough — Key Files](#15-code-walkthrough--key-files)
16. [End-to-End Flows](#16-end-to-end-flows)
17. [Common Questions](#17-common-questions)

---

## 1. What Is AI-Healer?

AI-Healer is a backend platform that automatically detects and fixes broken UI selectors in automated test suites.

A **UI selector** is a string like `#login-button` or `button[class="submit"]` that a test uses to find an element on a web page. When a developer changes the web page HTML (renaming a button, restructuring a form), the selector breaks and the test fails — even though the button is still there and working fine.

AI-Healer solves this by:
1. Looking at the old (broken) selector and the new HTML
2. Finding the element the selector was trying to reach
3. Suggesting a stable replacement selector that won't break again

It does this using a combination of rule-based logic, trained ML models, and LLM (AI language model) reasoning.

---

## 2. The Problem It Solves

### Without AI-Healer

```
Developer renames a button ID
  → Test fails next morning
    → QA engineer spends 2-4 hours debugging
      → Finds the selector is outdated
        → Updates the test manually
          → Repeat for every broken selector
```

### With AI-Healer

```
Developer renames a button ID
  → AI-Healer detects the change
    → Suggests a stable replacement selector
      → QA engineer applies the fix in seconds
```

### Why selectors break

Modern web apps use frameworks like React, Angular, Vue. These frameworks often:
- Auto-generate class names like `Button__module--abc123` that change on every build
- Use CSS-in-JS where class names are hash-based
- Rename IDs during refactoring
- Move elements to different DOM positions

The best practice is to use `data-testid` attributes (e.g., `data-testid="login-button"`) which are stable by design. AI-Healer nudges testers toward these stable selectors.

---

## 3. How It Works — Big Picture

```
┌─────────────────────────────────────────────────────────────────┐
│                     YOUR TEST SUITE                             │
│  Playwright / Selenium / Cypress tests with CSS/XPath locators  │
└──────────────────────────┬──────────────────────────────────────┘
                           │  API call when selector breaks
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│              AI-HEALER FASTAPI APPLICATION (port 8000)          │
│                                                                 │
│  ┌─────────────────┐  ┌──────────────────┐  ┌───────────────┐  │
│  │  HTML Cleaning  │  │  Selector Finder │  │  AI Analysis  │  │
│  │  (ML Models)    │→ │  (Rule + ML)     │→ │  (LLM)        │  │
│  └─────────────────┘  └──────────────────┘  └───────────────┘  │
└──────┬────────────────────────────────────────────┬────────────┘
       │                                            │
       ▼                                            ▼
┌─────────────┐                          ┌──────────────────────┐
│ PostgreSQL  │                          │ ChromaDB             │
│ (7 tables)  │                          │ (vector embeddings)  │
└─────────────┘                          └──────────────────────┘
       │
       ▼
┌─────────────┐
│ Celery +    │  ← Background jobs for crawling, analysis, healing
│ Redis       │
└─────────────┘
```

The system has three layers of intelligence that work in order:

| Layer | What it does | Speed | Accuracy |
|-------|-------------|-------|---------|
| **Rule-based** | Pattern matching — finds elements by tag, text, stable attributes | Instant | Medium |
| **ML models** | Trained models predict which selectors are stable and which elements match | Fast (ms) | High |
| **LLM (AI)** | Large language model reasons about DOM structure and suggests stable selectors | Slower (1-3s) | Highest |

---

## 4. Project Structure

```
D:\AI-Healer\
│
├── src/                        ← All Python application code
│   ├── main.py                 ← FastAPI app entry point
│   ├── config.py               ← All settings (env vars)
│   ├── dependencies.py         ← Shared FastAPI dependencies (DB session, etc.)
│   │
│   ├── api/                    ← HTTP API layer
│   │   ├── router.py           ← Master router (all 16 endpoints registered here)
│   │   ├── v1/                 ← One file per feature group
│   │   │   ├── health.py       ← GET /health/
│   │   │   ├── ingest.py       ← POST /ingest/url
│   │   │   ├── heal.py         ← POST /heal/ (async)
│   │   │   ├── heal_sync.py    ← POST /heal/sync (returns immediately)
│   │   │   ├── analyze.py      ← POST /analyze/
│   │   │   ├── test_analyze.py ← POST /test/analyze
│   │   │   ├── compare.py      ← POST /compare/selectors
│   │   │   ├── snapshots.py    ← GET /snapshots/
│   │   │   ├── selectors.py    ← GET /selectors/
│   │   │   ├── jobs.py         ← GET /jobs/
│   │   │   ├── chunks.py       ← GET /chunks/
│   │   │   ├── search.py       ← GET /search/
│   │   │   ├── validate.py     ← POST /validate/
│   │   │   ├── reports.py      ← GET /report/
│   │   │   ├── models.py       ← GET /models/
│   │   │   └── config_api.py   ← GET /config/
│   │   └── schemas/            ← Pydantic request/response models
│   │       ├── heal_sync.py    ← HealSyncRequest, HealSyncResponse
│   │       ├── compare.py      ← CompareRequest, CompareResponse
│   │       └── ...
│   │
│   ├── core/                   ← Business logic
│   │   ├── healing/            ← The healing pipeline
│   │   │   ├── healer.py       ← Main orchestrator (calls rule→ml→llm)
│   │   │   ├── rule_healer.py  ← Rule-based selector candidates
│   │   │   ├── ml_healer.py    ← ML-based selector candidates
│   │   │   ├── llm_healer.py   ← LLM-based selector candidates
│   │   │   ├── candidate_ranker.py ← Ranks all candidates by quality
│   │   │   ├── strategy_selector.py ← Decides which strategies to use
│   │   │   └── patch_generator.py   ← Creates patch records in DB
│   │   ├── processing/         ← HTML processing
│   │   │   ├── normalizer.py   ← ML-powered HTML cleaning
│   │   │   └── html_parser.py  ← BeautifulSoup parsing utilities
│   │   ├── chunking/           ← DOM chunking for RAG
│   │   │   └── hybrid_chunker.py ← Splits DOM into semantic chunks
│   │   ├── ingestion/          ← Page crawling
│   │   │   └── snapshot_manager.py ← Saves crawled pages to DB
│   │   └── selectors/          ← Selector analysis
│   │       ├── detector.py     ← Detects which selectors are broken
│   │       └── analyzer.py     ← Analyzes selector health
│   │
│   ├── ml/                     ← Machine learning
│   │   ├── models/
│   │   │   ├── noise_node_detector.py   ← Detects noise HTML nodes
│   │   │   ├── html_cleaner_scorer.py   ← Scores nodes for keeping
│   │   │   └── dynamic_id_detector.py   ← Detects auto-generated IDs
│   │   ├── features/           ← Feature extraction (35+ features per node)
│   │   ├── ranker.py           ← ML selector ranking
│   │   └── inference.py        ← Model loading and inference
│   │
│   ├── llm/                    ← LLM integration
│   │   ├── gemini.py           ← Google Gemini provider
│   │   ├── ollama.py           ← Local Ollama provider
│   │   ├── openai_provider.py  ← OpenAI provider
│   │   ├── router.py           ← Tries providers in priority order
│   │   └── parser.py           ← Extracts JSON/code from LLM output
│   │
│   ├── rag/                    ← Retrieval-Augmented Generation
│   │   ├── pipeline.py         ← Main RAG orchestrator
│   │   ├── embedder.py         ← Creates vector embeddings
│   │   ├── vector_store.py     ← ChromaDB interface
│   │   └── context_builder.py  ← Builds LLM context from retrieved chunks
│   │
│   ├── services/               ← Service layer (glue between API and core)
│   │   ├── analysis_service.py ← Orchestrates selector analysis
│   │   └── compare_service.py  ← Orchestrates HTML comparison
│   │
│   ├── workers/                ← Celery background workers
│   │   ├── celery_app.py       ← Celery configuration
│   │   ├── ingestion_tasks.py  ← URL crawling tasks
│   │   ├── analysis_tasks.py   ← Selector analysis tasks
│   │   └── healing_tasks.py    ← Selector healing tasks
│   │
│   └── db/                     ← Database layer
│       ├── database.py         ← Async engine + session factory
│       ├── models.py           ← SQLAlchemy ORM models (7 tables)
│       └── repositories/       ← Data access layer (one file per table)
│
├── alembic/                    ← Database migrations
│   └── versions/
│       ├── 001_initial_schema.py     ← Created all 7 tables
│       ├── 002_add_missing_columns.py ← Added missing columns
│       └── 003_varchar_to_uuid.py    ← Converted to native UUID types
│
├── models/                     ← Trained ML model files
│   ├── noise_node_detector.joblib
│   ├── noise_node_detector_meta.json
│   ├── html_cleaner_scorer.joblib
│   ├── html_cleaner_scorer_meta.json
│   ├── dynamic_id_detector.joblib
│   └── dynamic_id_detector_meta.json
│
├── scripts/                    ← Utility scripts
│   ├── retrain_real_data.py    ← Retrains all 3 ML models on real HTML
│   └── test_full_project.py    ← 51-test integration test suite
│
├── docs/                       ← All documentation
│   └── client/                 ← Client-facing documentation
│
├── docker-compose.yml          ← 9 Docker services
├── Dockerfile                  ← API container image
├── .env                        ← Environment variables (not committed)
└── requirements.txt            ← Python dependencies
```

---

## 5. Technology Stack Explained

### Why each technology was chosen

| Technology | Role | Why chosen |
|-----------|------|-----------|
| **Python 3.11** | Application language | Best ecosystem for ML + web APIs |
| **FastAPI** | Web framework | Native async, auto-generates API docs, Pydantic validation built-in |
| **PostgreSQL 16** | Primary database | Production-grade, native UUID, concurrent writes, schema isolation |
| **asyncpg** | DB driver | Pure-async, zero thread blocking in the async API |
| **SQLAlchemy 2.x** | ORM | Type-safe DB queries, async-first, works with Alembic |
| **Alembic** | DB migrations | Version-controlled schema changes, rollback-safe |
| **Celery** | Background jobs | Reliable task queuing, retry logic, 3 separate worker queues |
| **Redis** | Task broker + cache | Fast in-memory store, Celery's preferred broker |
| **ChromaDB** | Vector database | Stores embeddings for semantic search, easy to run locally |
| **LightGBM** | ML models (2 of 3) | Fast gradient boosting, excellent on tabular DOM features |
| **XGBoost** | ML model (1 of 3) | Dynamic ID detection — strong on sparse features |
| **sentence-transformers** | Embeddings | `all-MiniLM-L6-v2` — 384-dim embeddings, fast, accurate |
| **Playwright** | Web scraping | Only tool that renders JS and handles login flows |
| **BeautifulSoup4 + lxml** | HTML parsing | Fast, robust DOM traversal |
| **Gemini 2.5 Flash Lite** | Primary LLM | Fast, cheap, strong reasoning for HTML/selector tasks |
| **Ollama (Qwen2.5)** | Local LLM fallback | Runs on local GPU, zero API cost |
| **OpenAI GPT-4o** | Final LLM fallback | Highest quality when other providers fail |
| **Docker Compose** | Deployment | 9 services start with one command, identical across machines |
| **Structlog** | Logging | Structured JSON logs, request context propagation |

---

## 6. Core Capabilities

### 6.1 Selector Auto-Healing

**What it does:** Given a broken selector (e.g., `#login-btn`) and the current HTML, return a stable replacement (e.g., `[data-testid='login-button']`).

**The healing pipeline has 3 layers:**

#### Layer 1 — Rule-Based Healer
The fastest layer. Applies deterministic rules without any ML or AI:
- If the selector uses a class like `.submit-btn`, try finding a button with similar text ("Sign In", "Submit", "Login")
- If the selector uses an ID, search for the same text content in the new HTML
- Priority: `data-testid` > `aria-label` > `name` attribute > text content > tag+type

**Speed:** < 10ms | **Best for:** Simple renames where the element clearly exists

#### Layer 2 — ML Healer
Uses trained ML models to score candidate selectors:
- Extracts 35 DOM features per element (depth, tag type, has data-testid, sibling count, text words, etc.)
- `StabilityPredictor` scores how likely each candidate is to survive future changes
- `BreakagePredictor` scores how likely each candidate is to break again
- Returns ranked candidates with confidence scores

**Speed:** 50-200ms | **Best for:** Complex DOM structures where rule-based fails

#### Layer 3 — LLM Healer
The most powerful layer. Sends the broken selector + HTML context to an AI language model:
- Explains the original selector's intent (e.g., "This was targeting the login submit button")
- Asks the LLM to find the best stable replacement in the new HTML
- LLM returns a selector + explanation + confidence

**Speed:** 500ms-3s | **Best for:** Ambiguous cases, major restructuring, highest quality suggestions

#### How results are combined
All three layers produce "candidates" — possible replacement selectors. The `CandidateRanker` scores each one:
- Tests if the candidate actually finds an element in the new HTML (binary: yes/no)
- Scores the element's stability (prefers `data-testid` over class names)
- Combines rule-based confidence + ML score + LLM confidence
- Returns the highest-scoring candidate as the final answer

If confidence < 0.75 (the threshold), the patch is saved as "proposed" but flagged for human review.

---

### 6.2 Test Failure Analysis

**What it does:** Given a Python test traceback (the error you see when a test crashes), return a human-readable explanation and code fix suggestions.

**Example input:**
```
Traceback (most recent call last):
  File "tests/test_login.py", line 24, in test_login_flow
    page.click("#login-form button.submit-btn")
playwright._impl._errors.TimeoutError: Timeout 30000ms exceeded.
```

**What the system does:**
1. Parses the traceback to extract: error type, failed line, file, framework
2. Identifies the category: `TimeoutError` = element not found, `AssertionError` = wrong value, etc.
3. Sends to LLM with the test code context
4. LLM returns 3 ranked fix suggestions with code diffs

**Example output:**
```json
{
  "failure_type": "TimeoutError",
  "root_cause": "Selector '#login-form button.submit-btn' not found — ID may have changed",
  "suggestions": [
    {
      "title": "Update the selector",
      "code_diff": "- page.click('#login-form button.submit-btn')\n+ page.click(\"[data-testid='login-submit-btn']\")",
      "confidence": 0.9
    }
  ]
}
```

**Important:** This endpoint never modifies any files. It only returns suggestions.

---

### 6.3 HTML Comparison & Broken Selector Detection

**What it does:** Given two HTML snapshots (previous working + current), tell you exactly which selectors broke, why, and what to change.

**This is the most comprehensive capability.** Use it before running a test suite to catch all broken selectors at once.

**Pipeline:**
```
Step 1: ML HTML Cleaning
  Both HTMLs → run through NoiseNodeDetector + MLHtmlCleaner
  → Removes scripts, ads, hidden nodes, tracker pixels
  → Cleaner HTML = better LLM analysis

Step 2: Rule-Based Selector Checking
  For each explicit selector:
  → Try it against current HTML with BeautifulSoup
  → If it finds nothing → BROKEN
  → If broken, run 6 closest-match strategies to find the replacement

Step 3: Auto-Discovery
  Scan previous_html for important elements not in your selector list
  (interactive elements, elements with data-testid, labeled elements)
  → Check each one in current HTML
  → Report unexpected breakages you didn't know to check

Step 4: LLM Analysis
  Send broken selector context + cleaned HTML snippets to LLM
  → LLM returns: previous_working_code, current_broken_code, suggested_code
  → Root cause: "id renamed" / "class changed" / "element removed" / "restructured"

Step 5: Merge & Return
  Combine rule-based + LLM results
  → Return structured JSON with all results
```

**Closest-match strategies (in priority order):**

| Strategy | Confidence | How it works |
|----------|-----------|-------------|
| `data-testid` match | 97% | Find element with same test ID in new HTML |
| `aria-label` match | 95% | Find element with same accessibility label |
| Stable ID match | 92% | Find element with same non-auto-generated ID |
| `name` attribute | 90% | Match input by name attr (forms) |
| Tag + text match | 75% | Find same tag with same visible text |
| Tag + type match | 60% | Find same `<input type="email">` etc. |

---

## 7. Every API Endpoint Explained

Base URL: `http://localhost:8000/api/v1`  
Interactive docs: `http://localhost:8000/docs`

---

### `GET /health/`
**Purpose:** Check if the API is running.  
**When to use:** Health checks from Docker, load balancer, monitoring.

```bash
curl http://localhost:8000/api/v1/health/
# → {"status": "ok"}
```

---

### `GET /config/`
**Purpose:** See the active configuration. Sensitive values (API keys, passwords) are masked.  
**When to use:** Debugging — verify which LLM provider is active, what model, what thresholds.

```bash
curl http://localhost:8000/api/v1/config/
# → {"llm_provider": "gemini", "heal_confidence_threshold": 0.75, ...}
```

---

### `POST /ingest/url`
**Purpose:** Crawl a web page with Playwright and store the rendered HTML as a snapshot.  
**When to use:** Before analyzing selectors — you need to capture the current page first.  
**Returns:** A `job_id` immediately. The actual crawl happens in the background.

```bash
curl -X POST http://localhost:8000/api/v1/ingest/url \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com/login"}'
# → {"job_id": "abc123...", "status": "pending", "message": "Ingestion job queued"}
```

**What happens in the background:**
1. Celery picks up the job from the `ingestion` queue
2. Playwright launches a headless Chromium browser
3. Browser navigates to the URL and waits for JavaScript to finish
4. Full rendered HTML is captured (including dynamically added elements)
5. HTML is stored in `tbl_ai.snapshots` table
6. HTML is chunked and embedded into ChromaDB for semantic search
7. Job status updated to `success`

---

### `POST /ingest/repo`
**Purpose:** Ingest a local code repository (scan test files for selectors).  
**When to use:** If you want AI-Healer to track selectors from your test files directly.

```bash
curl -X POST http://localhost:8000/api/v1/ingest/repo \
  -H "Content-Type: application/json" \
  -d '{"repo_path": "/path/to/tests"}'
```

---

### `GET /jobs/`
**Purpose:** List all background jobs and their status.

```bash
curl http://localhost:8000/api/v1/jobs/
# → [{"id": "abc123", "job_type": "ingest_url", "status": "success", ...}, ...]
```

**Status values:** `pending` → `processing` → `success` or `failed`

---

### `GET /jobs/{job_id}`
**Purpose:** Check the status of one specific job.  
**When to use:** Poll this after calling `/ingest/url` to know when the snapshot is ready.

```bash
curl http://localhost:8000/api/v1/jobs/abc123
# → {"status": "success", "result_json": {"snapshot_id": "xyz789", "chunk_count": 14}}
```

---

### `GET /snapshots/`
**Purpose:** List all stored DOM snapshots.

```bash
curl http://localhost:8000/api/v1/snapshots/
# → [{"id": "xyz789", "url": "https://example.com/login", "dom_hash": "abc...", ...}]
```

The `dom_hash` (SHA-256) lets you detect when a page changes — if you re-crawl and the hash is the same, nothing changed.

---

### `GET /snapshots/{snapshot_id}`
**Purpose:** Get details of one snapshot.

---

### `GET /selectors/`
**Purpose:** List all tracked selectors with health status.

```bash
curl http://localhost:8000/api/v1/selectors/
# → [{"name": "Login Button", "original_selector": "#login-btn", "status": "broken", ...}]
```

---

### `POST /analyze/`
**Purpose:** Analyze a snapshot — check all registered selectors against the captured HTML, find which are broken.  
**Returns:** A `job_id`. The analysis runs in the background.

```bash
curl -X POST http://localhost:8000/api/v1/analyze/ \
  -H "Content-Type: application/json" \
  -d '{"snapshot_id": "xyz789"}'
# → {"job_id": "def456", "status": "pending"}
```

---

### `POST /heal/sync` ⭐ Primary Healing Endpoint
**Purpose:** Heal a broken selector and return the fixed selector immediately.  
**When to use:** Inside your test code when a selector fails. Call this and get the fix right away.

```bash
curl -X POST http://localhost:8000/api/v1/heal/sync \
  -H "Content-Type: application/json" \
  -d '{
    "html": "<html>...(current page HTML)...</html>",
    "url": "https://example.com/login",
    "selectors": [
      {"selector": "#login-btn", "selector_type": "css", "framework": "playwright"}
    ]
  }'
```

```json
{
  "results": [{
    "original_selector": "#login-btn",
    "new_selector": "[data-testid='login-button']",
    "confidence": 0.97,
    "strategy": "llm",
    "was_healed": true,
    "reasoning": "Found login button via stable data-testid attribute"
  }]
}
```

**Response time:** 200ms – 3 seconds depending on strategy used.

---

### `POST /heal/`
**Purpose:** Async version — dispatches healing as a background job, returns `job_id`.  
**When to use:** When you want to heal many selectors at once without waiting.

---

### `GET /selectors/{id}/patches`
**Purpose:** See all proposed fixes for a specific selector.

```bash
curl http://localhost:8000/api/v1/selectors/b1c2d3/patches
# → [{"old_value": "#login-btn", "new_value": "[data-testid='login-button']", "confidence": 0.97, "status": "proposed"}]
```

---

### `POST /validate/`
**Purpose:** Apply a proposed patch to your actual test file on disk.  
**This is the only endpoint that modifies files.** All other endpoints are read-only suggestions.

```bash
curl -X POST http://localhost:8000/api/v1/validate/ \
  -H "Content-Type: application/json" \
  -d '{"patch_id": "p123", "file_path": "/app/tests/test_login.py"}'
# → {"status": "validated", "diff": "--- original\n+++ patched\n..."}
```

---

### `GET /search/`
**Purpose:** Semantic vector search across all stored DOM chunks.  
**When to use:** Find which pages contain a specific element by description.

```bash
curl "http://localhost:8000/api/v1/search/?q=login+submit+button&limit=5"
# → {"results": [{"url": "https://example.com/login", "similarity": 0.92, ...}]}
```

**How it works:**
1. Your query text is converted to a 384-dimensional vector (using `all-MiniLM-L6-v2`)
2. ChromaDB finds the stored DOM chunks with the most similar vectors
3. Returns the top matches with similarity scores

---

### `POST /test/analyze` ⭐ Test Failure Analysis
**Purpose:** Analyze a Python test traceback and get plain-English explanation + code fixes.

```bash
curl -X POST http://localhost:8000/api/v1/test/analyze \
  -H "Content-Type: application/json" \
  -d '{
    "traceback": "TimeoutError at tests/test_login.py:24...",
    "test_code": "def test_login(page):\n  page.click('#login-btn')",
    "framework": "playwright"
  }'
```

```json
{
  "failure_type": "TimeoutError",
  "root_cause_analysis": "Selector '#login-btn' timed out — element not found in DOM",
  "suggestions": [
    {"title": "Update selector", "code_diff": "- '#login-btn'\n+ \"[data-testid='login-button']\"", "confidence": 0.9}
  ]
}
```

---

### `POST /compare/selectors` ⭐ HTML Comparison
**Purpose:** Compare two HTML snapshots to find all broken selectors with AI explanations.  
**When to use:** Before running a test suite after a deployment — catch all broken selectors at once.

```bash
curl -X POST http://localhost:8000/api/v1/compare/selectors \
  -H "Content-Type: application/json" \
  -d '{
    "previous_html": "<html>...(baseline HTML)...</html>",
    "current_html":  "<html>...(current HTML)...</html>",
    "selectors": [
      {"name": "login-btn", "selector": "#login-btn"}
    ],
    "framework": "playwright",
    "auto_discover": true
  }'
```

```json
{
  "total_checked": 5,
  "broken_count": 3,
  "results": [{
    "name": "login-btn",
    "is_broken": true,
    "root_cause": "id renamed",
    "suggested_selector": "[data-testid='login-button']",
    "confidence": 0.97,
    "previous_working_code": "<button id='login-btn'>Sign In</button>",
    "current_broken_code": "<button data-testid='login-button'>Sign In</button>",
    "suggested_code": "<button data-testid='login-button'>Sign In</button>"
  }],
  "ai_summary": "Login form restructured — IDs replaced with data-testid attributes",
  "html_change_summary": "Removed IDs: login-btn | Added test attributes: data-testid=login-button"
}
```

---

### `GET /report/{run_id}`
**Purpose:** Get an aggregated health report for a test run.

---

### `GET /models/{id}` and `GET /models/active/{name}`
**Purpose:** Check which ML models are registered and which version is active.

---

### `GET /chunks/snapshot/{id}` and `GET /chunks/{id}`
**Purpose:** View the DOM chunks created from a snapshot (used for debugging RAG).

---

## 8. ML Models — How They Work

There are 3 trained ML models stored in the `models/` directory.

### What a "node" is

When HTML is parsed, each HTML tag (`<div>`, `<button>`, `<input>`, etc.) is a "node". The ML models analyze each node individually.

```html
<form id="login-form">          ← node 1
  <input type="email" .../>     ← node 2
  <button data-testid="...">   ← node 3
    Sign In                     ← text node
  </button>
</form>
```

### Feature Extraction (35 features per node)

Before any ML model sees a node, 35 numbers are calculated:

```
DOM Structure features (8):
  - depth_in_dom          How deep in the tree (root=0, nested=5+)
  - sibling_count         How many siblings this node has
  - child_count           How many children
  - is_leaf_node          No children (1/0)
  - parent_tag            Tag of the parent
  - tag_rank              Importance rank of the tag type
  - dom_size_ratio        This node's size vs total document
  - nesting_level         Closeness to visible content

Text features (7):
  - text_length           Character count of visible text
  - word_count            Word count
  - has_text              Any text at all (1/0)
  - text_density          Text chars / node chars ratio
  - is_all_caps           Like a header/button label
  - digit_ratio           Proportion of digits in text
  - has_special_chars     Contains $, %, #, etc.

Attribute features (10):
  - has_data_testid       Has data-testid attribute (very stable)
  - has_aria_label        Has aria-label
  - has_role              Has ARIA role
  - has_name              Has name attribute
  - has_for               Has 'for' attribute (label linking)
  - id_length             Length of ID value
  - class_count           Number of CSS classes
  - has_type              Has type attribute (input types)
  - attr_count            Total attribute count
  - has_placeholder       Has placeholder text

Selector-type features (10):
  - is_input_tag          <input>
  - is_button_tag         <button>
  - is_form_tag           <form>
  - is_link_tag           <a>
  - is_select_tag         <select>
  - is_label_tag          <label>
  - is_nav_tag            <nav>
  - is_heading_tag        <h1>-<h6>
  - is_interactive        Any interactive element
  - is_semantic           Semantic HTML5 tag
```

### Model 1 — `NoiseNodeDetector`

**Task:** Classify each HTML node as NOISE (0) or SIGNAL (1).

**Noise examples:** `<script>` tags, Google Analytics, ad pixels, cookie banners, hidden `display:none` elements, decorative SVGs, `<noscript>` fallbacks.

**Signal examples:** Form inputs, buttons, navigation links, headings, any element with `data-testid` or `aria-label`.

**Algorithm:** LightGBM (gradient boosting)  
**Training data:** Real HTML from 9 public domains + 40% synthetic mix  
**Test accuracy:** 98.4%  
**Used by:** `Normalizer.normalize_with_ml()` — first pass of HTML cleaning

### Model 2 — `HtmlCleanerScorer`

**Task:** Classify each node as KEEP (1) or REMOVE (0) for selector analysis purposes.

This is subtler than NoiseNodeDetector. A node might not be "noise" (it's real content) but also not relevant to UI testing. For example, a `<p>` paragraph with pure marketing text — not noise, but not something a test would ever target.

**Keep examples:** `<input>`, `<button>`, `<form>`, `<a>` links, elements with `data-testid`, `<label>` elements, navigation items.

**Remove examples:** Pure text paragraphs, decorative divs, wrappers with no attributes, spacer elements.

**Algorithm:** LightGBM  
**Test accuracy:** 99.2%  
**Used by:** `MLHtmlCleaner.clean()` — second pass of HTML cleaning

### Model 3 — `DynamicIdDetector`

**Task:** Classify an element's ID as DYNAMIC (1, auto-generated) or STABLE (0, hand-written).

**Dynamic ID examples:**
- `abc123ef` — hex hash
- `Button__module--3kL9x` — CSS module hash
- `react-select-5-option-2` — framework-generated
- `id="1234567890"` — number-only

**Stable ID examples:**
- `login-button` — kebab-case, human-written
- `main_nav` — snake_case, human-written
- `email-input` — descriptive, stable

**Why this matters:** If an element has a dynamic ID, AI-Healer will NOT suggest that ID as a replacement selector — it will change on the next build.

**Algorithm:** XGBoost (40 features — 35 base + 5 ID-specific)  
**Test accuracy:** 97.5%  
**Used by:** The compare service and healing pipeline to filter out unstable selectors

### Training the Models

All models are trained by running:
```bash
D:/AI-Healer/.venv/Scripts/python.exe scripts/retrain_real_data.py
```

The script:
1. Downloads HTML from 21 real public web pages (GitHub, Wikipedia, MDN, etc.)
2. Labels each DOM node using multi-signal heuristics
3. Mixes 60% real data + 40% synthetic data (for rare pattern coverage)
4. Trains with Group-K-Fold cross-validation (prevents data leakage by domain)
5. Saves 3 `.joblib` files + 3 `_meta.json` files to `models/`

---

## 9. LLM System — How AI Decisions Are Made

### The LLM Router

The system uses three LLM providers in a fallback chain:

```
Request comes in
    │
    ▼
Try Provider 1: Ollama (local Qwen2.5-Coder)
    │ If fails or unavailable ↓
    ▼
Try Provider 2: Gemini 2.5 Flash Lite
    │ If fails ↓
    ▼
Try Provider 3: OpenAI GPT-4o
    │ If all fail ↓
    ▼
Return rule-based result only
```

**Why this order?**
- Ollama is free and runs locally (on your GPU) — try it first
- Gemini Flash Lite is very fast and cheap — good fallback
- OpenAI GPT-4o is most accurate but expensive — last resort

### What the LLM receives for healing

When a selector like `#login-btn` is broken, the LLM receives a prompt like:

```
You are an expert in HTML DOM and UI test selectors.

BROKEN SELECTOR: #login-btn (CSS)
TARGET: Login submit button

PREVIOUS HTML (cleaned):
<form id="login-form">
  <input type="email" placeholder="Email"/>
  <button id="login-btn" type="submit">Sign In</button>
</form>

CURRENT HTML (cleaned):
<form id="auth-form">
  <input data-testid="email-field" type="email"/>
  <button data-testid="login-button" type="submit">Sign In</button>
</form>

The selector #login-btn no longer finds any element. Analyze the HTML change
and suggest the most stable replacement selector.

Return JSON:
{
  "suggested_selector": "...",
  "confidence": 0.0-1.0,
  "root_cause": "...",
  "explanation": "..."
}
```

### What the LLM receives for test failure analysis

```
You are a senior QA engineer and Python expert.

TEST FRAMEWORK: playwright
ERROR TYPE: TimeoutError
FAILED LINE: page.click("#login-form button.submit-btn")
FILE: tests/test_login.py:24

FULL TRACEBACK:
...

TEST CODE:
def test_login_flow(page):
    page.goto("https://app.example.com/login")
    page.click("#login-form button.submit-btn")
    assert page.url == "https://app.example.com/dashboard"

Analyze this test failure. Return 3 ranked fix suggestions with code diffs.
```

### Parsing LLM Output

LLMs don't always return perfectly formatted JSON. The `LLMParser` class handles this:

```python
# It handles three formats:
# 1. ```json { ... } ```  (markdown code block)
# 2. { ... }             (raw JSON)
# 3. Mixed text with JSON embedded somewhere

class LLMParser:
    @staticmethod
    def extract_json(text: str) -> dict:
        # Try markdown block first
        match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
        if match:
            return json.loads(match.group(1))
        # Fall back to finding first { and last }
        start = text.find("{")
        end = text.rfind("}")
        return json.loads(text[start:end+1])
```

### Gemini Temperature Fix

Gemini's API requires `temperature` to be in a `GenerationConfig` object, not as a plain kwarg:

```python
# Wrong (throws error):
response = await model.generate_content_async(prompt, temperature=0.7)

# Correct:
generation_config = genai.GenerationConfig(temperature=0.7)
response = await model.generate_content_async(prompt, generation_config=generation_config)
```

---

## 10. RAG Pipeline — How Context Is Retrieved

**RAG = Retrieval-Augmented Generation**

Instead of sending an entire web page's HTML to the LLM (which could be 500KB+), the system:
1. Splits the page into small chunks (max 512 tokens each)
2. Converts each chunk to a vector embedding (384 numbers)
3. Stores embeddings in ChromaDB
4. At query time, finds the most relevant chunks
5. Sends only those chunks to the LLM

### Chunking

The `HybridChunker` splits a DOM into semantic chunks:
- Respects DOM boundaries (doesn't split a form in half)
- Aims for 512 tokens per chunk with 64-token overlap
- Identifies chunk type: `form`, `nav`, `section`, `table`, etc.

```
Full login page HTML (30KB)
  ↓
HybridChunker
  ↓
Chunk 1: Header nav (200 tokens)
Chunk 2: Login form with inputs and button (350 tokens)
Chunk 3: Footer links (150 tokens)
Chunk 4: Error message templates (100 tokens)
```

### Embedding

Each chunk's text content is converted to a 384-dimensional vector using `all-MiniLM-L6-v2`:

```python
from sentence_transformers import SentenceTransformer

model = SentenceTransformer("all-MiniLM-L6-v2")
vector = model.encode("login submit button form")
# → [0.023, -0.41, 0.87, ...] (384 numbers)
```

Similar text → similar vectors → can be searched by similarity.

### Vector Storage (ChromaDB)

ChromaDB stores `(chunk_id, vector, metadata)` tuples. When querying:

```python
# Query: find chunks most similar to "login button"
query_vector = embed("login button")
results = chroma_collection.query(
    query_embeddings=[query_vector],
    n_results=5
)
# Returns the 5 chunks whose vectors are closest to the query vector
```

### Semantic Cache

Repeated queries are cached in Redis to avoid re-embedding the same text. Cache TTL: 1 hour.

---

## 11. Background Workers — Celery Jobs

Some operations take too long to do inside an HTTP request (crawling a page can take 10-30 seconds). These run as background jobs using Celery.

### How it works

```
1. API receives request → creates Job record in DB → returns job_id immediately
2. API sends task message to Redis queue
3. Celery worker picks up the task
4. Worker executes the task (could take seconds or minutes)
5. Worker updates Job record with result or error
6. Client polls GET /jobs/{job_id} to check status
```

### Three Worker Queues

Each queue has its own dedicated worker container:

| Queue | Worker Container | Tasks |
|-------|-----------------|-------|
| `ingestion` | `worker-ingestion` | Crawl URLs, process repos, create snapshots |
| `analysis` | `worker-analysis` | Check selectors against snapshots |
| `healing` | `worker-healing` | Run the healing pipeline |

**Why separate queues?** Isolation — a slow ingestion job doesn't block a healing request.

### Celery Beat (Scheduler)

The `beat` container runs scheduled tasks:
- Periodic re-crawl of registered URLs to detect HTML changes
- Automatic analysis runs after re-crawls

### Task Configuration

```python
app.conf.update(
    task_acks_late=True,           # Don't mark task done until worker finishes
    worker_prefetch_multiplier=1,  # One task at a time per worker
    task_track_started=True,       # Know when a task actually starts
)
```

`task_acks_late=True` is important: if a worker crashes mid-task, the task gets re-queued instead of being lost.

### Flower Dashboard

View all worker status and task history at `http://localhost:5555`

---

## 12. Database — Tables & Relationships

See [database_schema.md](./database_schema.md) for full column-by-column reference.

### Quick overview

```
snapshots          → One row per crawled page
selectors          → One row per tracked CSS/XPath selector
selector_states    → One row per (selector × snapshot) — health history
chunks             → One row per DOM chunk (for RAG)
jobs               → One row per background task
patches            → One row per generated fix proposal
model_registry     → One row per trained ML model version
```

### Key relationships

- A `snapshot` has many `chunks` (cascade delete)
- A `snapshot` has many `selector_states` (cascade delete)
- A `selector` has many `selector_states` (one per snapshot analyzed)
- A `selector` has many `patches` (one per healing attempt)
- A `patch` belongs to a `job` (the heal job that created it)

### Schema isolation

All tables are in the `tbl_ai` schema, not the default `public` schema. This means if you share a PostgreSQL database with other services, there's zero table name collision.

---

## 13. Docker Deployment

### All 9 services

```yaml
db               → PostgreSQL 16 (port 5432)
pgadmin          → Database UI (port 5050)
redis            → Task queue + cache (port 6379)
api              → FastAPI app (port 8000)
worker-ingestion → Celery crawling worker
worker-analysis  → Celery analysis worker
worker-healing   → Celery healing worker
beat             → Celery scheduler
flower           → Worker dashboard (port 5555)
```

### Start everything

```bash
docker compose up -d
```

### Check everything is running

```bash
docker compose ps
```

All services should show `Up`. `db` and `redis` should show `(healthy)`.

### Useful commands

```bash
# View API logs in real time
docker logs ai-healer-api-1 -f

# View a worker's logs
docker logs ai-healer-worker-healing-1 -f

# Run database migrations
docker exec ai-healer-api-1 alembic upgrade head

# Copy retrained ML models into the container
docker cp models/noise_node_detector.joblib ai-healer-api-1:/app/models/
docker cp models/html_cleaner_scorer.joblib ai-healer-api-1:/app/models/
docker cp models/dynamic_id_detector.joblib ai-healer-api-1:/app/models/

# Restart a single service
docker compose restart api

# Rebuild the API image after code changes
docker compose up -d --build api
```

### Named Volumes

Docker uses named volumes for persistent storage:

| Volume | Contents |
|--------|---------|
| `postgres_data` | All database data |
| `redis_data` | Redis persistence |
| `ai_healer_data` | ChromaDB embeddings, snapshots |
| `ai_healer_models` | ML model files |
| `pgadmin_data` | pgAdmin configuration |

**Important:** The `ai_healer_models` volume takes precedence over the bind mount. After retraining ML models locally, you must copy them into the container with `docker cp` — simply having them in the `models/` folder is not enough.

---

## 14. Configuration — Every Setting Explained

All settings live in `.env` and map to `src/config.py`.

```env
# ── App ──────────────────────────────────────────────────────
APP_NAME=AI-Healer
APP_VERSION=0.1.0
DEBUG=false                          # true = verbose logging, reload on change

# ── Database ─────────────────────────────────────────────────
DATABASE_URL=postgresql+asyncpg://ai_healer:ai_healer_pass@db:5432/ai_healer
# Format: driver://user:password@host:port/database
# asyncpg = async PostgreSQL driver (required for FastAPI async)
# "db" = Docker service name (resolves to container's IP automatically)

# ── Redis ────────────────────────────────────────────────────
REDIS_URL=redis://redis:6379/0         # DB 0 = general cache
CELERY_BROKER_URL=redis://redis:6379/1 # DB 1 = Celery task queue
CELERY_RESULT_BACKEND=redis://redis:6379/2 # DB 2 = task results

# ── LLM ──────────────────────────────────────────────────────
LLM_PROVIDER=local                    # Which provider to try first
LLM_PROVIDER_PRIORITY=["local","gemini","openai"]  # Fallback order
GEMINI_API_KEY=your_key_here          # From console.cloud.google.com
GEMINI_MODEL=gemini-2.5-flash-lite    # Fast + cheap
OPENAI_API_KEY=your_key_here          # From platform.openai.com
OPENAI_MODEL=gpt-4o
OLLAMA_MODEL=qwen2.5-coder:3b         # Must be pulled: ollama pull qwen2.5-coder:3b

# ── ML Models ────────────────────────────────────────────────
ML_MODELS_DIR=./models                # Where .joblib files are stored
EMBEDDING_MODEL=all-MiniLM-L6-v2      # Sentence transformer model
EMBEDDING_DIMENSION=384               # Vector size (must match model)

# ── Healing Thresholds ───────────────────────────────────────
HEAL_CONFIDENCE_THRESHOLD=0.75        # Below this = "proposed", not auto-applied
MAX_HEAL_CANDIDATES=10                # Max candidates generated per selector

# ── Chunking ─────────────────────────────────────────────────
MAX_CHUNK_TOKENS=512                  # Max tokens per DOM chunk
CHUNK_OVERLAP_TOKENS=64               # Overlap between chunks
MAX_RAG_CONTEXT_TOKENS=3072           # Max tokens sent to LLM as context

# ── Scraping ─────────────────────────────────────────────────
PLAYWRIGHT_TIMEOUT_MS=30000           # How long to wait for page load (30s)
```

---

## 15. Code Walkthrough — Key Files

### `src/main.py` — Application Entry Point

```python
# Creates the FastAPI app
app = create_app()

# The 'lifespan' function runs on startup/shutdown:
@asynccontextmanager
async def lifespan(app):
    # STARTUP: Create DB tables if they don't exist
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    # SHUTDOWN: cleanup

# Middleware logs every request with timing:
@app.middleware("http")
async def request_logging_middleware(request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    duration = time.perf_counter() - start
    logger.info("request_completed", status=response.status_code, ms=duration*1000)
    return response
```

### `src/config.py` — Settings

```python
class Settings(BaseSettings):
    # Reads from environment variables and .env file
    # SecretStr = never printed in logs or API responses
    GEMINI_API_KEY: Optional[SecretStr] = None
    
    # Derived properties (computed from other settings)
    @property
    def models_path(self) -> Path:
        return Path(self.ML_MODELS_DIR)
```

The `get_settings()` function returns a singleton — settings are loaded once and reused.

### `src/api/router.py` — Route Registration

```python
# All 16 routers registered in one place
api_router.include_router(heal_sync_router, prefix="/heal", tags=["healing"])
api_router.include_router(compare_router,   prefix="/compare", tags=["compare"])
# etc.
```

### `src/core/healing/healer.py` — Main Healing Orchestrator

```python
class HealerOrchestrator:
    async def heal_selector(self, old_selector, broken_html, new_html):
        # 1. Choose strategies based on selector complexity
        strategies = self.strategy_selector.determine_strategy(old_selector, {})
        
        candidates = []
        
        # 2. Run each strategy
        if "rule" in strategies:
            candidates.extend(self.rule_healer.generate_candidates(old_selector))
        if "ml" in strategies:
            candidates.extend(self.ml_healer.generate_candidates(old_selector))
        if "llm" in strategies:
            candidates.extend(await self.llm_healer.generate_candidates_async(...))
        
        # 3. Rank all candidates → pick best
        ranked = self.ranker.rank(candidates, new_html)
        best = ranked[0]
        
        # 4. Save patch to DB
        patch = await self.patch_gen.create_patch(selector_id, job_id, old_selector, best)
        
        return {"new_selector": best["new_selector"], "confidence": best["final_score"]}
```

### `src/services/compare_service.py` — HTML Comparison

```python
async def compare_and_find_broken(previous_html, current_html, selectors, ...):
    # Use raw HTML for selector testing (normalization strips IDs)
    # Use ML-cleaned HTML for LLM context (reduces noise tokens)
    curr_html_for_llm = _normalize(current_html)   # ML cleaning
    prev_soup = BeautifulSoup(previous_html, "lxml") # raw for selector matching
    curr_soup = BeautifulSoup(current_html, "lxml")
    
    # Check each explicit selector
    for sel in selectors:
        result = _check_selector(sel, prev_soup, curr_soup)
        results.append(result)
    
    # Auto-discover elements not in the list
    if auto_discover:
        discovered = _auto_discover(prev_soup, curr_soup, ...)
        results.extend(discovered)
    
    # Send broken ones to LLM for root cause + code context
    broken = [r for r in results if r["is_broken"]]
    if broken:
        await _llm_analyze(broken, prev_html_for_llm, curr_html_for_llm, ...)
    
    return {"results": results, "ai_summary": ..., "html_change_summary": ...}
```

### `src/core/processing/normalizer.py` — HTML Cleaning

```python
class Normalizer:
    def normalize(self, html):
        # Tier 1: Fast rule-based cleaning
        html = self.comment_regex.sub("", html)    # Remove <!-- comments -->
        html = self.multi_space_regex.sub(" ", html) # Compress whitespace
        return html
    
    def normalize_with_ml(self, html):
        # Tier 2: ML-powered cleaning (loads models if available)
        html = self.normalize(html)  # Rule-based first
        # Then run NoiseNodeDetector to remove noise nodes
        # Then run HtmlCleanerScorer to keep only selector-relevant nodes
        return html
```

### `src/workers/celery_app.py` — Background Jobs

```python
app = Celery("ai_healer",
    broker=settings.CELERY_BROKER_URL,   # Redis - where tasks are sent
    backend=settings.CELERY_RESULT_BACKEND,  # Redis - where results are stored
    include=["src.workers.ingestion_tasks", ...]  # Which task modules to load
)

# Route each task type to its dedicated queue
app.conf.task_routes = {
    "src.workers.ingestion_tasks.*": {"queue": "ingestion"},
    "src.workers.healing_tasks.*":   {"queue": "healing"},
}
```

---

## 16. End-to-End Flows

### Flow 1 — Crawl a page and heal a broken selector

```
1. POST /ingest/url {"url": "https://app.com/login"}
   → Returns job_id = "abc123"

2. GET /jobs/abc123 (poll until status = "success")
   → Returns snapshot_id = "xyz789"

3. POST /heal/sync {
     "html": "<html>...(current page HTML)...",
     "selectors": [{"selector": "#login-btn"}]
   }
   → Returns new_selector = "[data-testid='login-button']" (confidence: 0.97)

4. Update your test:
   - page.click("#login-btn")
   + page.click("[data-testid='login-button']")
```

### Flow 2 — Pre-deployment broken selector check

```
1. Before deploying new frontend code, save HTML snapshots:
   - baseline.html = current production page
   - new.html = page from staging/dev build

2. POST /compare/selectors {
     "previous_html": baseline.html,
     "current_html": new.html,
     "selectors": [...all your test selectors...],
     "auto_discover": true
   }
   → Returns: 3 broken, 12 healthy + AI explanations + suggested fixes

3. Fix the broken selectors BEFORE the deployment causes test failures
```

### Flow 3 — Test fails in CI, analyze it

```
1. Test fails in GitHub Actions with a Playwright TimeoutError

2. POST /test/analyze {
     "traceback": "...(copy-paste from CI output)...",
     "test_code": "...(the test function)...",
     "framework": "playwright"
   }
   → Returns: root cause + 3 ranked fix suggestions with code diffs

3. Apply the fix, push, CI passes
```

---

## 17. Common Questions

**Q: Why not just use `data-testid` everywhere from the start?**  
A: You should! But existing test suites often have thousands of tests written before `data-testid` was adopted. AI-Healer handles the migration period and nudges toward `data-testid` in its suggestions.

**Q: Does AI-Healer modify my test files automatically?**  
A: No. All suggestions are proposals. Only `POST /validate/` with a specific `patch_id` modifies a file — and only when you explicitly call it.

**Q: What if the LLM gives a wrong suggestion?**  
A: Every suggestion has a `confidence` score. Below 0.75, it's flagged as uncertain. The rule-based engine validates that suggested selectors actually find elements in the current HTML before returning them.

**Q: Why does `/heal/sync` sometimes take 2-3 seconds?**  
A: The LLM call (Gemini or Ollama) is the bottleneck. Rule-based + ML is under 200ms. If Ollama isn't running locally, it falls back to Gemini over the internet.

**Q: Can I use this without a GPU?**  
A: Yes. Ollama is optional — set `LLM_PROVIDER=gemini` and provide a `GEMINI_API_KEY`. The ML models (LightGBM, XGBoost) run on CPU fine.

**Q: Why three separate Celery queues?**  
A: Isolation. If someone kicks off a slow ingestion job (crawling 50 pages), it won't block healing requests. Each queue has its own worker(s).

**Q: How do I retrain the ML models?**  
A: `D:/AI-Healer/.venv/Scripts/python.exe scripts/retrain_real_data.py` — takes about 5-10 minutes, downloads real HTML, trains all 3 models, saves to `models/`. Then copy into the Docker container with `docker cp`.

**Q: What is ChromaDB for?**  
A: Vector search. When you call `GET /search/?q=login+button`, it doesn't do a text search — it converts your query to a 384-dimensional vector and finds the stored DOM chunks with the most similar vectors. This is semantic search: "sign in form" matches "login button" even without exact word overlap.

**Q: What's the difference between `/heal/sync` and `/heal/`?**  
A: `/heal/sync` runs everything inline and returns the result in the same HTTP response (good for test code that needs the answer now). `/heal/` dispatches to Celery and returns a `job_id` (good for healing many selectors in bulk).

---

## Quick Start Cheat Sheet

```bash
# Start everything
docker compose up -d

# Check health
curl http://localhost:8000/api/v1/health/

# View API docs (interactive)
# http://localhost:8000/docs

# View database
# http://localhost:5050  (admin@aihealer.com / admin123)

# View worker dashboard
# http://localhost:5555

# Heal a broken selector
curl -X POST http://localhost:8000/api/v1/heal/sync \
  -H "Content-Type: application/json" \
  -d '{
    "html": "...(page HTML)...",
    "selectors": [{"selector": "#your-broken-selector", "selector_type": "css"}]
  }'

# Compare two HTML snapshots
curl -X POST http://localhost:8000/api/v1/compare/selectors \
  -H "Content-Type: application/json" \
  -d '{
    "previous_html": "...(baseline HTML)...",
    "current_html": "...(current HTML)...",
    "selectors": [{"name": "btn", "selector": "#login-btn"}]
  }'

# Analyze a test failure
curl -X POST http://localhost:8000/api/v1/test/analyze \
  -H "Content-Type: application/json" \
  -d '{
    "traceback": "...(paste from terminal)...",
    "framework": "playwright"
  }'
```
