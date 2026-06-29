# AI-Healer — Self-Healing UI Infrastructure Platform

> **Core Mission:** Ingest the latest page HTML → Detect broken DOM selectors → Heal them with a multi-strategy AI engine → Optionally write stable replacements back into your test scripts — all automatically.

AI-Healer solves the most painful problem in end-to-end (E2E) testing: **brittle DOM selectors**. When a web application is updated and UI elements shift, automation scripts (Playwright, Selenium, Cypress, etc.) silently break. AI-Healer detects these breakages autonomously, repairs them using rule-based + ML + LLM strategies, and can rewrite the selector strings directly in your test files.

---

## Table of Contents

1. [Architecture](#architecture)
2. [The Healing Pipeline](#the-healing-pipeline)
3. [Data Storage — Where Everything Lives](#data-storage--where-everything-lives)
4. [3-Agent AI Pipeline](#3-agent-ai-pipeline)
5. [Compare HTML Endpoints](#compare-html-endpoints)
6. [Framework Support](#framework-support)
7. [API Reference](#api-reference)
8. [Authentication](#authentication)
9. [Project Structure](#project-structure)
10. [Configuration](#configuration)
11. [Getting Started](#getting-started)
12. [Running the Stack (Docker)](#running-the-stack-docker)
13. [Running the Stack (Local)](#running-the-stack-local)
14. [Logging](#logging)
15. [Testing & Validation](#testing--validation)
16. [Tech Stack](#tech-stack)

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                              AI-HEALER SYSTEM                                │
│                                                                              │
│  ┌──────────────┐   ┌──────────────────┐   ┌────────────────────────────┐   │
│  │  Test Script │   │   Web Browser    │   │  External Caller           │   │
│  │ (Playwright/ │   │  (Playwright     │   │  CI/CD, other developer,   │   │
│  │  Selenium /  │   │   Chromium)      │   │  QA tool, script           │   │
│  │  Cypress …)  │   │                  │   └────────────┬───────────────┘   │
│  └──────┬───────┘   └────────┬─────────┘                │                   │
│         │ POST /heal/sync    │ HTML                      │ POST /compare/html│
│         │                   ▼                            │ {prev, curr HTML} │
│         │         ┌──────────────────────────────────────┴───────────────┐  │
│         └────────►│               FastAPI Backend  :8000                  │  │
│                   │  /ingest  /analyze  /heal  /heal/sync                 │  │
│                   │  /compare/selectors  /compare/html  /compare/html/upload│ │
│                   └───────────────────┬───────────────────────────────────┘  │
│                                       │                                       │
│              ┌────────────────────────┼─────────────────────┐                │
│              ▼                        ▼                      ▼                │
│  ┌──────────────────┐   ┌──────────────────────┐   ┌──────────────────────┐  │
│  │  Core Processing │   │   3-Agent AI Pipeline│   │  ML Healing Engine   │  │
│  │  ──────────────  │   │  ──────────────────  │   │  ──────────────────  │  │
│  │  Normalizer      │   │  InvestigatorAgent   │   │  RuleHealer          │  │
│  │  HybridChunker   │   │  HealerAgent         │   │  MLHealer (XGBoost)  │  │
│  │  SelectorMatcher │   │  ValidatorAgent      │   │  LLMHealer           │  │
│  │  DOMDiff         │   │  (local Mistral 7B)  │   │  CandidateRanker     │  │
│  └──────────────────┘   └──────────────────────┘   └──────────────────────┘  │
│                                       │                                       │
│              ┌──────────────────┬─────┴───────────────┐                      │
│              ▼                  ▼                      ▼                      │
│  ┌────────────────────┐  ┌─────────────┐  ┌──────────────────────────────┐   │
│  │  PostgreSQL        │  │  ChromaDB   │  │  LLM Router                  │   │
│  │  (tbl_ai schema)   │  │  Vector     │  │  local Mistral 7B (primary)  │   │
│  │  snapshots         │  │  Store      │  │  Google Gemini  (fallback 1) │   │
│  │  selectors         │  │  DOM chunk  │  │  OpenAI GPT     (fallback 2) │   │
│  │  selector_states   │  │  embeddings │  └──────────────────────────────┘   │
│  │  patches / jobs    │  └─────────────┘                                     │
│  │  chunks / models   │                                                       │
│  └────────────────────┘                                                       │
│                                                                               │
│  ┌──────────────────┐   ┌─────────────────────┐   ┌──────────────────────┐   │
│  │  Celery Workers  │   │   Redis             │   │  File System         │   │
│  │  ──────────────  │◄─►│   Broker + Results  │   │  models/mistral-7b/  │   │
│  │  worker-ingestion│   │   :6379             │   │  data/agents/<run>/  │   │
│  │  worker-analysis │   │                     │   │  logs/  data/cache/  │   │
│  │  worker-healing  │   │                     │   └──────────────────────┘   │
│  │  beat (scheduler)│   │                     │                               │
│  └──────────────────┘   └─────────────────────┘                               │
└───────────────────────────────────────────────────────────────────────────────┘
```

---

## The Healing Pipeline

Every healing request follows this exact five-step flow:

```
STEP 1 — INGEST
  POST /ingest/url { "url": "https://app.com/login" }
  → Playwright crawls the live page
  → Normalizer strips noise (ads, script tags, inline styles)
  → HybridChunker splits the DOM into semantic components
  → Each chunk is embedded (sentence-transformers) → stored in ChromaDB
  → Snapshot (raw HTML + dom_hash) saved to PostgreSQL
  → Automatically triggers STEP 2

STEP 2 — ANALYZE
  analyze_snapshot(snapshot_id)
  → Loads the snapshot HTML from PostgreSQL
  → Tests every tracked selector via SelectorMatcher (BeautifulSoup CSS/XPath)
  → Broken → status="broken"  |  Healthy → status="healthy"
  → Results written to selector_states table
  → Automatically triggers STEP 3 for every broken selector

STEP 3 — HEAL  (three strategies, applied in order)
  heal_selector(selector_id, snapshot_id)

  ├─ Strategy A: RULE  (deterministic, instant, free)
  │    RuleHealer applies heuristics:
  │    • Relax :nth-child / :nth-of-type constraints
  │    • Strip volatile dynamic class suffixes (e.g. css-abc123)
  │    • Prefer data-* and aria-* over layout classes
  │
  ├─ Strategy B: ML  (trained on selector-stability data)
  │    MLHealer scores candidates for structural resilience
  │    using XGBoost / LightGBM feature vectors
  │
  └─ Strategy C: LLM  (semantic, most powerful)
       LLMHealer builds a structured prompt with both HTML pages
       Routes to: Mistral 7B (local) → Gemini → OpenAI (priority configurable)
       Parses JSON response → list of ranked candidates

STEP 4 — RANK + VALIDATE
  CandidateRanker.rank(candidates, html)
  → Validates each candidate actually matches the new DOM
  → Penalises dynamic class names  (e.g. css-abc123, sc-hash)
  → Rewards data-testid, aria-*, role, name attributes
  → Returns ordered list; winner = ranked[0]

STEP 5 — PATCH
  PatchApplier.apply_patch_to_file(patch, file_path)
  → Opens your test file  (e.g. login.spec.ts)
  → Finds the old selector string using AST analysis (tree-sitter)
  → Replaces it with the healed selector
  → Writes the file back and returns a unified diff
  → Patch record saved to PostgreSQL
```

---

## Data Storage — Where Everything Lives

AI-Healer uses **four separate storage systems**, each optimised for its purpose.

---

### 1. PostgreSQL — Structured Application Data

**Container:** `ai-healer-db-1`  
**Port:** `5432`  
**Schema:** `tbl_ai`  
**Engine:** SQLAlchemy 2.x async via `asyncpg`  
**Config:** `DATABASE_URL` in `.env`

This is the primary database. Every entity tracked by the system lives here.

```
PostgreSQL (ai_healer database)
└── tbl_ai schema
    ├── snapshots          — Point-in-time DOM captures
    │     id, url, dom_hash, raw_html, source_type, metadata_json, created_at
    │     Indexes: ix_tbl_ai_snapshots_url, ix_tbl_ai_snapshots_dom_hash
    │     Created by: POST /ingest/url, POST /compare/selectors, POST /compare/html
    │
    ├── selectors          — All tracked UI selectors
    │     id, name, original_selector, selector_type, framework,
    │     target_url_pattern, status (healthy/broken/unknown), is_active, created_at
    │     Indexes: ix_selector_original_selector (fast upsert lookup)
    │     Created by: POST /compare/*, POST /heal/sync, POST /analyze
    │
    ├── selector_states    — Health record per selector per snapshot
    │     id, selector_id → selectors, snapshot_id → snapshots,
    │     is_broken, stability_score, breakage_probability, features_json, created_at
    │     Indexes: ix_selector_state_snapshot_broken (snapshot_id, is_broken)
    │              ix_tbl_ai_selector_states_selector_id
    │              ix_tbl_ai_selector_states_snapshot_id
    │     Created by: every compare run, every analyze run
    │
    ├── patches            — AI-generated selector fixes
    │     id, selector_id → selectors, job_id → jobs,
    │     old_value, new_value, strategy (rule/ml/llm),
    │     confidence, status (proposed/validated/rejected), validation_diff
    │     Created by: healing pipeline when is_broken=True and fix found
    │
    ├── jobs               — Background task tracking
    │     id, job_type (ingest/analyze/heal/compare),
    │     status (pending/running/success/failed),
    │     target_id, result_json, error_message, created_at, updated_at
    │     Created by: every async job dispatch (Celery), every compare run
    │
    ├── chunks             — Semantic DOM chunks used for RAG
    │     id, snapshot_id → snapshots, chunk_index,
    │     text_content, html_content, tokens, node_type
    │     Indexes: ix_tbl_ai_chunks_snapshot_id
    │     Created by: POST /ingest/url (HybridChunker output)
    │
    └── model_registry     — Trained ML model artifacts registry
          id, model_name, version, is_active, metrics_json, file_path, created_at
          Created by: scripts/train_ml_models.py
```

**Connecting directly:**
```bash
# From host
psql -h localhost -p 5432 -U ai_healer -d ai_healer

# From inside Docker
docker exec -it ai-healer-db-1 psql -U ai_healer -d ai_healer

# Useful queries
SELECT count(*), job_type, status FROM tbl_ai.jobs GROUP BY job_type, status;
SELECT original_selector, status FROM tbl_ai.selectors ORDER BY created_at DESC LIMIT 20;
SELECT count(*) FROM tbl_ai.selector_states WHERE is_broken = TRUE;
```

---

### 2. ChromaDB — Vector Store (Semantic Search & RAG)

**Directory:** `data/chromadb/` (inside `ai_healer_data` Docker volume)  
**Format:** Chroma SQLite + binary index files  
**Config:** `CHROMA_PERSIST_DIR=./data/chromadb` in `.env`  
**Embedding model:** `all-MiniLM-L6-v2` (384-dimension vectors, runs locally)

ChromaDB stores **DOM chunk embeddings** — the semantic fingerprint of every piece of every ingested page. Used for:
- RAG context when prompting the LLM healer ("find similar elements to this broken selector")
- `GET /search` semantic search across all stored DOM content

```
data/chromadb/
├── chroma.sqlite3         — ChromaDB metadata (collections, segments)
└── <collection-uuid>/     — Binary HNSW index + embedding vectors
    ├── header.bin
    ├── data_level0.bin
    └── length.bin
```

**What gets stored here:**
Each DOM chunk from a snapshot becomes one vector entry with metadata:
```python
{
  "chunk_text": "Login button with role=button...",
  "snapshot_id": "uuid",
  "url": "https://app.com/login",
  "node_type": "interactive",
  "chunk_index": 3,
}
```

**When it's written:** Every `POST /ingest/url` run — the HybridChunker splits the DOM into ~512-token chunks, each chunk is embedded and upserted into ChromaDB.

**Clearing/resetting:**
```bash
# Wipe all embeddings (forces re-embed on next ingest)
docker exec ai-healer-api-1 rm -rf data/chromadb
```

---

### 3. File System — Large Binary & Ephemeral Data

The Docker volume `ai_healer_data` is mounted at `/app/data/` inside the container (mapped to `D:\AI-Healer\data\` on your host via the bind mount).

```
data/
├── chromadb/                  — ChromaDB vector index (see above)
│
├── agents/                    — 3-agent pipeline run artifacts
│   └── <run_id>/              — One directory per compare run that used the agent
│       ├── investigator_output.json    — DOM analysis from InvestigatorAgent
│       ├── healer_output.json          — Selector fixes from HealerAgent (Mistral)
│       ├── validator_output.json       — Validation results from ValidatorAgent
│       └── pipeline_summary.json       — Combined result + timings
│
├── agent_model_state.json     — Mistral model download/load status
│                                (downloaded / loaded / load_failed: <reason>)
│
├── snapshots/                 — Raw HTML snapshot files (if saved to disk)
│
├── training/                  — ML training datasets
│   ├── raw/                   — Raw feature CSVs from generate_ml_dataset.py
│   ├── processed/             — Cleaned/encoded feature sets
│   └── splits/                — Train/val/test splits
│
└── cache/                     — Temporary cache files

models/                        — ML model artifacts + LLM weights
├── stability_predictor.pkl    — XGBoost stability model
├── breakage_predictor.pkl     — LightGBM breakage model
│
└── mistral-7b/                — Mistral 7B Instruct (downloaded from HuggingFace)
    ├── config.json
    ├── tokenizer.json / tokenizer.model.v3
    ├── model.safetensors.index.json   — Shard manifest (NOT a weight file)
    ├── model-00001-of-00003.safetensors  ─┐
    ├── model-00002-of-00003.safetensors   ├─ ~4.8 GB each — actual weights
    └── model-00003-of-00003.safetensors  ─┘
    .cache/huggingface/download/           — HuggingFace Hub partial download cache
        *.incomplete                       — Resume files while downloading

logs/
├── api.log          — All INFO+ events (requests, DB, startup)  [rotates at 50 MB]
├── error.log        — ERROR+ events only
├── worker.log       — Celery worker events
├── healing.log      — Healing pipeline debug detail
└── ml.log           — ML inference events
```

**Model download status** is tracked in `data/agent_model_state.json`:
```json
{
  "mistral-7b": "loaded",
  "mistral-nemo": "download_failed: ..."
}
```

---

### 4. Redis — Task Queue & Result Backend

**Container:** `ai-healer-redis-1`  
**Port:** `6379`  
**Config:** `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` in `.env`

Redis is used **only for Celery** — it does not store any business data permanently.

```
Redis key namespaces:
  DB 0  (REDIS_URL)          — General purpose / app cache
  DB 1  (CELERY_BROKER_URL)  — Celery task queue (pending jobs waiting for a worker)
  DB 2  (CELERY_RESULT_BACKEND) — Celery task results (stored for 24h by default)
```

| What | Where in Redis | Lifetime |
|------|---------------|---------|
| Queued Celery tasks | DB 1 | Until worker picks up |
| Task results | DB 2 | 24 hours (Celery default) |
| Celery beat schedule | DB 1 | Persistent (beat writes on schedule) |

Redis data is ephemeral — restarting Redis clears all queued tasks and cached results. Job records survive in PostgreSQL.

**Inspect Redis:**
```bash
docker exec ai-healer-redis-1 redis-cli -n 1 LLEN celery   # pending tasks
docker exec ai-healer-redis-1 redis-cli -n 2 KEYS "*"       # result keys
```

---

### Data Flow Summary

```
HTTP Request
     │
     ▼
FastAPI Handler
     │
     ├──► PostgreSQL ◄────── all structured records (jobs, snapshots, selectors, patches)
     │         ▲
     │         │ reads/writes via SQLAlchemy repos
     │
     ├──► ChromaDB ◄───────── DOM chunk embeddings (written on ingest, read on search/RAG)
     │
     ├──► Redis ◄─────────── task dispatch (Celery broker) + short-lived results
     │         │
     │         ▼
     │    Celery Worker ──► reads PostgreSQL, writes results back to PostgreSQL
     │
     ├──► File System ◄───── agent run artifacts, model weights, logs, ML datasets
     │
     └──► Mistral 7B ◄─────── local LLM inference (loaded in RAM from models/mistral-7b/)
               │
               └─ fallback ──► Gemini API (cloud) ──► OpenAI API (cloud)
```

---

## 3-Agent AI Pipeline

When a compare request finds broken selectors, the system runs a 3-stage agent pipeline powered by **local Mistral 7B** before falling back to cloud LLM.

```
InvestigatorAgent
  Input:  broken_results[], prev_html, curr_html
  Output: DOM analysis — what changed, which elements moved/renamed/removed
  Stores: data/agents/<run_id>/investigator_output.json

        │
        ▼

HealerAgent  (Mistral 7B via HuggingFace transformers)
  Input:  investigator output + DOM context
  Output: suggested_selector, confidence, root_cause per broken selector
  Stores: data/agents/<run_id>/healer_output.json

        │
        ▼

ValidatorAgent
  Input:  healer suggestions + current HTML
  Output: validated fixes (BeautifulSoup confirms each suggestion matches the DOM)
  Stores: data/agents/<run_id>/validator_output.json

        │
        ▼

compare_service.py merges agent fixes back into results[]
Results persisted to PostgreSQL (selectors, selector_states, patches, job)
```

**Model status** — check via health endpoint:
```bash
curl http://localhost:8000/api/v1/health/
# "agent_model": "downloading" | "loaded" | "unavailable"
```

**Model location:** `models/mistral-7b/` (Docker volume `ai_healer_models`)  
**Download:** Automatic on first startup — downloads ~14 GB from HuggingFace Hub.  
**HF Token required:** Set `HF_TOKEN=hf_...` in `.env` (Mistral is a gated model).

---

## Compare HTML Endpoints

Three endpoints for external tools and CI/CD pipelines to detect broken selectors between two HTML snapshots:

### `POST /api/v1/compare/selectors` — Full control
```json
{
  "previous_html": "<html>...</html>",
  "current_html":  "<html>...</html>",
  "selectors": [
    { "name": "Login btn", "selector": "#login-btn", "selector_type": "css" }
  ],
  "auto_discover": true,
  "url": "https://app.example.com/login",
  "framework": "playwright"
}
```

### `POST /api/v1/compare/html` — Simplified JSON
```json
{
  "previous_html": "<html>...</html>",      // OR use previous_html_path
  "current_html":  "<html>...</html>",      // OR use current_html_path
  "previous_html_path": "/app/data/snapshots/login_v1.html",  // server file path
  "current_html_path":  "/app/data/snapshots/login_v2.html",
  "selectors": [                             // optional — known broken selectors
    { "name": "Submit", "selector": "#submit-btn", "selector_type": "css" }
  ],
  "auto_discover": true,
  "url": "https://app.example.com/login",
  "framework": "playwright"
}
```

### `POST /api/v1/compare/html/upload` — File upload (multipart/form-data)
```
previous_file  = <html file>          (required)
current_file   = <html file>          (required)
url            = https://...          (optional)
framework      = playwright           (optional)
selectors      = [{"name":"...","selector":"...","selector_type":"css"}]  (JSON string, optional)
auto_discover  = true                 (optional, default true)
```

**All three return:**
```json
{
  "compare_id": "uuid",
  "broken_count": 3,
  "total_discovered": 5,
  "broken_elements": [
    {
      "selector": "#username",
      "root_cause": "id renamed",
      "suggested_selector": "#user-email",
      "confidence": 0.98,
      "previous_code": "<input id=\"username\" .../>",
      "current_code":  "<input id=\"user-email\" .../>",
      "diagnostic": "The username input ID changed from 'username' to 'user-email'..."
    }
  ],
  "ai_summary": "...",
  "html_change_summary": "Removed IDs: username | Added IDs: user-email"
}
```

---

## Framework Support

`MultiFrameworkDetector` scans any source file and extracts selectors from all major test frameworks automatically:

| Framework | Languages | Patterns Detected |
|-----------|-----------|-------------------|
| **Playwright** | TS, JS, Python | `page.locator('#btn')`, `getByTestId('x')`, `getByRole('button')` |
| **Selenium Python** | Python | `find_element(By.CSS_SELECTOR, '.cls')`, `By.XPATH` |
| **Selenium Java** | Java | `By.cssSelector("#id")`, `By.xpath("//div")` |
| **Cypress** | JS, TS | `cy.get('.selector')`, `cy.contains('text')` |
| **WebdriverIO** | JS, TS | `$('#selector')`, `$$('.list')` |
| **Puppeteer** | JS, TS | `page.$('#el')`, `page.waitForSelector('.x')` |
| **TestCafe** | JS, TS | `Selector('#btn')` |
| **Robot Framework** | Robot | `Click Element   //xpath`, `Input Text   #id` |

---

## API Reference

**Base URL:** `http://localhost:8000/api/v1`  
**Interactive Docs:** `http://localhost:8000/docs`  
**ReDoc:** `http://localhost:8000/redoc`

---

### Health (public — no auth)

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/health/` | Liveness + DB check. Returns `agent_model` status, DB status, version |

### Compare (external HTML diff)

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/compare/selectors` | Full control — provide selectors list + HTML |
| `POST` | `/compare/html` | Simplified JSON — inline HTML or server file paths, optional selectors |
| `POST` | `/compare/html/upload` | File upload — multipart/form-data with two HTML files |

### Primary Healing

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/heal/sync` | **Synchronous heal — submit HTML + selectors, get healed results immediately** |
| `POST` | `/heal` | Queue async healing jobs for a snapshot |

### Ingestion

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/ingest/url` | Crawl a live URL and ingest its DOM snapshot |
| `POST` | `/ingest/repo` | Ingest all UI files from a git repository |

### Analysis

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/analyze` | Run DOM analysis on a stored snapshot |

### Management

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET`  | `/selectors` | List all tracked selectors and health status |
| `GET`  | `/snapshots` | List all ingested DOM snapshots |
| `GET`  | `/jobs` | List all background jobs and statuses |
| `GET`  | `/jobs/{id}` | Fetch a specific job result |
| `GET`  | `/chunks` | List DOM chunks |
| `GET`  | `/search` | Semantic search across stored DOM chunks |
| `GET`  | `/models` | List registered ML models |
| `GET`  | `/config` | View active (non-sensitive) configuration |
| `POST` | `/validate` | Validate a selector against stored DOM data |

---

## Authentication

All endpoints **except** `/api/v1/health/` require an API key.

**Header options (either works):**
```http
X-API-Key: your-api-key
Authorization: Bearer your-api-key
```

**Dev mode bypass:** When `API_KEY=dev-key-change-me` (the default), auth is **skipped** automatically so local development works without configuration. The server will refuse to start in production mode (`DEBUG=false`) if the key is still the default.

**Set your key:**
```env
# .env
API_KEY=change-this-to-a-real-secret-key
```

**Example authenticated request:**
```bash
curl -X POST http://localhost:8000/api/v1/compare/html \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your-api-key" \
  -d '{"previous_html": "...", "current_html": "..."}'
```

---

## Project Structure

```
AI-Healer/
│
├── .env                          # Environment config — never commit real secrets
├── .env.example                  # Configuration template with placeholders
├── docker-compose.yml            # Full stack: API, DB, Redis, workers, Flower, pgAdmin
├── Dockerfile                    # API + worker image
├── pyproject.toml
├── requirements.txt
│
├── data/                         # Runtime data (Docker volume: ai_healer_data)
│   ├── chromadb/                 # ChromaDB vector index (DOM chunk embeddings)
│   ├── agents/                   # 3-agent pipeline run artifacts
│   │   └── <run_id>/             #   investigator/healer/validator JSON outputs
│   ├── agent_model_state.json    # Mistral model download/load status
│   ├── snapshots/                # Raw HTML snapshot files (if written to disk)
│   ├── training/                 # ML training data (raw/ processed/ splits/)
│   └── cache/                    # Temporary cache
│
├── models/                       # Model weights (Docker volume: ai_healer_models)
│   ├── stability_predictor.pkl   # XGBoost selector stability model
│   ├── breakage_predictor.pkl    # LightGBM breakage predictor
│   └── mistral-7b/               # Mistral 7B Instruct weights (~14 GB)
│       ├── config.json
│       ├── tokenizer.json
│       ├── model-0000{1,2,3}-of-00003.safetensors   # weight shards
│       └── .cache/huggingface/download/             # partial download cache
│
├── logs/                         # Rotating log files (auto-created on startup)
│   ├── api.log                   # All INFO+ events
│   ├── error.log                 # ERROR+ only
│   ├── worker.log                # Celery worker events
│   ├── healing.log               # Healing pipeline DEBUG detail
│   └── ml.log                    # ML inference events
│
├── scripts/
│   ├── init_db.py                # Standalone DB initialiser
│   ├── retrain_real_data.py      # ML retraining from real HTML snapshots
│   ├── smoke_test.py             # Full backend smoke test
│   ├── test_real_compare_with_agents.py  # Agent pipeline integration test
│   └── start_dev.ps1             # One-command Windows dev startup
│
├── docs/
│   └── client/
│       └── MASTER_PROJECT_GUIDE.md  # Comprehensive architecture + operations guide
│
└── src/
    ├── main.py                   # FastAPI app entry + lifespan + CORS + middleware
    ├── config.py                 # Pydantic settings (all env vars + derived paths)
    ├── dependencies.py           # get_db(), verify_api_key(), resolve_allowed_html_path()
    │
    ├── api/
    │   ├── router.py             # Master router — public vs authenticated split
    │   ├── schemas/              # Pydantic request/response schemas
    │   │   ├── compare.py        # CompareRequest, HtmlCompareRequest, BrokenElementDetail
    │   │   └── ...
    │   └── v1/
    │       ├── health.py         # GET /health/ — DB ping + agent model status
    │       ├── compare.py        # POST /compare/selectors, /html, /html/upload
    │       ├── heal_sync.py      # POST /heal/sync  — CORE endpoint
    │       ├── heal.py           # POST /heal  (async via Celery)
    │       ├── ingest.py         # POST /ingest/url, /ingest/repo
    │       └── ...
    │
    ├── agents/                   # 3-agent local LLM pipeline
    │   ├── model_manager.py      # ModelManager singleton — download + load Mistral
    │   ├── pipeline.py           # AgentPipeline — orchestrates 3 agents
    │   ├── investigator.py       # InvestigatorAgent — DOM analysis
    │   ├── healer.py             # HealerAgent — Mistral inference
    │   └── validator.py          # ValidatorAgent — BeautifulSoup validation
    │
    ├── services/
    │   ├── compare_service.py    # Core compare pipeline — diff, test, agent/LLM, persist
    │   ├── analysis_service.py   # Snapshot analysis
    │   └── ingestion_service.py  # URL crawl + chunk + embed pipeline
    │
    ├── core/
    │   ├── processing/           # Normalizer, HTMLParser, DOMTree, ASTParser
    │   ├── chunking/             # HybridChunker (semantic DOM splitting)
    │   ├── frameworks/           # MultiFrameworkDetector
    │   ├── selectors/            # SelectorMatcher, analyzer, classifier
    │   ├── healing/              # RuleHealer, MLHealer, LLMHealer, CandidateRanker
    │   ├── patching/             # PatchApplier, ASTModifier
    │   └── ingestion/            # Page crawl pipeline
    │
    ├── llm/
    │   ├── router.py             # LLM provider selector + fallback chain
    │   ├── local_llm.py          # Ollama / local model provider
    │   ├── gemini.py             # Google Gemini provider
    │   ├── openai.py             # OpenAI GPT provider
    │   └── parser.py             # JSON/markdown response parser
    │
    ├── db/
    │   ├── models.py             # SQLAlchemy ORM (7 tables, tbl_ai schema)
    │   ├── database.py           # Async engine + session factory
    │   └── repositories/
    │       ├── selector_repo.py  # get_active(), get_by_selectors() batch, get_broken_selectors()
    │       ├── snapshot_repo.py  # get_by_hash() (dedup)
    │       ├── job_repo.py
    │       ├── chunk_repo.py
    │       ├── patch_repo.py
    │       └── model_repo.py
    │
    ├── rag/                      # ChromaDB client + embedding + retrieval
    ├── ml/                       # XGBoost / LightGBM model wrappers
    ├── utils/
    │   ├── logging.py            # structlog setup + rotating file handlers
    │   └── ...
    └── workers/
        ├── celery_app.py         # Celery app factory (3 queues: ingestion/analysis/healing)
        ├── ingestion_tasks.py
        ├── analysis_tasks.py
        └── healing_tasks.py
```

---

## Configuration

All settings are loaded from `.env`. Copy `.env.example` to get started:

```env
# ── App ──────────────────────────────────────────────────────────────────────
APP_NAME=AI-Healer
APP_VERSION=0.1.0
DEBUG=true                         # false in production
API_KEY=dev-key-change-me          # CHANGE IN PRODUCTION — auth is enforced when changed

# ── Database (PostgreSQL) ─────────────────────────────────────────────────────
DATABASE_URL=postgresql+asyncpg://ai_healer:ai_healer_pass@db:5432/ai_healer
# → tables stored in PostgreSQL schema: tbl_ai
# → managed by SQLAlchemy create_all (dev) or Alembic migrations (prod)

# ── Redis / Celery ────────────────────────────────────────────────────────────
REDIS_URL=redis://redis:6379/0           # DB 0 — general cache
CELERY_BROKER_URL=redis://redis:6379/1   # DB 1 — task queue
CELERY_RESULT_BACKEND=redis://redis:6379/2  # DB 2 — job results

# ── HuggingFace Hub (required for Mistral download) ──────────────────────────
HF_TOKEN=hf_your_token_here
# → Model downloaded to: models/mistral-7b/  (~14 GB)
# → State tracked in: data/agent_model_state.json

# ── LLM Provider ─────────────────────────────────────────────────────────────
LLM_PROVIDER=local                 # "local" | "gemini" | "openai"
LLM_PROVIDER_PRIORITY=["local","gemini","openai"]
GEMINI_API_KEY=your-gemini-key
OPENAI_API_KEY=your-openai-key

# ── Vector Store ──────────────────────────────────────────────────────────────
CHROMA_PERSIST_DIR=./data/chromadb  # ChromaDB index files
EMBEDDING_MODEL=all-MiniLM-L6-v2
EMBEDDING_DIMENSION=384

# ── Security ─────────────────────────────────────────────────────────────────
CORS_ORIGINS=*                     # Production: https://yourdomain.com
ALLOWED_HTML_DIRS=*                # Production: /app/data/snapshots,/app/data/uploads
                                   # Restricts which dirs /compare/html can read files from

# ── Healing ──────────────────────────────────────────────────────────────────
HEAL_CONFIDENCE_THRESHOLD=0.75
MAX_HEAL_CANDIDATES=10

# ── Agent Pipeline ────────────────────────────────────────────────────────────
AGENT_MAX_RETRIES=3
AGENT_ARTIFACTS_DIR=./data/agents  # Agent run JSON artifacts saved here

# ── Logging ───────────────────────────────────────────────────────────────────
LOG_LEVEL=INFO
LOG_DIR=./logs
```

**Production checklist:**
```env
DEBUG=false
API_KEY=<strong-random-secret>
CORS_ORIGINS=https://yourdomain.com
ALLOWED_HTML_DIRS=/app/data/snapshots,/app/data/uploads
DATABASE_URL=postgresql+asyncpg://user:pass@prod-db-host:5432/ai_healer
```

---

## Getting Started

### Prerequisites

| Requirement | Version | Notes |
|-------------|---------|-------|
| Docker Desktop | Latest | Required for the full stack |
| Python | ≥ 3.11 | For local/script runs only |

### Docker (Recommended)

```powershell
# 1. Clone the repo
git clone https://github.com/your-org/AI-Healer.git
cd AI-Healer

# 2. Configure
copy .env.example .env
# Edit .env — set HF_TOKEN, GEMINI_API_KEY, API_KEY

# 3. Start the stack (see note below about docker compose)
docker compose up -d

# 4. Check all services are healthy
docker ps
curl http://localhost:8000/api/v1/health/
```

> **Note:** If `docker compose up` fails with `invalid containerPort`, use `docker restart ai-healer-api-1` to restart the running API container after code changes.

**Services started:**

| Service | URL | Purpose |
|---------|-----|---------|
| API | http://localhost:8000 | FastAPI backend |
| Swagger Docs | http://localhost:8000/docs | Interactive API explorer |
| pgAdmin | http://localhost:5050 | PostgreSQL admin UI |
| Flower | http://localhost:5555 | Celery task monitor |

---

## Running the Stack (Docker)

```powershell
# Start all services
docker compose up -d

# View API logs (live)
docker logs -f ai-healer-api-1

# View worker logs
docker logs -f ai-healer-worker-healing-1

# Restart API only (after code changes if compose restart fails)
docker restart ai-healer-api-1

# Check Mistral model download progress
docker exec ai-healer-api-1 sh -c "du -sh models/mistral-7b/"

# Check health (shows model download status)
curl http://localhost:8000/api/v1/health/

# Access PostgreSQL
docker exec -it ai-healer-db-1 psql -U ai_healer -d ai_healer

# Clear stale model state (if model loaded wrong)
docker exec ai-healer-api-1 rm -f data/agent_model_state.json
```

---

## Running the Stack (Local)

```powershell
# Create and activate virtual environment
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Install Playwright browsers
playwright install chromium

# Start Redis (Docker)
docker run -d -p 6379:6379 --name redis redis:7-alpine

# Terminal 1 — FastAPI
uvicorn src.main:app --host 0.0.0.0 --port 8000 --reload --reload-dir src

# Terminal 2 — Celery Worker
celery -A src.workers.celery_app.celery_app worker --loglevel=info `
    -Q ingestion,analysis,healing --pool=solo --concurrency=1

# Terminal 3 — React Dashboard (optional)
cd frontend && npm install && npm run dev
```

---

## Logging

All log files live in `./logs/` and rotate at **50 MB** (5 backups kept).

| File | Content | Level |
|------|---------|-------|
| `api.log` | All requests, DB queries, startup events | INFO+ |
| `error.log` | Errors and exceptions only | ERROR+ |
| `worker.log` | Celery task events | INFO+ |
| `healing.log` | Healing pipeline detail (candidates, scores) | DEBUG+ |
| `ml.log` | ML inference events | INFO+ |

**Sample log entry:**
```json
{
  "event": "request_completed",
  "method": "POST",
  "url": "http://localhost:8000/api/v1/compare/html",
  "status_code": 200,
  "duration_ms": 14230.5,
  "request_id": "abc123",
  "client": "172.18.0.1",
  "timestamp": "2026-06-19T06:10:01.123Z"
}
```

---

## Testing & Validation

```bash
# Health check
curl http://localhost:8000/api/v1/health/

# Quick compare test (inline HTML)
curl -X POST http://localhost:8000/api/v1/compare/html \
  -H "Content-Type: application/json" \
  -d '{
    "previous_html": "<html><body><button id=\"login-btn\" data-testid=\"submit\">Login</button></body></html>",
    "current_html":  "<html><body><button id=\"signin-btn\" data-testid=\"signin\">Sign In</button></body></html>",
    "framework": "playwright"
  }'

# File upload test
curl -X POST http://localhost:8000/api/v1/compare/html/upload \
  -F "previous_file=@/path/to/old.html" \
  -F "current_file=@/path/to/new.html" \
  -F "framework=selenium"

# DB row counts
docker exec ai-healer-db-1 psql -U ai_healer -d ai_healer \
  -c "SELECT count(*) as jobs FROM tbl_ai.jobs; SELECT count(*) as selectors FROM tbl_ai.selectors; SELECT count(*) as patches FROM tbl_ai.patches;"

# Agent pipeline integration test
docker exec ai-healer-api-1 python scripts/test_real_compare_with_agents.py

# Run unit tests
docker exec ai-healer-api-1 python -m pytest tests/ -v
```

---

## Tech Stack

### Backend

| Component | Technology |
|-----------|-----------|
| API Framework | FastAPI 0.110+ with async lifespan |
| ASGI Server | Uvicorn |
| Database ORM | SQLAlchemy 2.x async |
| Database | PostgreSQL 16 (schema: `tbl_ai`) |
| Migrations | Alembic |
| Task Queue | Celery 5.3+ with Redis broker (3 queues: ingestion / analysis / healing) |
| HTML Parsing | BeautifulSoup4, lxml |
| AST Parsing | Tree-sitter (HTML / JS / TS) |
| Browser Automation | Playwright (Chromium) |
| Embeddings | sentence-transformers (`all-MiniLM-L6-v2`, 384-dim) |
| Vector Store | ChromaDB (local persistent) |
| ML Models | XGBoost, LightGBM, scikit-learn |
| Local LLM | Mistral 7B Instruct v0.3 (HuggingFace transformers, float32 on CPU / float16 on GPU) |
| Cloud LLM | Google Gemini 2.5 Flash, OpenAI GPT-4o |
| Auth | API key via `X-API-Key` or `Authorization: Bearer` header |
| Settings | Pydantic-Settings v2 |
| Logging | structlog → stdlib rotating file handlers |

### Frontend

| Component | Technology |
|-----------|-----------|
| Framework | React 19 + TypeScript |
| Build Tool | Vite 8 |
| Styling | TailwindCSS 3 |
| Data Fetching | TanStack Query v5 |
| HTTP Client | Axios |

### Infrastructure (Docker)

| Service | Image | Port |
|---------|-------|------|
| API | `ai-healer-api` (custom) | 8000 |
| Database | `postgres:16-alpine` | 5432 |
| Redis | `redis:7-alpine` | 6379 |
| pgAdmin | `dpage/pgadmin4` | 5050 |
| Flower | `mher/flower:2.0` | 5555 |
| worker-ingestion | `ai-healer-api` | — |
| worker-analysis | `ai-healer-api` | — |
| worker-healing | `ai-healer-api` | — |
| beat | `ai-healer-api` | — |

---


