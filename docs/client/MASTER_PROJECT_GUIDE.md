# AI-Healer — Master Project Guide
### Everything About the Project, Explained From Scratch

**Version:** 1.1.0  
**Stack:** Python 3.11 · FastAPI · PostgreSQL 16 · Celery · Redis · ChromaDB · LightGBM · XGBoost · Gemini AI · Mistral (local, HuggingFace)  
**Last Updated:** 2026-06-18

---

## Table of Contents

1. [What Is AI-Healer?](#chapter-1-what-is-ai-healer)
2. [The Problem It Solves — Real World Context](#chapter-2-the-problem-it-solves)
3. [System Architecture — The Full Picture](#chapter-3-system-architecture)
4. [How A Request Flows Through The System](#chapter-4-how-a-request-flows-through-the-system)
5. [Project Folder Structure — Every File Explained](#chapter-5-project-folder-structure)
6. [The Three Core Features](#chapter-6-the-three-core-features)
7. [The Healing Pipeline — Step by Step](#chapter-7-the-healing-pipeline)
8. [ML Models — How Machine Learning Is Used](#chapter-8-ml-models)
9. [The LLM System — How AI Thinks](#chapter-9-the-llm-system)
10. [RAG Pipeline — Semantic Search](#chapter-10-rag-pipeline)
11. [HTML Cleaning — How Noise Is Removed](#chapter-11-html-cleaning)
12. [Background Jobs — Celery & Redis](#chapter-12-background-jobs)
13. [Database — Tables, Columns, Relationships](#chapter-13-database)
14. [All 16 API Endpoints — Complete Reference](#chapter-14-all-16-api-endpoints)
15. [Key Source Files — Code Explained Line by Line](#chapter-15-key-source-files)
16. [Docker — All 9 Services Explained](#chapter-16-docker)
17. [Configuration — Every Setting Explained](#chapter-17-configuration)
18. [Technology Stack — Why Each Was Chosen](#chapter-18-technology-stack)
19. [Data Flow Diagrams — End to End](#chapter-19-data-flow-diagrams)
20. [Glossary of Terms](#chapter-20-glossary)
21. [3-Agent Self-Healing Pipeline (Local Mistral)](#chapter-21-3-agent-self-healing-pipeline)

---

# Chapter 1: What Is AI-Healer?

AI-Healer is a **backend platform** that automatically detects and repairs broken UI test selectors.

### What is a "selector"?

When you write an automated test (using Playwright, Selenium, or Cypress), your test needs to find elements on a web page to interact with them — click a button, fill in a form, check a value. The string you write to find that element is called a **selector**.

Examples:
```python
# CSS selector — finds by ID
page.click("#login-button")

# CSS selector — finds by class
page.click(".submit-btn")

# XPath selector — finds by position in DOM tree
page.click("//form[@id='login-form']/button[1]")

# Stable selector using data-testid attribute (best practice)
page.click("[data-testid='login-submit']")
```

### What does "broken" mean?

A selector is **broken** when it no longer finds any element on the page. This usually happens because a developer changed the HTML:

```html
<!-- Before: test was clicking this -->
<button id="login-button" class="submit-btn">Sign In</button>

<!-- After developer refactor: button ID renamed, class removed -->
<button data-testid="login-submit" type="submit">Sign In</button>
```

The button is still there and still works for real users. But your test using `#login-button` now fails with a timeout error because that ID no longer exists.

### What AI-Healer does

Given the broken selector and the new page HTML, AI-Healer:
1. Detects that `#login-button` is broken
2. Analyzes the new HTML using rules, ML models, and AI
3. Finds the button (now with `data-testid="login-submit"`)
4. Returns `[data-testid='login-submit']` as the stable replacement
5. Explains why the change happened and what is different

This saves QA engineers from spending hours manually debugging test failures after every frontend deployment.

---

# Chapter 2: The Problem It Solves

### The real-world pain

Modern frontend applications change constantly. A typical React/Angular/Vue application may have:
- Dozens of developers pushing code multiple times per day
- Auto-generated class names that change on every build (e.g., `Button__module--3kL9x`)
- CSS-in-JS frameworks where class names are hash-based
- Regular refactoring that renames IDs and restructures components

Every time the HTML changes, some selectors in the test suite break. This is called **selector fragility** — one of the biggest causes of "flaky tests" in automated test suites.

### The cost without AI-Healer

```
Monday morning:
  Developer pushes a React component refactor
    ↓
  14 out of 80 Playwright tests fail in CI
    ↓
  QA engineer spends 3-4 hours:
    - Reading error logs to find which selectors broke
    - Opening browser DevTools to find the new element structure
    - Updating test files with new selectors
    - Re-running tests to verify fixes
    ↓
  Repeat every sprint
```

### The solution with AI-Healer

```
Monday morning:
  Developer pushes a React component refactor
    ↓
  Before running tests, call POST /compare/selectors
    ↓
  AI-Healer returns: "14 selectors changed. Here are the replacements."
    ↓
  QA engineer applies suggested fixes (5 minutes)
    ↓
  Tests pass
```

### Why selectors break — the technical reasons

| Cause | Example | How Often |
|-------|---------|-----------|
| **ID renamed** | `id="login-btn"` → `id="auth-submit"` | Very common |
| **Class name changed** | `.submit-btn` → `.btn-primary` | Common |
| **Auto-generated hash class** | `.css-3kL9x` → `.css-7mNpQ` | Every build |
| **Element moved in DOM** | Button moved outside the form | Common |
| **Element removed** | Feature toggled off | Rare |
| **Framework upgrade** | React 17→18 changes component structure | Periodic |
| **nth-child position shift** | New element inserted above | Common |

---

# Chapter 3: System Architecture

### The complete system

```
┌──────────────────────────────────────────────────────────────────────┐
│                     EXTERNAL CLIENTS                                 │
│                                                                      │
│  Playwright Tests    Selenium Tests    CI Pipeline    API Consumers  │
└──────────────────────────────┬───────────────────────────────────────┘
                               │ HTTP (port 8000)
                               ▼
┌──────────────────────────────────────────────────────────────────────┐
│                    FASTAPI APPLICATION                               │
│                         src/main.py                                  │
│                                                                      │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────────┐  │
│  │  /heal/sync  │  │  /test/      │  │  /compare/selectors       │  │
│  │  (healing)   │  │  analyze     │  │  (HTML diff analysis)     │  │
│  └──────┬───────┘  └──────┬───────┘  └────────────┬─────────────┘  │
│         │                 │                        │                 │
│         └─────────────────┴────────────────────────┘                │
│                               │                                      │
│                    ┌──────────▼───────────┐                         │
│                    │   HEALING PIPELINE    │                         │
│                    │                       │                         │
│                    │  Rule-Based Healer    │                         │
│                    │       ↓               │                         │
│                    │  ML Healer           │                         │
│                    │       ↓               │                         │
│                    │  LLM Healer          │                         │
│                    │       ↓               │                         │
│                    │  Candidate Ranker    │                         │
│                    └──────────┬────────────┘                         │
└─────────────────────────────┬─┴───────────────────────────────────────┘
                               │
          ┌────────────────────┼────────────────────┐
          │                    │                    │
          ▼                    ▼                    ▼
┌──────────────────┐ ┌─────────────────┐ ┌──────────────────┐
│   PostgreSQL 16  │ │   ChromaDB      │ │   Redis          │
│   (7 tables)     │ │   (vector DB)   │ │   (queue+cache)  │
│   port 5432      │ │   /data/chroma  │ │   port 6379      │
└──────────────────┘ └─────────────────┘ └────────┬─────────┘
                                                    │
                                          ┌─────────▼──────────┐
                                          │   CELERY WORKERS   │
                                          │                    │
                                          │  worker-ingestion  │
                                          │  worker-analysis   │
                                          │  worker-healing    │
                                          └────────────────────┘
                                          
                              ┌──────────────────────────────────────────┐
                              │         LLM PROVIDERS                    │
                              │                                          │
                              │  PRIMARY: 3-Agent Pipeline (local)       │
                              │    Agent 1 — InvestigatorAgent (DOM)     │
                              │    Agent 2 — HealerAgent (Mistral HF)    │
                              │    Agent 3 — ValidatorAgent (BS4+retry)  │
                              │                                          │
                              │  FALLBACK: Cloud LLM                     │
                              │    2. Gemini Flash Lite                  │
                              │    3. OpenAI GPT-4o                      │
                              └──────────────────────────────────────────┘
                              
                              ┌──────────────────────────────────────────┐
                              │         LOCAL MODELS (models/)           │
                              │                                          │
                              │  LightGBM/XGBoost (.joblib files):       │
                              │    noise_node_detector.joblib            │
                              │    html_cleaner_scorer.joblib            │
                              │    dynamic_id_detector.joblib            │
                              │                                          │
                              │  HuggingFace Transformers (downloaded):  │
                              │    mistral-nemo/  ← Mistral Nemo 12B     │
                              │    mistral-7b/    ← Mistral 7B Instruct  │
                              └──────────────────────────────────────────┘
```

### Monitoring and Admin UIs

| Tool | URL | Purpose |
|------|-----|---------|
| **Swagger UI** | `http://localhost:8000/docs` | Test all 16 API endpoints interactively |
| **ReDoc** | `http://localhost:8000/redoc` | Beautiful API reference docs |
| **pgAdmin** | `http://localhost:5050` | View/query the PostgreSQL database |
| **Flower** | `http://localhost:5555` | Monitor Celery workers and task history |

---

# Chapter 4: How A Request Flows Through The System

### Example: Healing a broken selector

Let's trace exactly what happens when someone calls `POST /heal/sync`:

```
Step 1 — HTTP Request arrives
  Client sends: POST http://localhost:8000/api/v1/heal/sync
  Body: {
    "html": "<html>...(page HTML)...</html>",
    "selectors": [{"selector": "#login-btn"}]
  }

Step 2 — FastAPI Middleware (src/main.py)
  - Generates request_id for logging
  - Starts a timer for performance measurement
  - Passes request to the endpoint handler

Step 3 — Pydantic Validation (src/api/schemas/heal_sync.py)
  - Validates that "html" is a non-empty string
  - Validates that "selectors" is a list of objects with "selector" field
  - Returns 422 error automatically if validation fails

Step 4 — Endpoint Handler (src/api/v1/heal_sync.py)
  - Creates a database session
  - Calls the healing pipeline

Step 5 — HTML Normalization (src/core/processing/normalizer.py)
  - Strips HTML comments
  - Compresses whitespace
  - Runs NoiseNodeDetector (ML) to remove script tags, ads, hidden nodes
  - Runs HtmlCleanerScorer (ML) to keep only selector-relevant nodes
  Result: cleaner HTML with less noise

Step 6 — Selector Testing (src/core/selectors/matcher.py)
  - Runs "#login-btn" against the cleaned HTML using BeautifulSoup
  - soup.select("#login-btn") returns [] (empty list)
  - is_broken = True

Step 7 — Context Extraction (src/api/v1/heal_sync.py → _extract_context())
  - Finds relevant HTML context around where the element should be
  - Goes 2 levels up in DOM tree from expected location
  - Extracts up to 2000 characters of surrounding HTML
  - This context will be sent to LLM so it understands the DOM structure

Step 8 — Strategy Selection (src/core/healing/strategy_selector.py)
  - Analyzes the broken selector "#login-btn"
  - Determines: use both "rule" and "llm" strategies
  - (ML strategy used when a ranking model exists)

Step 9 — Rule-Based Healing (src/core/healing/rule_healer.py)
  - Checks: does selector use :nth-child? → relax it
  - Checks: does selector use multiple classes? → try with fewer classes
  - For "#login-btn": ID selector, no quick rule applies
  - Returns 0 candidates from rule-based layer

Step 10 — LLM Healing (src/core/healing/llm_healer.py)
  - Builds prompt with: broken selector + old HTML context + new HTML context
  - Calls get_llm_provider() which creates a FallbackLLMProvider
  - FallbackLLMProvider tries Ollama first → if fails, tries Gemini → OpenAI
  - LLM responds with JSON:
    {
      "candidates": [
        {"selector": "[data-testid='login-button']", "confidence": 0.97, "reasoning": "..."},
        {"selector": "button[type='submit']", "confidence": 0.6, "reasoning": "..."}
      ]
    }
  - LLMParser extracts the JSON from the response
  - Returns 2 candidates

Step 11 — Candidate Ranking (src/core/healing/candidate_ranker.py → src/ml/ranker.py)
  - For each candidate, test it against the cleaned HTML:
    "[data-testid='login-button']" → finds 1 element ✓
    "button[type='submit']" → finds 3 elements (not unique) ✗ penalized
  - Score each candidate:
    has_data_testid: +0.4  (major bonus for stable attribute)
    is_unique: +0.0 / penalty
    llm_confidence: 0.97
    → Final score: 0.97 for [data-testid='login-button']
    → Final score: 0.3 for button[type='submit'] (matches 3 elements)
  - Return ranked list: [data-testid='login-button'] wins

Step 12 — Validation
  - Test the winner: soup.select("[data-testid='login-button']") → finds 1 element
  - was_healed = True

Step 13 — Build Response
  {
    "selectors_analyzed": 1,
    "selectors_healed": 1,
    "results": [{
      "original_selector": "#login-btn",
      "new_selector": "[data-testid='login-button']",
      "confidence": 0.97,
      "strategy": "llm",
      "was_healed": true,
      "reasoning": "Found login button via stable data-testid attribute"
    }]
  }

Step 14 — Middleware logs timing
  - Logs: request_completed status=200 duration_ms=1340
  
Step 15 — HTTP Response returned to client
```

---

# Chapter 5: Project Folder Structure

Every folder and file explained:

```
D:\AI-Healer\
│
├── src/                         ← ALL Python application code lives here
│   │
│   ├── main.py                  ← Entry point. Creates FastAPI app, registers
│   │                               middleware, connects all routers, handles
│   │                               startup (DB tables) and shutdown.
│   │
│   ├── config.py                ← Single source of truth for all settings.
│   │                               Reads from .env file and environment variables.
│   │                               Uses Pydantic Settings for type validation.
│   │
│   ├── dependencies.py          ← Shared FastAPI dependency functions.
│   │                               get_db() provides a DB session to endpoints.
│   │
│   ├── api/                     ← HTTP API layer — receives requests, validates
│   │   │                           input, calls services, returns responses.
│   │   │
│   │   ├── router.py            ← Master router. Imports all 16 sub-routers
│   │   │                           and registers them with their URL prefixes.
│   │   │
│   │   ├── v1/                  ← One Python file per API feature group
│   │   │   ├── health.py        ← GET /health/ — system health check
│   │   │   ├── config_api.py    ← GET /config/ — active configuration
│   │   │   ├── ingest.py        ← POST /ingest/url, POST /ingest/repo
│   │   │   ├── analyze.py       ← POST /analyze/ — selector analysis
│   │   │   ├── heal.py          ← POST /heal/ — async healing
│   │   │   ├── heal_sync.py     ← POST /heal/sync — sync healing (primary)
│   │   │   ├── test_analyze.py  ← POST /test/analyze — test failure analysis
│   │   │   ├── compare.py       ← POST /compare/selectors — HTML comparison
│   │   │   ├── selectors.py     ← GET /selectors/, GET /selectors/{id}
│   │   │   ├── snapshots.py     ← GET /snapshots/, GET /snapshots/{id}
│   │   │   ├── jobs.py          ← GET /jobs/, GET /jobs/{id}
│   │   │   ├── chunks.py        ← GET /chunks/snapshot/{id}, GET /chunks/{id}
│   │   │   ├── search.py        ← GET /search/ — semantic vector search
│   │   │   ├── models.py        ← GET /models/{id}, GET /models/active/{name}
│   │   │   ├── validate.py      ← POST /validate/ — apply patch to file
│   │   │   └── reports.py       ← GET /report/{run_id}
│   │   │
│   │   └── schemas/             ← Pydantic models for request/response validation
│   │       ├── heal_sync.py     ← SyncHealRequest, SyncHealResponse, HealedSelector
│   │       ├── compare.py       ← CompareRequest, CompareResponse, BrokenSelectorResult
│   │       ├── test_analyze.py  ← TestFailureRequest, TestAnalysisResponse, FixSuggestion
│   │       ├── analyze.py       ← AnalyzeRequest, AnalyzeResponse
│   │       ├── snapshot.py      ← SnapshotResponse
│   │       ├── job.py           ← JobResponse
│   │       ├── chunk.py         ← ChunkResponse
│   │       └── common.py        ← Shared base types
│   │
│   ├── core/                    ← Core business logic — the "brain" of the system
│   │   │
│   │   ├── healing/             ← The healing pipeline
│   │   │   ├── healer.py        ← HealerOrchestrator: calls all 3 strategies,
│   │   │   │                       ranks results, creates DB patch record
│   │   │   ├── strategy_selector.py ← Decides which strategies to run based on
│   │   │   │                           selector type and complexity
│   │   │   ├── rule_healer.py   ← RuleHealer: deterministic fixes like
│   │   │   │                       "relax nth-child" or "strip volatile classes"
│   │   │   ├── ml_healer.py     ← MLHealer: uses trained ML models for candidates
│   │   │   ├── llm_healer.py    ← LLMHealer: sends prompt to AI, parses response
│   │   │   ├── candidate_ranker.py ← CandidateRanker: validates candidates against
│   │   │   │                          DOM, calls SelectorRanker for scoring
│   │   │   ├── patch_generator.py ← Creates Patch records in the database
│   │   │   ├── patch_applier.py ← Applies a patch to a file on disk
│   │   │   └── ml_healer.py     ← ML-based candidate generation
│   │   │
│   │   ├── processing/          ← HTML processing and normalization
│   │   │   ├── normalizer.py    ← Normalizer: 2-tier cleaning (rules + ML models)
│   │   │   ├── html_parser.py   ← HTMLParser: BeautifulSoup wrapper with helpers
│   │   │   └── ast_parser.py    ← Parses Python/JS source files for selector strings
│   │   │
│   │   ├── chunking/            ← Splits HTML into semantic chunks for RAG
│   │   │   ├── hybrid_chunker.py ← Picks best strategy: DOM, React, or Semantic
│   │   │   ├── dom_chunker.py   ← Splits by DOM structure boundaries
│   │   │   ├── react_chunker.py ← Splits JSX/TSX by component boundaries
│   │   │   ├── semantic_chunker.py ← Token-based chunking with overlap
│   │   │   ├── base_chunker.py  ← Abstract base class and Chunk data model
│   │   │   └── chunk_registry.py ← Stores chunk metadata in DB
│   │   │
│   │   ├── ingestion/           ← Page crawling and file loading
│   │   │   ├── extractor.py     ← Playwright-based URL crawler
│   │   │   ├── file_loader.py   ← Loads HTML files from disk
│   │   │   ├── repo_loader.py   ← Clones git repos and extracts UI files
│   │   │   └── snapshot_manager.py ← Saves crawled data to snapshots table
│   │   │
│   │   ├── selectors/           ← Selector analysis tools
│   │   │   ├── detector.py      ← Detects which selectors are broken
│   │   │   ├── analyzer.py      ← Deep analysis with ML feature extraction
│   │   │   ├── classifier.py    ← Classifies selector type (css/xpath/id/class)
│   │   │   ├── matcher.py       ← Tests selectors against HTML (BeautifulSoup)
│   │   │   └── history_tracker.py ← Tracks selector health over time
│   │   │
│   │   ├── frameworks/          ← Test framework detection
│   │   │   ├── detector.py      ← Auto-detects Playwright/Selenium/Cypress
│   │   │   └── frameworks.py    ← Framework-specific selector format hints
│   │   │
│   │   ├── patching/            ← File patching
│   │   │   ├── applier.py       ← Applies validated patches to source files
│   │   │   └── ast_modifier.py  ← Modifies Python AST for precise selector replacement
│   │   │
│   │   └── test_analysis/       ← Test failure analysis
│   │       └── analyzer.py      ← TestFailureAnalyzer: parses traceback + calls LLM
│   │
│   ├── ml/                      ← Machine learning models and inference
│   │   ├── models/
│   │   │   ├── noise_node_detector.py   ← NOISE vs SIGNAL classifier
│   │   │   ├── html_cleaner_scorer.py   ← KEEP vs REMOVE classifier
│   │   │   └── dynamic_id_detector.py   ← STABLE vs DYNAMIC ID classifier
│   │   ├── features/            ← Feature extraction from DOM nodes
│   │   │   ├── dom_features.py  ← DOM structure features (depth, siblings, etc.)
│   │   │   ├── text_features.py ← Text content features (length, word count, etc.)
│   │   │   ├── selector_features.py ← Selector-specific features
│   │   │   └── temporal_features.py ← Time-based features for history tracking
│   │   ├── ranker.py            ← SelectorRanker: scores candidates for ranking
│   │   ├── inference.py         ← Model loading and inference interface
│   │   └── registry.py          ← Model version management
│   │
│   ├── llm/                     ← LLM integration
│   │   ├── router.py            ← FallbackLLMProvider: Ollama → Gemini → OpenAI
│   │   ├── base.py              ← BaseLLMProvider abstract class
│   │   ├── gemini.py            ← GeminiProvider: calls Google Gemini API
│   │   ├── local_llm.py         ← LocalLLMProvider: calls Ollama API
│   │   ├── openai_provider.py   ← OpenAIProvider: calls OpenAI API
│   │   └── parser.py            ← LLMParser: extracts JSON/code from LLM output
│   │
│   ├── rag/                     ← Retrieval-Augmented Generation pipeline
│   │   ├── pipeline.py          ← RAGPipeline: orchestrates embed → store → retrieve
│   │   ├── embedder.py          ← Embedder: converts text to 384-dim vectors
│   │   ├── vector_store.py      ← VectorStore: ChromaDB interface
│   │   ├── retriever.py         ← Retriever: finds similar chunks by vector distance
│   │   ├── context_builder.py   ← ContextBuilder: formats retrieved chunks for LLM
│   │   └── cache.py             ← SemanticCache: Redis cache for repeated queries
│   │
│   ├── agents/                  ← 3-agent local LLM self-healing pipeline
│   │   ├── __init__.py          ← Exports AgentPipeline
│   │   ├── pipeline.py          ← AgentPipeline: orchestrates all 3 agents, saves artifacts
│   │   ├── base.py              ← BaseAgent: call_llm(), save_artifact(), start_timer()
│   │   ├── model_manager.py     ← ModelManager singleton: downloads Mistral via HF Hub,
│   │   │                           loads into memory with transformers, startup_check()
│   │   ├── investigator.py      ← Agent 1: pure DOM analysis (BeautifulSoup, no LLM)
│   │   │                           extracts per-selector context, finds candidate elements
│   │   ├── healer.py            ← Agent 2: calls local Mistral to generate stable selector
│   │   │                           replacements; raises if no model loaded (→ cloud fallback)
│   │   └── validator.py         ← Agent 3: CSS check + retry loop (up to 3×); calls
│   │                               HealerAgent again with validation error as context
│   │
│   ├── services/                ← Service layer (glue between API and core logic)
│   │   ├── analysis_service.py  ← AnalysisService: orchestrates full selector analysis
│   │   └── compare_service.py   ← compare_and_find_broken(): HTML comparison pipeline;
│   │                               tries AgentPipeline first, falls back to cloud LLM
│   │
│   ├── workers/                 ← Celery background task definitions
│   │   ├── celery_app.py        ← Celery configuration (broker, backend, queues)
│   │   ├── ingestion_tasks.py   ← ingest_url, ingest_html, ingest_repo tasks
│   │   ├── analysis_tasks.py    ← analyze_snapshot task
│   │   └── healing_tasks.py     ← heal_selector task
│   │
│   ├── db/                      ← Database layer
│   │   ├── database.py          ← Async engine, session factory, get_db_session()
│   │   ├── models.py            ← 7 SQLAlchemy ORM models (one per table)
│   │   └── repositories/        ← Data access layer (CRUD for each table)
│   │       ├── snapshot_repo.py ← SnapshotRepository
│   │       ├── selector_repo.py ← SelectorRepository
│   │       ├── job_repo.py      ← JobRepository
│   │       ├── patch_repo.py    ← PatchRepository
│   │       ├── chunk_repo.py    ← ChunkRepository
│   │       └── model_repo.py    ← ModelRepository
│   │
│   └── utils/                   ← Shared utilities
│       ├── logging.py           ← Structlog configuration
│       ├── metrics.py           ← Performance metric helpers
│       └── rate_limiter.py      ← API rate limiting
│
├── alembic/                     ← Database schema version control
│   ├── env.py                   ← Alembic configuration
│   └── versions/
│       ├── 001_initial_schema.py     ← Created tbl_ai schema + 7 tables
│       ├── 002_add_missing_columns.py ← Added raw_html, status, framework columns
│       └── 003_varchar_to_uuid.py    ← Converted IDs to native PostgreSQL UUID
│
├── models/                      ← All model files (ML .joblib + LLM weights)
│   ├── noise_node_detector.joblib     ← Binary: trained LightGBM model
│   ├── noise_node_detector_meta.json  ← Metadata: accuracy, features, training date
│   ├── html_cleaner_scorer.joblib
│   ├── html_cleaner_scorer_meta.json
│   ├── dynamic_id_detector.joblib
│   ├── dynamic_id_detector_meta.json
│   ├── mistral-nemo/            ← Mistral Nemo 12B (downloaded by ModelManager on first run)
│   │   ├── config.json          ← Model architecture config
│   │   ├── tokenizer.json       ← Tokenizer vocabulary
│   │   └── model-0000*.safetensors  ← Weight shards (~24 GB total, 5 files)
│   └── mistral-7b/              ← Mistral 7B Instruct (fallback, ~14 GB)
│       └── ...                  ← Same structure as mistral-nemo/
│
├── scripts/                     ← Standalone utility scripts
│   ├── retrain_real_data.py     ← Downloads real HTML, trains all 3 ML models
│   ├── test_full_project.py     ← 51-test integration test suite
│   └── test_real_compare_with_agents.py  ← Real-world agent pipeline test:
│                                    loads TimespPro HTML, runs compare pipeline,
│                                    saves all 7 stage artifacts to data/showcase/
│
├── docs/                        ← All documentation
│   └── client/                  ← Client-facing documentation
│       ├── README.md            ← Index of all docs
│       ├── MASTER_PROJECT_GUIDE.md  ← This document
│       ├── PROJECT_COMPLETE_GUIDE.md ← Previous guide
│       ├── database_schema.md       ← Full DB schema reference
│       └── phase1/ phase2/ phase3/  ← Phase-by-phase delivery docs
│
├── data/                        ← Runtime data (created automatically)
│   ├── chromadb/                ← ChromaDB vector embeddings
│   ├── snapshots/               ← HTML snapshot files (if saved to disk)
│   ├── training/                ← ML training data
│   ├── cache/                   ← Temporary cache files
│   ├── agents/                  ← Per-run agent pipeline artifacts
│   │   └── <run_id>/            ← One folder per compare/selectors call
│   │       ├── 01_investigator_input.json
│   │       ├── 01_investigator_output.json
│   │       ├── 02_healer_input.json
│   │       ├── 02_healer_output.json
│   │       ├── 03_validator_input.json
│   │       ├── 03_validator_output.json
│   │       └── pipeline_result.json
│   └── agent_model_state.json   ← ModelManager state: downloaded/loaded/failed
│
├── logs/                        ← Application logs (created automatically)
│
├── docker-compose.yml           ← 9 Docker service definitions
├── Dockerfile                   ← Instructions to build the API container image
├── .env                         ← Your local environment variables (never commit!)
├── .env.example                 ← Template showing all available settings
└── requirements.txt             ← All Python package dependencies
```

---

# Chapter 6: The Three Core Features

## Feature 1 — Selector Auto-Healing (`POST /heal/sync`)

**What it does:** You give it a broken selector + the current HTML → it gives back a working replacement.

**Real use case:** Your Playwright test fails because `#login-btn` no longer exists. You call `/heal/sync` and get back `[data-testid='login-button']` in under 2 seconds.

**The pipeline (simplified):**
```
Broken selector + HTML
        ↓
  Normalize HTML (remove noise)
        ↓
  Test selector → confirm it's broken
        ↓
  Rule-Based Layer → try pattern-based fixes
        ↓
  LLM Layer → ask AI to find the element
        ↓
  Rank all candidates → pick best one
        ↓
  Validate winner actually works
        ↓
  Return healed selector + confidence
```

---

## Feature 2 — Test Failure Analysis (`POST /test/analyze`)

**What it does:** You paste in a Python test traceback → it explains what went wrong and gives 3 code fix suggestions.

**Real use case:** Your CI pipeline fails. Instead of spending 20 minutes reading stack traces, you paste the error into this endpoint and get a plain-English explanation + ready-to-paste code fixes.

**What it handles:**
- `TimeoutError` — element not found
- `AssertionError` — wrong value on page
- `ConnectionError` — API not responding
- `AttributeError` — accessing None object
- Any Python/Playwright/Selenium exception

**Important:** This endpoint **never modifies files**. It only suggests. You decide what to apply.

---

## Feature 3 — HTML Comparison (`POST /compare/selectors`)

**What it does:** You give it two HTML snapshots (before + after a deployment) → it tells you exactly which selectors broke, why, and what to fix them to.

**Real use case:** Before running your full test suite against a new deployment, you snapshot the page and compare it with the baseline. You get a complete report: "8 selectors changed, here are all the replacements."

**Why this is the most powerful feature:**
- Catches ALL broken selectors at once (not just the ones you know about)
- Auto-discovers elements you didn't think to check
- Shows you the actual HTML code that changed
- Provides AI-generated root cause explanations

---

# Chapter 7: The Healing Pipeline

## The Three Layers — Why All Three Are Needed

### Layer 1: Rule-Based Healing

**Code file:** `src/core/healing/rule_healer.py`

This layer applies simple, fast, deterministic fixes. No AI or ML — just pattern matching.

**Rule 1 — Relax :nth-child**
```python
# Before (brittle): targets 3rd button specifically
"form button:nth-child(3)"

# After rule-based fix: removes position dependency
"form button"
```
Why: If someone inserts a new button before it, `:nth-child(3)` breaks but `button` still works.

**Rule 2 — Strip volatile classes**
```python
# Before (brittle): depends on 3 class names, any could change
"div.container.main-wrapper.v2"

# After rule-based fix: keeps only first class
"div.container"
```
Why: The more classes you depend on, the more likely one changes.

**Speed:** < 5ms  
**Best for:** Simple structural patterns  
**Weakness:** Doesn't understand the semantic meaning of selectors

---

### Layer 2: ML-Based Healing

**Code file:** `src/core/healing/ml_healer.py` and `src/ml/models/`

Uses trained ML models to:
1. Score which elements in the new HTML are likely the target element
2. Predict which candidate selectors are stable and won't break again

The ML models look at 35 features of each DOM node and give a probability score.

**Speed:** 50-200ms  
**Best for:** Complex DOM structures where rules don't apply  
**Weakness:** Depends on having good training data; can miss truly novel patterns

---

### Layer 3: LLM Healing

**Code file:** `src/core/healing/llm_healer.py`

Sends a carefully crafted prompt to an AI language model that includes:
- The broken selector
- HTML context from the old page (where it used to work)
- HTML context from the new page (current state)
- Rules for good selector writing

The LLM "reads" both HTML snippets, understands the semantic meaning ("this was the login button"), finds the same element in the new HTML, and suggests the best selector for it.

**The actual prompt template:**
```
You are an expert test automation engineer specializing in stable UI selectors.

## Task
A DOM selector has BROKEN because the web application's HTML structure changed.
Your job is to analyze the new DOM and generate up to 5 stable replacement selectors.

## Broken Selector
{old_selector}

## Old HTML Context (where selector used to work)
{old_html_context}

## New HTML Context (latest DOM — find the element here)
{new_html_context}

## Rules for Stable Selectors
1. Prefer data-testid, data-cy, aria-* attributes — they rarely change.
2. Use semantic roles (button[type=submit], input[name=email]) over layout classes.
3. Avoid :nth-child unless absolutely necessary.
4. Avoid auto-generated class names (e.g., css-abc123, _3xKyz).
5. Return CSS selectors unless the element is only identifiable via XPath.

## Output Format
Respond ONLY with valid JSON:
{
  "candidates": [
    {"selector": "...", "type": "css|xpath", "confidence": 0.0-1.0, "reasoning": "..."}
  ]
}
```

**Speed:** 500ms - 3 seconds  
**Best for:** Complex cases, semantic understanding, highest quality suggestions

---

### The Candidate Ranker

**Code file:** `src/ml/ranker.py` — `SelectorRanker`

After all three layers produce candidates, the ranker scores every one and picks the best.

**Scoring formula (when no trained ranker model):**
```python
score = llm_confidence  # Start with LLM's stated confidence (0.0-1.0)

# Bonuses for stable attributes
score += 0.40 * has_data_testid   # data-testid is very stable → big bonus
score += 0.30 * has_aria           # aria-label is stable → good bonus
score += 0.20 * has_role           # role attribute is stable → decent bonus
score += 0.15 * has_name           # name attribute is stable → small bonus

# Penalties for unstable patterns
score -= 0.50 * has_dynamic_id    # ID looks auto-generated → big penalty
score -= 0.25 * has_nth_child     # Position-dependent → penalty
score -= 0.10 * (combinators > 2) # Too many > + ~ = fragile path

# If selector matches more than 1 element, halve the score
# (we want unique selectors for test reliability)
if not is_unique:
    score *= 0.5

score = clamp(score, 0.0, 1.0)
```

**Features extracted per candidate:**

| Feature | What it means |
|---------|---------------|
| `has_data_testid` | Does selector use `data-testid`? (most stable possible) |
| `has_aria` | Does selector use `aria-label` or other ARIA attributes? |
| `has_role` | Does selector use `[role=...]`? |
| `has_name` | Does selector use `[name=...]`? (good for form inputs) |
| `has_dynamic_id` | Does the ID look auto-generated (4+ digits, hash)? |
| `has_nth_child` | Does it use position-based pseudo-classes? |
| `is_xpath` | Is it an XPath expression? (starts with / or () |
| `selector_length` | How long is the selector string? (shorter = more stable) |
| `num_attributes` | How many `[attr=value]` constraints? |
| `num_classes` | How many `.class` constraints? |
| `num_ids` | How many `#id` constraints? |
| `num_combinators` | How many ` > + ~` operators? (complex = fragile) |
| `match_count` | How many elements does it find? (1 = ideal) |
| `is_unique` | Does it find exactly 1 element? |
| `llm_confidence` | What confidence did the LLM report? |

---

# Chapter 8: ML Models

## What are "ML Models"?

Machine Learning models are programs that learn patterns from data. Instead of hand-coding rules like "if the element has a script tag, it's noise", we show the model thousands of examples and it learns the pattern automatically.

Our models are saved as `.joblib` files (binary format) and loaded at startup.

## The Three Models

### Model 1 — `NoiseNodeDetector`

**File:** `models/noise_node_detector.joblib`  
**Algorithm:** LightGBM (gradient boosting decision trees)  
**Task:** For each HTML node, is it SIGNAL (useful) or NOISE (should be removed)?

**What "noise" means:**
```html
<!-- NOISE — should be removed -->
<script>gtag('config', 'G-ABC123')</script>
<div style="display:none" aria-hidden="true">hidden content</div>
<img src="tracker.gif" width="1" height="1">
<noscript>Please enable JavaScript</noscript>

<!-- SIGNAL — should be kept -->
<button data-testid="login-submit" type="submit">Sign In</button>
<input aria-label="Email address" type="email">
<nav role="navigation"><a href="/home">Home</a></nav>
```

**Why this matters:** Removing noise from HTML before sending to LLM:
- Reduces token usage (saves money)
- Focuses LLM attention on relevant parts
- Improves suggestion quality

**Training accuracy:** 98.4% on held-out test data

---

### Model 2 — `HtmlCleanerScorer`

**File:** `models/html_cleaner_scorer.joblib`  
**Algorithm:** LightGBM  
**Task:** For each remaining node, should we KEEP it or REMOVE it?

This is more nuanced than noise detection. An element might not be "noise" (it's legitimate content) but still not relevant to UI selector analysis.

```html
<!-- KEEP — relevant to test selectors -->
<form id="login-form">
  <label for="email">Email</label>
  <input id="email" type="email" name="email">
  <button type="submit">Sign In</button>
</form>
<nav><a href="/">Home</a><a href="/about">About</a></nav>

<!-- REMOVE — not relevant to test selectors -->
<p>Welcome to our platform. We offer the best service in the industry.</p>
<div class="hero-image-wrapper"><img src="/banner.jpg" alt="Hero"></div>
<footer><p>© 2026 Company Name</p></footer>
```

**Training accuracy:** 99.2% on held-out test data

---

### Model 3 — `DynamicIdDetector`

**File:** `models/dynamic_id_detector.joblib`  
**Algorithm:** XGBoost  
**Task:** Is this element's ID/class STABLE (safe to use in a selector) or DYNAMIC (auto-generated, will change)?

**Dynamic IDs — DO NOT use in selectors:**
```html
id="1234567890"              ← all numbers
id="css-3kL9x"              ← CSS module hash
id="react-select-5-option-2"  ← framework-generated
id="Button__primary--abc123" ← styled-components hash
class="_3Xy9Mn"              ← CSS module hash (short random string)
```

**Stable IDs — SAFE to use in selectors:**
```html
id="login-form"      ← kebab-case, human-written, descriptive
id="main_nav"        ← snake_case, human-written
id="email-input"     ← descriptive, clearly named by a developer
class="btn-primary"  ← semantic class name
```

**Extra features for ID detection (5 in addition to 35 base):**
- `id_has_digits_ratio` — what fraction of characters are digits
- `id_length` — length of the ID string (very long = likely auto-generated)
- `id_is_hex` — does it look like a hex hash?
- `id_has_double_underscore` — CSS modules pattern (`Button__module`)
- `id_consecutive_digits` — does it have 4+ consecutive digits?

**Training accuracy:** 97.5% on held-out test data

---

## How Models Are Trained

**Script:** `scripts/retrain_real_data.py`

```
Step 1 — Download Real HTML (21 pages from 9 domains)
  - GitHub.com pages
  - Wikipedia articles
  - MDN Web Docs
  - Bootstrap documentation
  - Various login pages
  
Step 2 — Parse Each Page's DOM
  - Use BeautifulSoup to walk every HTML node
  - Extract 35 features per node
  
Step 3 — Label Each Node
  - _label_noise(): NOISE(0) or SIGNAL(1)
    Rules: script/style/noscript → 0 (noise)
           aria-hidden=true → 0 (noise)
           display:none → 0 (noise)
           button/input/a with text → 1 (signal)
           data-testid present → 1 (signal)
           empty div/span → 0 (noise, ambiguous)
           
  - _label_keep(): KEEP(1) or REMOVE(0)
    Rules: interactive tags → 1
           semantic HTML5 → 1
           pure text → 0
           decorative → 0
           
  - _label_dynamic(): DYNAMIC(1) or STABLE(0)
    Rules: 4+ digits in ID → 1 (dynamic)
           hex hash 7+ chars → 1 (dynamic)
           kebab-case ≤25 chars → 0 (stable)
           no 3+ consecutive digits → 0 (stable)
           
Step 4 — Mix Data
  - 60% real HTML from downloaded pages
  - 40% synthetic data (template-generated for rare patterns)
  
Step 5 — Train with Group-K-Fold
  - All nodes from the same domain go in the same fold
  - This prevents "data leakage" (model learning domain quirks, not patterns)
  - 5-fold cross-validation
  
Step 6 — Evaluate
  - Calculate: train accuracy, test accuracy, gap (overfitting check)
  - If gap > 0.05, model might be overfitting
  
Step 7 — Save
  - model.joblib: the trained model binary
  - model_meta.json: accuracy, features, training date, version
```

---

## How Models Are Used At Runtime

```python
# In src/core/processing/normalizer.py

class Normalizer:
    def normalize_with_ml(self, html: str) -> str:
        # Step 1: Parse HTML into nodes
        soup = BeautifulSoup(html, "lxml")
        
        # Step 2: For each node, extract 35 features
        for node in soup.find_all():
            features = extract_features(node)  # [0.0, 1.0, 0.5, ...]
            
            # Step 3: Run through NoiseNodeDetector
            noise_prob = noise_model.predict_proba([features])[0][1]
            if noise_prob > 0.5:
                node.decompose()  # Remove from DOM
        
        # Step 4: Run through HtmlCleanerScorer
        for node in soup.find_all():
            features = extract_features(node)
            keep_prob = cleaner_model.predict_proba([features])[0][1]
            if keep_prob < 0.5:
                node.decompose()  # Remove from DOM
        
        return str(soup)  # Return cleaned HTML
```

---

# Chapter 9: The LLM System

## What is an LLM?

LLM stands for Large Language Model — AI systems like GPT-4, Gemini, and Claude that can understand and generate human-like text. They're also very good at understanding code and HTML structure.

AI-Healer uses LLMs to:
1. **Understand what a broken selector was trying to find** (the intent)
2. **Find the same element in the new HTML** (visual + semantic matching)
3. **Suggest the most stable replacement selector** (with reasoning)
4. **Analyze test failure tracebacks** (root cause analysis)
5. **Explain what changed between two HTML versions** (comparison summary)

## The LLM Provider Architecture — Two Tiers

### Tier 1: 3-Agent Local Pipeline (`src/agents/`)

For `POST /compare/selectors`, the system first tries the **3-agent self-healing pipeline** which uses a locally-loaded Mistral model. See **Chapter 21** for the full deep-dive. If no model is loaded yet (still downloading) or if the pipeline raises, the system automatically falls back to the cloud LLM chain.

### Tier 2: Cloud LLM Fallback (`src/llm/router.py` — `FallbackLLMProvider`)

Used when the agent pipeline is unavailable, and also by `/heal/sync` and `/test/analyze` directly. It tries providers in a fallback chain.

```python
class FallbackLLMProvider:
    def __init__(self):
        self.providers = [
            ("gemini", GeminiProvider(...)),      # Google cloud API (primary)
            ("openai", OpenAIProvider(...)),      # OpenAI API (fallback)
        ]
    
    async def generate_completion(self, prompt: str) -> str:
        for name, provider in self.providers:
            try:
                response = await provider.generate_completion(prompt)
                confidence = self._extract_confidence(response)
                if confidence >= 0.6:
                    return response
            except Exception as exc:
                logger.warning(f"Provider {name} failed: {exc}")
        raise RuntimeError("All LLM providers failed")
```

**Smart confidence check:** The router reads the JSON response and checks the confidence values the LLM reported. If confidence < 0.6, it tries the next provider for a better answer.

## Provider 1: Local Mistral via HuggingFace (Agent Pipeline)

**Code file:** `src/agents/model_manager.py` — `ModelManager`

The `ModelManager` singleton downloads Mistral model weights directly to `./models/` using the `huggingface_hub` library and loads them via `transformers`. **No Ollama required.**

**Model hierarchy (first available wins):**

| Priority | HuggingFace ID | Local dir | Size | VRAM (4-bit) |
|----------|----------------|-----------|------|-------------|
| 1 | `mistralai/Mistral-Nemo-Instruct-2407` | `models/mistral-nemo/` | ~24 GB | ~4 GB |
| 2 | `mistralai/Mistral-7B-Instruct-v0.3` | `models/mistral-7b/` | ~14 GB | ~3.5 GB |

**First-run download:** On container startup, `ModelManager.startup_check()` detects if weight files (`.safetensors`) are missing and downloads them automatically using the `HF_TOKEN` from settings. Download runs in a background thread so the API is immediately usable (falls back to cloud LLM while downloading).

**Loading strategy:**
```python
# Attempt 1: 4-bit quantization (needs bitsandbytes + CUDA) — fits 6 GB VRAM
BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4")

# Attempt 2: float16 (CUDA, no bitsandbytes) — needs ~24 GB VRAM for 12B
dtype=torch.float16, device_map="auto"

# Attempt 3: float32 (CPU, no CUDA) — needs ~48 GB RAM for 12B (impractical)
dtype=torch.float32, device_map="auto"
```

**Inference (async-safe):**
```python
# Dispatches synchronous model.generate() to thread pool so FastAPI
# event loop is never blocked during inference
result = await loop.run_in_executor(None, _generate_sync, model, tokenizer, prompt)
```

```env
# Required .env settings for agent LLM:
HF_TOKEN=hf_...                              # HuggingFace token (gated models need auth)
AGENT_MISTRAL_12B=mistralai/Mistral-Nemo-Instruct-2407
AGENT_MISTRAL_7B=mistralai/Mistral-7B-Instruct-v0.3
AGENT_MAX_RETRIES=3
AGENT_ARTIFACTS_DIR=./data/agents
```

**Speed:** 5-30 seconds per batch of selectors (depends on GPU/quantization)

## Provider 2: Gemini Flash Lite

**Code file:** `src/llm/gemini.py`

Google's Gemini 2.5 Flash Lite model — fast, cheap, and very capable.

```python
class GeminiProvider:
    async def generate_completion(self, prompt: str, **kwargs) -> str:
        import google.generativeai as genai
        genai.configure(api_key=self.api_key)
        
        # IMPORTANT: temperature must go in GenerationConfig, not as a kwarg
        temperature = kwargs.pop("temperature", 0.7)
        generation_config = genai.GenerationConfig(temperature=temperature)
        
        model = genai.GenerativeModel(self.model)  # "gemini-2.5-flash-lite"
        response = await model.generate_content_async(
            prompt, generation_config=generation_config
        )
        return response.text
```

**Why `temperature` needs special handling:** Gemini's API is different from OpenAI's. It requires temperature to be inside a `GenerationConfig` object. If you pass it as a direct argument, you get an error: `"unexpected keyword argument 'temperature'"`. This is a known Gemini SDK quirk.

## Provider 3: OpenAI GPT-4o

**Code file:** `src/llm/openai_provider.py`

Most powerful but most expensive. Used as the final fallback when Ollama and Gemini both fail.

## Parsing LLM Responses

**Code file:** `src/llm/parser.py` — `LLMParser`

LLMs don't always return clean JSON. The parser handles three common formats:

```python
class LLMParser:
    @staticmethod
    def extract_json(text: str) -> dict:
        # Format 1: Markdown code block
        # ```json
        # {"candidates": [...]}
        # ```
        match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
        if match:
            return json.loads(match.group(1))
        
        # Format 2: Raw JSON anywhere in the text
        # "Here are the candidates: {"candidates": [...]}"
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1:
            return json.loads(text[start:end+1])
        
        # Format 3: No JSON found — return None
        return None
```

---

# Chapter 10: RAG Pipeline

## What is RAG?

**RAG = Retrieval-Augmented Generation**

Instead of sending an entire web page's HTML to the LLM (which could be 500KB — very expensive and exceeds context limits), we:
1. **Split** the page into small chunks (512 tokens each)
2. **Embed** each chunk into a vector (384 numbers that represent meaning)
3. **Store** all vectors in ChromaDB
4. **At query time:** Convert query to a vector, find the 5 most similar chunks
5. **Send** only those 5 relevant chunks to the LLM

This makes LLM calls much cheaper and more accurate because the LLM only sees relevant content.

## Step 1: Chunking

**Code file:** `src/core/chunking/hybrid_chunker.py`

The `HybridChunker` picks the right strategy based on file type:

| File Type | Strategy | How it splits |
|-----------|----------|--------------|
| `.html` | `DOMChunker` | Splits by DOM boundaries (forms, sections, navs) |
| `.jsx`, `.tsx` | `ReactChunker` | Splits by React component boundaries |
| Everything else | `SemanticChunker` | Splits by token count with overlap |

**DOMChunker** (most common for our use case):
```python
# A login page might produce these chunks:
Chunk 1: Header/Navigation
  "<header><nav><a href='/'>Home</a><a href='/about'>About</a></nav></header>"
  
Chunk 2: Login Form (the important one)
  "<main><form id='login-form'>
     <input type='email' name='email' placeholder='Email'>
     <input type='password' name='password' placeholder='Password'>
     <button type='submit' data-testid='login-submit'>Sign In</button>
   </form></main>"
   
Chunk 3: Footer
  "<footer><p>© 2026 Company</p></footer>"
```

Each chunk has a `node_type` label: `form`, `nav`, `section`, `table`, etc.

**Why max 512 tokens?** Most LLMs have a context limit. Keeping chunks small ensures we can send multiple relevant chunks without hitting the limit.

## Step 2: Embedding

**Code file:** `src/rag/embedder.py`

Each chunk's text content is converted to a 384-dimensional vector (a list of 384 floating-point numbers) using the `all-MiniLM-L6-v2` sentence transformer model.

```python
from sentence_transformers import SentenceTransformer

model = SentenceTransformer("all-MiniLM-L6-v2")

# This text becomes 384 numbers
vector = model.encode("login submit button form email password")
# → [0.023, -0.41, 0.87, 0.12, -0.33, ...]  (384 numbers total)
```

**Why these specific 384 numbers?** The model was trained to place semantically similar texts close together in this 384-dimensional space. So:
- "login button" and "sign in button" will have very similar vectors
- "login button" and "navigation header" will have very different vectors

This is what enables semantic search — finding relevant content even when the exact words don't match.

## Step 3: Vector Storage (ChromaDB)

**Code file:** `src/rag/vector_store.py`

ChromaDB stores tuples of `(chunk_id, vector, metadata)`:

```python
collection.add(
    ids=["chunk-abc123"],
    embeddings=[[0.023, -0.41, 0.87, ...]],  # 384 numbers
    documents=["<form><input type='email'>..."],  # raw text
    metadatas=[{"url": "https://example.com/login", "node_type": "form"}]
)
```

## Step 4: Retrieval

**Code file:** `src/rag/retriever.py`

When we need context for a broken selector like `#login-btn`:

```python
# 1. Embed the query
query_vector = embed("#login-btn login button")
# → [0.056, -0.39, 0.91, ...]

# 2. Find 5 most similar stored vectors
results = collection.query(
    query_embeddings=[query_vector],
    n_results=5
)
# Returns: the 5 chunks whose vectors are closest to the query vector
# Result: "Login Form" chunk scores 0.92 similarity — very relevant!
```

## Step 5: Context Building

**Code file:** `src/rag/context_builder.py`

The retrieved chunks are formatted into a context string for the LLM:

```
[Chunk 1 - similarity: 0.92 - type: form - url: example.com/login]
<form id="login-form">
  <input type="email" name="email">
  <button data-testid="login-submit" type="submit">Sign In</button>
</form>

[Chunk 2 - similarity: 0.78 - type: nav - url: example.com/login]
<nav><a href="/login" class="active">Login</a></nav>
```

## Semantic Cache

**Code file:** `src/rag/cache.py` — `SemanticCache`

Repeated queries (same broken selector analyzed multiple times) are cached in Redis to avoid re-embedding the same text. TTL: 1 hour.

---

# Chapter 11: HTML Cleaning

## Why HTML Needs Cleaning

A real web page HTML can be 200-500KB and contains:
- Google Analytics tracking scripts
- Facebook Pixel trackers
- Cookie consent banners
- Advertising scripts and divs
- Hidden elements (`display:none`, `visibility:hidden`)
- Decorative SVG icons
- Base64-encoded images
- Long auto-generated IDs that change every build

None of this is useful for selector analysis. Sending it all to an LLM wastes tokens and confuses the AI.

## The Two-Pass Cleaning Pipeline

**Code file:** `src/core/processing/normalizer.py`

### Pass 1 — Rule-Based (always runs, fast)

```python
def normalize(self, html: str) -> str:
    # 1. Remove HTML comments
    html = re.sub(r"<!--.*?-->", "", html, flags=re.DOTALL)
    
    # 2. Remove JSX comments
    html = re.sub(r"\{/\*.*?\*/\}", "", html, flags=re.DOTALL)
    
    # 3. Compress all whitespace to single spaces
    html = re.sub(r"\s+", " ", html)
    
    # 4. Remove empty lines
    html = re.sub(r"\n\s*\n", "\n", html)
    
    return html
```

### Pass 2 — ML-Based (runs when models are available)

```python
def normalize_with_ml(self, html: str) -> str:
    # First, rule-based cleaning
    html = self.normalize(html)
    
    # Then, load and run ML models
    from src.ml.models.noise_node_detector import NoiseNodeDetector
    from src.ml.ml_html_cleaner import MLHtmlCleaner
    
    # Pass 1: Remove noise nodes (scripts, trackers, hidden elements)
    detector = NoiseNodeDetector()
    html = detector.clean(html)
    
    # Pass 2: Keep only selector-relevant nodes
    cleaner = MLHtmlCleaner()
    html = cleaner.clean(html)
    
    return html
```

## Why Raw HTML Is Used for Selector Matching

**Important detail:** In the compare service, we use the ORIGINAL raw HTML for BeautifulSoup selector matching, but the ML-CLEANED HTML for LLM context.

Why? Because the ML cleaner can sometimes strip or alter attributes that the selector depends on. For example, if a selector is `#login-form`, but the cleaner decides the form element should be simplified, it might change the ID. Then `soup.select("#login-form")` returns empty even though the element exists in the real page.

```python
# In compare_service.py:
curr_html_for_llm = _normalize(current_html)   # ML-cleaned → send to LLM
prev_soup = BeautifulSoup(previous_html, "lxml") # RAW → test selectors against
curr_soup = BeautifulSoup(current_html, "lxml")  # RAW → test selectors against
```

---

# Chapter 12: Background Jobs

## Why Background Jobs Are Needed

Some operations take too long to do inside a 30-second HTTP timeout:
- Crawling a URL with Playwright: 5-30 seconds
- Analyzing 100 selectors across a large snapshot: 10-60 seconds
- Healing 50 broken selectors: several minutes

Solution: Dispatch these as background tasks and return a `job_id` immediately. Client polls the job status until it's done.

## How Celery Works

**Celery** is a background job library for Python. It works like a message queue:

```
1. API creates a Job record in the database (status="pending")
2. API sends a "task message" to Redis (the broker)
3. API returns job_id to the client immediately
4. Celery worker (running in a separate container) receives the message from Redis
5. Worker executes the task (could take seconds or minutes)
6. Worker updates the Job record with result or error (status="success" or "failed")
7. Client polls GET /jobs/{job_id} to check status
```

## The Three Worker Queues

**Code file:** `src/workers/celery_app.py`

```python
app.conf.task_routes = {
    "src.workers.ingestion_tasks.*": {"queue": "ingestion"},
    "src.workers.analysis_tasks.*":  {"queue": "analysis"},
    "src.workers.healing_tasks.*":   {"queue": "healing"},
}
```

| Queue | Container | Tasks | Why Separate? |
|-------|-----------|-------|--------------|
| `ingestion` | `worker-ingestion` | Crawl URLs, process repos | Slow network operations shouldn't block analysis |
| `analysis` | `worker-analysis` | Check selectors against snapshots | Analysis is CPU-heavy, needs isolation |
| `healing` | `worker-healing` | Run healing pipeline | Healing is LLM-heavy, needs its own queue |

## Ingestion Task — `ingest_url`

**Code file:** `src/workers/ingestion_tasks.py`

This is the most complex task. Here's what it does step by step:

```python
@celery_app.task(bind=True, max_retries=3)
def ingest_url(self, url: str, ...) -> dict:
    # 1. Update job status to "running"
    _update_job(task_id, status="running")
    
    # 2. Crawl the URL with Playwright
    extractor = Extractor()
    data = await extractor.extract_from_url(url)
    html_content = data["html"]
    
    # 3. Chunk the HTML into semantic pieces
    chunker = HybridChunker()
    chunks = chunker.chunk(html_content, {"url": url})
    
    # 4. Save snapshot to PostgreSQL
    snapshot_id = _save_snapshot(url, html_content)
    
    # 5. Auto-dispatch analysis task
    analyze_snapshot.apply_async(kwargs={"snapshot_id": snapshot_id})
    
    # 6. Update job status to "success"
    _update_job(task_id, status="success", result_json={
        "snapshot_id": snapshot_id,
        "chunk_count": len(chunks)
    })
```

**Deduplication:** Before saving a snapshot, the system calculates a SHA-256 hash of the HTML. If a snapshot with the same URL and hash already exists, it returns the existing one instead of creating a duplicate.

**Auto-retry:** If the task fails (network error, timeout), Celery automatically retries up to 3 times with a 60-second delay between retries.

**`task_acks_late=True`:** This important setting means Celery doesn't tell Redis "I got the task" until the task is fully complete. If the worker crashes mid-task, the task gets re-queued instead of being lost forever.

## Job Status Lifecycle

```
pending      → Task created, waiting for worker to pick it up
processing   → Worker is executing the task right now
success      → Task completed successfully
failed       → Task failed (check error_message field)
```

---

# Chapter 13: Database

## Overview

All 7 tables live in the `tbl_ai` schema in PostgreSQL 16. They use native PostgreSQL UUID type for all primary keys and foreign keys.

## Table 1: `tbl_ai.snapshots`

Stores every page that was crawled.

| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID | Primary key |
| `url` | VARCHAR(1024) | The crawled URL |
| `source_type` | VARCHAR(50) | `url` / `file` / `repo` |
| `dom_hash` | VARCHAR(64) | SHA-256 of the HTML (for deduplication) |
| `raw_html_path` | VARCHAR(1024) | File path if stored on disk |
| `raw_html` | TEXT | Full HTML stored in DB |
| `metadata_json` | JSON | Page title, screenshot, custom data |
| `created_at` | TIMESTAMPTZ | When it was crawled |

**Key design:** `dom_hash` enables deduplication. If you crawl the same URL twice and the page hasn't changed, the hash is the same and a new snapshot is NOT created. The same snapshot_id is returned.

## Table 2: `tbl_ai.selectors`

Tracks every UI selector being monitored.

| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID | Primary key |
| `name` | VARCHAR(255) | Human label: "Login Button" |
| `original_selector` | TEXT | The actual CSS/XPath: `#login-btn` |
| `target_url_pattern` | VARCHAR(1024) | Which URL this belongs to |
| `selector_type` | VARCHAR(50) | `css` / `xpath` / `id` |
| `framework` | VARCHAR(50) | `playwright` / `selenium` / `cypress` |
| `status` | VARCHAR(50) | `unknown` / `healthy` / `broken` |
| `is_active` | BOOLEAN | Soft delete flag |
| `created_at` | TIMESTAMPTZ | Registration timestamp |

## Table 3: `tbl_ai.selector_states`

Historical health record — one row per (selector × snapshot) pair. This is the join table that enables tracking health over time.

| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID | Primary key |
| `selector_id` | UUID | FK → selectors.id |
| `snapshot_id` | UUID | FK → snapshots.id |
| `value` | TEXT | Selector value at analysis time |
| `is_broken` | BOOLEAN | Was it broken in this snapshot? |
| `stability_score` | FLOAT | ML prediction: 0.0 = unstable, 1.0 = stable |
| `breakage_probability` | FLOAT | ML prediction: probability of future breakage |
| `features_json` | JSON | All 35 DOM features used by ML |
| `created_at` | TIMESTAMPTZ | Analysis timestamp |

## Table 4: `tbl_ai.chunks`

DOM chunks stored for RAG. Each snapshot is broken into many chunks.

| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID | Primary key |
| `snapshot_id` | UUID | FK → snapshots.id |
| `chunk_index` | INTEGER | Position in the page (0, 1, 2...) |
| `text_content` | TEXT | Plain text for embedding |
| `html_content` | TEXT | Raw HTML of this chunk |
| `tokens` | INTEGER | Token count (max 512) |
| `node_type` | VARCHAR(100) | `form`, `nav`, `section`, etc. |

**Note:** The text_content is what gets embedded into ChromaDB as a vector. The chunk_id links the PostgreSQL record to the ChromaDB entry.

## Table 5: `tbl_ai.jobs`

Tracks every background Celery task.

| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID | Primary key (also the Celery task_id) |
| `job_type` | VARCHAR(50) | `ingest_url` / `analyze` / `heal` / `train` |
| `status` | VARCHAR(50) | `pending` / `processing` / `success` / `failed` |
| `target_id` | VARCHAR(255) | URL or snapshot_id being processed |
| `result_json` | JSON | Task output (snapshot_id, chunk_count, etc.) |
| `error_message` | TEXT | Exception message if failed |
| `created_at` | TIMESTAMPTZ | When task was queued |
| `updated_at` | TIMESTAMPTZ | Last status change (auto-updates) |

## Table 6: `tbl_ai.patches`

Generated fix proposals for broken selectors.

| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID | Primary key |
| `selector_id` | UUID | FK → selectors.id |
| `job_id` | UUID | FK → jobs.id (optional) |
| `old_value` | TEXT | The broken selector: `#login-btn` |
| `new_value` | TEXT | The replacement: `[data-testid='login-button']` |
| `strategy` | VARCHAR(50) | `rule` / `ml` / `llm` |
| `confidence` | FLOAT | 0.0-1.0 confidence in the fix |
| `status` | VARCHAR(50) | `proposed` / `validated` / `rejected` |
| `validation_diff` | TEXT | Unified diff when applied to file |
| `created_at` | TIMESTAMPTZ | When fix was generated |

**Lifecycle:** `proposed` → (QA engineer reviews) → `validated` (fix applied to test file) or `rejected`

## Table 7: `tbl_ai.model_registry`

Registry of trained ML models with their performance metrics.

| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID | Primary key |
| `model_name` | VARCHAR(100) | `noise_node_detector` / `html_cleaner_scorer` / `dynamic_id_detector` |
| `version` | VARCHAR(50) | `1.0.0` |
| `is_active` | BOOLEAN | Which version is currently being used |
| `metrics_json` | JSON | Accuracy, AUC, train/test gap |
| `file_path` | VARCHAR(1024) | Path to .joblib file |
| `created_at` | TIMESTAMPTZ | Training date |

## Database Architecture Decisions

**Why PostgreSQL over SQLite:**
- PostgreSQL supports concurrent reads/writes (SQLite has lock issues)
- Native UUID type (faster than VARCHAR(36) for joins)
- Schema isolation with `tbl_ai` namespace
- Production-ready with proper ACID transactions

**Why `tbl_ai` schema:**
- All tables in one schema = clean separation from any other services sharing the database
- Easy to backup/restore just the AI-Healer data
- Easy to drop all tables: `DROP SCHEMA tbl_ai CASCADE`

**Why asyncpg driver:**
- Pure-async PostgreSQL driver
- No thread blocking — critical for FastAPI's async event loop
- 3x faster than psycopg2 for concurrent connections

## Alembic Migrations

**What Alembic does:** Tracks changes to the database schema over time, like Git for your database.

```
Migration 001 — Initial Schema
  Created: tbl_ai schema
  Created: snapshots, selectors, selector_states, chunks, jobs, patches, model_registry
  
Migration 002 — Add Missing Columns
  Added: snapshots.raw_html (TEXT) — store full HTML in DB
  Added: selectors.original_selector (TEXT) — the actual selector value
  Added: selectors.status (VARCHAR) — health status tracking
  Added: selectors.framework (VARCHAR) — which test framework
  
Migration 003 — Convert to Native UUID
  Changed: All id/FK columns from VARCHAR(36) → native PostgreSQL UUID type
  Why: UUID type is more efficient for indexing and joins
```

Run migrations:
```bash
docker exec ai-healer-api-1 alembic upgrade head    # Apply all pending
docker exec ai-healer-api-1 alembic current         # Check current version
docker exec ai-healer-api-1 alembic downgrade -1    # Roll back one version
```

---

# Chapter 14: All 16 API Endpoints

Base URL: `http://localhost:8000/api/v1`  
Interactive testing: `http://localhost:8000/docs`

---

## `GET /health/`

**Purpose:** Verify the API is running.  
**Returns:** Simple `{"status": "ok"}`  
**Used by:** Docker health checks, load balancers, monitoring systems

```bash
curl http://localhost:8000/api/v1/health/
# → {"status": "ok"}
```

---

## `GET /config/`

**Purpose:** See active configuration. All secret values (API keys, passwords) are masked.  
**Returns:** All config settings visible  
**Used by:** Debugging which LLM is configured, verifying thresholds

```bash
curl http://localhost:8000/api/v1/config/
```

```json
{
  "app_name": "AI-Healer",
  "llm_provider": "gemini",
  "llm_provider_priority": ["local", "gemini", "openai"],
  "gemini_model": "gemini-2.5-flash-lite",
  "heal_confidence_threshold": 0.75,
  "max_heal_candidates": 10
}
```

---

## `POST /ingest/url`

**Purpose:** Crawl a web page with Playwright and store its HTML as a snapshot.  
**Returns:** `job_id` immediately. Use `GET /jobs/{job_id}` to track progress.  
**How it works:** Celery picks up the job, Playwright launches headless Chrome, renders the page (executes JavaScript), captures full DOM, stores in DB and ChromaDB.

```bash
curl -X POST http://localhost:8000/api/v1/ingest/url \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com/login"}'
```

```json
{"job_id": "abc123", "status": "pending", "message": "Ingestion job queued"}
```

**Wait for completion:**
```bash
curl http://localhost:8000/api/v1/jobs/abc123
# → {"status": "success", "result_json": {"snapshot_id": "xyz789", "chunk_count": 14}}
```

---

## `POST /ingest/repo`

**Purpose:** Process a local code repository. Scans for HTML/JSX/TSX/Vue files, extracts selectors.  
**Returns:** `job_id`

```bash
curl -X POST http://localhost:8000/api/v1/ingest/repo \
  -d '{"repo_path": "/path/to/my-app/src"}'
```

---

## `GET /jobs/`

**Purpose:** List all background jobs.  
**Returns:** Array of job objects with status

```bash
curl http://localhost:8000/api/v1/jobs/
```

```json
[
  {"id": "abc123", "job_type": "ingest_url", "status": "success", "created_at": "..."},
  {"id": "def456", "job_type": "analyze", "status": "pending", "created_at": "..."}
]
```

Status values: `pending` → `processing` → `success` or `failed`

---

## `GET /jobs/{job_id}`

**Purpose:** Check one specific job.  
**Returns:** Full job record including `result_json` on success or `error_message` on failure.

```bash
curl http://localhost:8000/api/v1/jobs/abc123
```

```json
{
  "id": "abc123",
  "job_type": "ingest_url",
  "status": "success",
  "result_json": {"snapshot_id": "xyz789", "chunk_count": 14},
  "error_message": null
}
```

---

## `GET /snapshots/`

**Purpose:** List all stored DOM snapshots.

```bash
curl http://localhost:8000/api/v1/snapshots/
```

```json
[{
  "id": "xyz789",
  "url": "https://example.com/login",
  "dom_hash": "431808a4...",
  "created_at": "2026-06-15T08:23:29Z"
}]
```

The `dom_hash` tells you if the page has changed — same hash = no change.

---

## `GET /snapshots/{snapshot_id}`

**Purpose:** Get one snapshot by ID.  
**Returns:** Full snapshot record including metadata.

---

## `GET /selectors/`

**Purpose:** List all tracked selectors with current health status.

```bash
curl http://localhost:8000/api/v1/selectors/
```

```json
[{
  "name": "Login Submit Button",
  "original_selector": "#login-btn",
  "selector_type": "css",
  "framework": "playwright",
  "status": "broken"
}]
```

---

## `POST /analyze/`

**Purpose:** Analyze a snapshot — test every registered selector against it and update their health status.  
**Returns:** `job_id` (analysis runs in background)

```bash
curl -X POST http://localhost:8000/api/v1/analyze/ \
  -d '{"snapshot_id": "xyz789"}'
```

This triggers the analysis worker to check every selector in `tbl_ai.selectors` against this snapshot. Results stored in `tbl_ai.selector_states`.

---

## `POST /heal/sync` ⭐ Primary Feature

**Purpose:** Heal broken selectors synchronously — returns result immediately.  
**Returns:** Healed selectors with confidence scores (200ms - 3s)

```bash
curl -X POST http://localhost:8000/api/v1/heal/sync \
  -H "Content-Type: application/json" \
  -d '{
    "html": "<html>...(full page HTML)...</html>",
    "url": "https://example.com/login",
    "selectors": [
      {"selector": "#login-btn", "selector_type": "css", "framework": "playwright"}
    ]
  }'
```

```json
{
  "url": "https://example.com/login",
  "selectors_analyzed": 1,
  "selectors_healed": 1,
  "selectors_failed": 0,
  "results": [{
    "original_selector": "#login-btn",
    "new_selector": "[data-testid='login-button']",
    "confidence": 0.97,
    "strategy": "llm",
    "is_broken": true,
    "was_healed": true,
    "reasoning": "Found login button via stable data-testid attribute"
  }],
  "file_patch_applied": false
}
```

**Optional — apply fix to file:**
```json
{
  "html": "...",
  "selectors": [...],
  "apply_to_file": "/app/tests/test_login.py"
}
```

If `apply_to_file` is set, the system will replace the old selector string with the new one directly in your test file.

---

## `POST /heal/`

**Purpose:** Async version of healing — dispatches as background job.  
**Returns:** `job_id`  
**When to use:** Healing many selectors at once, or when you don't need the result immediately.

---

## `GET /selectors/{id}/patches`

**Purpose:** Get all generated fix proposals for a specific selector.

```bash
curl http://localhost:8000/api/v1/selectors/b1c2d3/patches
```

```json
[{
  "old_value": "#login-btn",
  "new_value": "[data-testid='login-button']",
  "confidence": 0.97,
  "strategy": "llm",
  "status": "proposed"
}]
```

---

## `POST /validate/`

**Purpose:** Apply a proposed patch to a test file on disk.  
**⚠️ This is the ONLY endpoint that writes to files.** All other endpoints are read-only.

```bash
curl -X POST http://localhost:8000/api/v1/validate/ \
  -d '{"patch_id": "p123", "file_path": "/app/tests/test_login.py"}'
```

```json
{
  "status": "validated",
  "diff": "--- original\n+++ patched\n- page.click('#login-btn')\n+ page.click(\"[data-testid='login-button']\")"
}
```

---

## `GET /search/`

**Purpose:** Semantic vector search across all stored DOM chunks.  
**Returns:** Chunks most similar to your query, ranked by similarity score.

```bash
curl "http://localhost:8000/api/v1/search/?q=login+submit+button&limit=5"
```

```json
{
  "query": "login submit button",
  "results": [{
    "chunk_id": "ch123",
    "url": "https://example.com/login",
    "similarity": 0.92,
    "node_type": "form",
    "text_preview": "<form><button data-testid='login-submit'>Sign In</button></form>"
  }]
}
```

**How it works:** Your text query is converted to a 384-dimensional vector. ChromaDB finds the 5 stored chunks whose vectors are most similar (closest in 384-dimensional space). Returns them ranked by cosine similarity score.

---

## `POST /test/analyze` ⭐ Test Failure Analysis

**Purpose:** Analyze a failing Python test and get root cause + fix suggestions.  
**Returns:** Failure type, explanation, 3 ranked fix suggestions with code diffs.  
**Never modifies files.**

```bash
curl -X POST http://localhost:8000/api/v1/test/analyze \
  -H "Content-Type: application/json" \
  -d '{
    "traceback": "Traceback (most recent call last):\n  File \"tests/test_login.py\", line 24...\nTimeoutError: 30000ms exceeded",
    "test_code": "def test_login(page):\n    page.goto(url)\n    page.click(\"#login-btn\")",
    "test_name": "test_login",
    "framework": "playwright"
  }'
```

```json
{
  "failure_type": "TimeoutError",
  "failure_summary": "Login button not found in DOM within 30 seconds",
  "root_cause_analysis": "Selector '#login-btn' timed out. The ID 'login-btn' no longer exists in the HTML. The button may have been renamed or replaced with a data-testid attribute.",
  "framework_detected": "playwright",
  "failed_line": "page.click('#login-btn')",
  "failed_at": "tests/test_login.py:24",
  "api_issue_detected": false,
  "suggestions": [
    {
      "title": "Update the selector to use data-testid",
      "root_cause": "Button ID renamed during refactor",
      "fix_description": "Replace ID-based selector with stable data-testid attribute",
      "code_diff": "- page.click('#login-btn')\n+ page.click(\"[data-testid='login-submit']\")",
      "confidence": 0.9,
      "fix_type": "code",
      "affects_lines": [24]
    }
  ]
}
```

---

## `POST /compare/selectors` ⭐ HTML Comparison

**Purpose:** Compare two HTML snapshots and find all broken selectors with AI explanations.  
**Returns:** Per-selector report with root cause, code snippets, and replacement suggestions.  
**Best for:** Pre-deployment check to catch all broken selectors at once.

```bash
curl -X POST http://localhost:8000/api/v1/compare/selectors \
  -H "Content-Type: application/json" \
  -d '{
    "previous_html": "<html>...(baseline HTML)...</html>",
    "current_html": "<html>...(current HTML)...</html>",
    "selectors": [
      {"name": "login-btn", "selector": "#login-btn", "selector_type": "css"},
      {"name": "email-field", "selector": "[data-testid=email-field]"}
    ],
    "url": "https://example.com/login",
    "framework": "playwright",
    "auto_discover": true
  }'
```

```json
{
  "total_checked": 6,
  "broken_count": 2,
  "healthy_count": 4,
  "results": [
    {
      "name": "login-btn",
      "original_selector": "#login-btn",
      "is_broken": true,
      "root_cause": "id renamed",
      "reason": "Element found in previous HTML but not in current HTML",
      "suggested_selector": "[data-testid='login-button']",
      "confidence": 0.97,
      "previous_element_html": "<button id='login-btn' type='submit'>Sign In</button>",
      "current_best_match_html": "<button data-testid='login-button' type='submit'>Sign In</button>",
      "previous_working_code": "<button id='login-btn' class='btn-primary' type='submit'>Sign In</button>",
      "current_broken_code": "<button data-testid='login-button' class='btn btn-primary' type='submit'>Sign In</button>",
      "suggested_code": "<button data-testid='login-button' class='btn btn-primary' type='submit'>Sign In</button>",
      "source": "explicit"
    },
    {
      "name": "email-field",
      "original_selector": "[data-testid=email-field]",
      "is_broken": false,
      "reason": "Selector still matches the DOM",
      "confidence": 1.0,
      "source": "explicit"
    }
  ],
  "ai_summary": "Login form has been restructured. Element IDs replaced with data-testid attributes for better testability.",
  "html_change_summary": "Removed IDs: login-btn | Added test attributes: data-testid=login-button, data-testid=login-form"
}
```

**`auto_discover: true` explained:** The engine scans `previous_html` for important elements (interactive elements, elements with `data-testid`, semantic elements) and checks ALL of them in `current_html` — even if you didn't list them in `selectors[]`. This catches breakages you didn't know to check for.

---

## `GET /report/{run_id}`

**Purpose:** Get an aggregated health report for a specific test run or analysis batch.  
**Returns:** Summary of healthy vs broken selectors, trends.

---

## `GET /models/{id}` and `GET /models/active/{name}`

**Purpose:** View ML model registry entries.  
**`/models/active/{name}`** returns the currently active version of a specific model (e.g., `noise_node_detector`).

---

## `GET /chunks/snapshot/{id}` and `GET /chunks/{id}`

**Purpose:** View the DOM chunks created from a snapshot. Useful for debugging RAG retrieval quality.

---

# Chapter 15: Key Source Files

## `src/main.py` — The Application Entry Point

```python
# 1. Settings are loaded from .env
settings = get_settings()
settings.ensure_directories()  # Create data/, logs/, models/ if missing

# 2. App lifecycle
@asynccontextmanager
async def lifespan(app):
    # STARTUP: Create any missing DB tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    # SHUTDOWN: log it
    logger.info("ai_healer_shutdown")

# 3. Create FastAPI app
app = FastAPI(
    title="AI-Healer",
    docs_url="/docs",     # Swagger UI
    redoc_url="/redoc",   # ReDoc
    lifespan=lifespan,
)

# 4. CORS: Allow any origin (development mode)
app.add_middleware(CORSMiddleware, allow_origins=["*"], ...)

# 5. Request logging middleware
@app.middleware("http")
async def request_logging_middleware(request, call_next):
    start_time = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start_time) * 1000
    logger.info("request_completed", status=response.status_code, ms=duration_ms)
    return response

# 6. Register all 16 routers
app.include_router(api_router, prefix="/api/v1")
```

## `src/config.py` — Settings System

```python
class Settings(BaseSettings):
    # Pydantic reads these from .env file or environment variables
    DATABASE_URL: str = "postgresql+asyncpg://ai_healer:..."
    GEMINI_API_KEY: Optional[SecretStr] = None  # SecretStr = never printed in logs
    HEAL_CONFIDENCE_THRESHOLD: float = 0.75
    
    # Custom validators handle special cases
    @field_validator("DEBUG", mode="before")
    def parse_debug(cls, v):
        # Accept: true/false/1/0/yes/no/on/off/dev/prod
        if str(v).lower() in {"1", "true", "yes", "on", "dev"}:
            return True
        return False
    
    # Derived properties (computed from other settings)
    @property
    def models_path(self) -> Path:
        return Path(self.ML_MODELS_DIR)

# Singleton: settings loaded once, reused everywhere
_settings = None
def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
```

## `src/db/database.py` — Database Connection

```python
# Create async engine — pool_pre_ping=True re-validates connections before use
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,  # In debug mode, log all SQL queries
    pool_pre_ping=True,   # Check connection health before each query
)

# Session factory — expire_on_commit=False means objects stay usable after commit
async_session_maker = async_sessionmaker(
    bind=engine,
    expire_on_commit=False,
)

# FastAPI dependency — provides a DB session for each request
async def get_db_session():
    async with async_session_maker() as session:
        try:
            yield session  # Request handler gets this session
        finally:
            await session.close()  # Always close, even if error occurred
```

## `src/core/healing/llm_healer.py` — LLM Healing

```python
HEAL_PROMPT_TEMPLATE = """
You are an expert test automation engineer...

## Broken Selector
{old_selector}

## Old HTML Context
{old_html_context}

## New HTML Context  
{new_html_context}

## Rules
1. Prefer data-testid, aria-* attributes
2. Avoid auto-generated class names
3. Return CSS unless XPath is necessary

Respond ONLY with JSON:
{"candidates": [{"selector": "...", "confidence": 0.0-1.0, "reasoning": "..."}]}
"""

class LLMHealer:
    async def generate_candidates_async(self, old_selector, old_html, new_html):
        prompt = HEAL_PROMPT_TEMPLATE.format(
            old_selector=old_selector,
            old_html_context=old_html[:2000],  # Limit to 2000 chars to save tokens
            new_html_context=new_html[:3000],   # New HTML gets more space (3000 chars)
        )
        
        provider = get_llm_provider()  # Returns FallbackLLMProvider
        raw_response = await provider.generate_completion(prompt)
        
        # Parse JSON from response
        candidates = self._parse_response(raw_response, old_selector)
        return candidates
    
    def _parse_response(self, raw, old_selector):
        data = self.parser.extract_json(raw)
        if not data:
            return self._regex_fallback(raw)  # Last resort
        
        results = []
        for item in data.get("candidates", []):
            sel = item.get("selector", "").strip()
            if sel and sel != old_selector:  # Skip empty and unchanged
                results.append({
                    "new_selector": sel,
                    "strategy": "llm",
                    "confidence": float(item.get("confidence", 0.6)),
                    "reasoning": item.get("reasoning", ""),
                })
        return results
```

## `src/llm/router.py` — LLM Fallback Chain

```python
class FallbackLLMProvider:
    def __init__(self):
        self.providers = [
            ("ollama", LocalLLMProvider(...)),   # Try first: local, free
            ("gemini", GeminiProvider(...)),     # Try second: fast, cheap
            ("openai", OpenAIProvider(...)),     # Try last: expensive, reliable
        ]
    
    async def generate_completion(self, prompt: str) -> str:
        for name, provider in self.providers:
            try:
                response = await provider.generate_completion(prompt)
                
                # Smart fallback: check if response has good confidence
                confidence = self._extract_confidence(response)
                if confidence >= 0.6:
                    return response  # Good enough — use it
                    
                # Low confidence — try next provider for better answer
                    
            except Exception:
                pass  # Provider failed — try next one
        
        raise RuntimeError("All LLM providers failed")
    
    def _extract_confidence(self, response: str) -> float:
        """Extract confidence value from LLM's JSON response."""
        try:
            data = json.loads(response[response.find("{"):response.rfind("}")+1])
            candidates = data.get("candidates", [])
            values = [item.get("confidence", 0) for item in candidates]
            return max(values) if values else 0.6
        except:
            return 0.6 if response.strip() else 0.0
```

## `src/agents/model_manager.py` — Local Model Download & Load

```python
class ModelManager:
    """Singleton. Downloads Mistral via HuggingFace Hub, loads with transformers."""

    async def startup_check(self) -> None:
        complete = self._find_complete_models()  # checks config.json + .safetensors
        if complete:
            # Load best available model in background thread (non-blocking)
            threading.Thread(target=self._load_model_thread, args=(complete[0],)).start()
        else:
            # Download 7B first (smaller, usable sooner), then 12B
            for spec in reversed(PREFERRED_MODELS):
                threading.Thread(target=self._download_and_load_thread, args=(spec,)).start()

    def _is_complete(self, spec: dict) -> bool:
        path = self._model_local_path(spec)
        if not (path / "config.json").exists():
            return False
        # Requires actual weight files — config.json alone = interrupted download
        return any(path.glob("*.safetensors")) or (path / "model.safetensors.index.json").exists()

    def _download_model(self, spec: dict) -> bool:
        token = settings.HF_TOKEN.get_secret_value() if settings.HF_TOKEN else None
        snapshot_download(
            repo_id=spec["hf_id"],
            local_dir=str(local_path),
            local_dir_use_symlinks=False,
            ignore_patterns=["*.bin", "*.pt"],  # prefer safetensors format
            token=token,                          # required for gated Mistral models
        )
```

## `src/agents/pipeline.py` — AgentPipeline Orchestrator

```python
class AgentPipeline:
    async def run(self, broken_results, prev_html, curr_html, url, framework) -> dict:
        # Stage 1 — Investigate (pure DOM, no LLM, always runs)
        investigator_output = await InvestigatorAgent(run_id).run(...)

        # Stage 2 — Heal (local Mistral; RAISES if no model loaded → compare_service catches it)
        healer_output = await HealerAgent(run_id).run(...)

        # Stage 3 — Validate (BS4 CSS check + up to 3 retries per selector)
        validator_output = await ValidatorAgent(run_id).run(...)

        # All 7 artifacts saved to data/agents/<run_id>/
        return {
            "result_updates": [...],        # merged back into compare response
            "ai_summary": "...",
            "run_id": run_id,
            "artifacts_dir": str(artifacts_dir),
            "validation_summary": {...},
        }
```

## `src/ml/ranker.py` — Candidate Scoring

```python
class SelectorRanker:
    def rank(self, candidates: list, dom_html: str) -> list:
        scored = []
        for candidate in candidates:
            # Extract 15 features about this selector
            features = self.extract_features(candidate, dom_html)
            
            # Score it (using trained model or rule-based fallback)
            score = self._score_features(features)
            
            candidate["final_score"] = score
            scored.append(candidate)
        
        # Sort highest score first
        return sorted(scored, key=lambda x: x["final_score"], reverse=True)
    
    def _rule_score(self, features: dict) -> float:
        """Score without a trained model using expert rules."""
        score = features["llm_confidence"]
        
        # Bonuses for stable attributes
        score += 0.40 * features["has_data_testid"]  # Best possible selector
        score += 0.30 * features["has_aria"]          # Very stable
        score += 0.20 * features["has_role"]          # Stable
        score += 0.15 * features["has_name"]          # Good for inputs
        
        # Penalties for fragile patterns
        score -= 0.50 * features["has_dynamic_id"]   # Auto-generated = will break
        score -= 0.25 * features["has_nth_child"]    # Position-dependent = fragile
        
        # If matches multiple elements, it's not precise enough
        if not features["is_unique"]:
            score *= 0.5
        
        return max(0.0, min(1.0, score))  # Clamp to [0, 1]
```

---

# Chapter 16: Docker

## The 9 Services

```yaml
# docker-compose.yml

services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: ai_healer
      POSTGRES_USER: ai_healer
      POSTGRES_PASSWORD: ai_healer_pass
    ports:
      - "5432:5432"
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: pg_isready -U ai_healer -d ai_healer
```

```
SERVICE          → PORT  → WHAT IT IS
─────────────────────────────────────────────────────────────
db               → 5432  → PostgreSQL 16 database server
pgadmin          → 5050  → Web UI to browse the database
redis            → 6379  → Task queue + cache
api              → 8000  → The FastAPI application
worker-ingestion → —     → Celery: crawls URLs
worker-analysis  → —     → Celery: analyzes selectors
worker-healing   → —     → Celery: runs healing pipeline
beat             → —     → Celery scheduler (periodic tasks)
flower           → 5555  → Celery worker dashboard
```

## Docker Named Volumes

Named volumes are managed by Docker and persist data even when containers restart or are removed.

```
Volume Name              → Contents
─────────────────────────────────────────────────────────────
postgres_data            → All database tables and data
redis_data               → Redis persistence (optional)
ai_healer_data           → ChromaDB embeddings, snapshots
ai_healer_models         → ML .joblib files + Mistral weight files
pgadmin_data             → pgAdmin configuration/connections
playwright_browsers      → Downloaded Chromium browser
```

**`ai_healer_models` holds two types of models:**

| Path inside volume | What it is | Size |
|-------------------|------------|------|
| `*.joblib` | LightGBM/XGBoost models (3 files) | < 10 MB total |
| `mistral-nemo/*.safetensors` | Mistral Nemo 12B weights | ~24 GB |
| `mistral-7b/*.safetensors` | Mistral 7B Instruct weights | ~14 GB |

**Mistral models download automatically** on first container run via `ModelManager.startup_check()` using the `HF_TOKEN` from `.env`. You do NOT need to copy them manually — they are downloaded directly inside the container into the Docker volume.

**If you retrain ML .joblib models locally**, you MUST copy them into the container:

```bash
docker cp models/noise_node_detector.joblib ai-healer-api-1:/app/models/
docker cp models/noise_node_detector_meta.json ai-healer-api-1:/app/models/
docker cp models/html_cleaner_scorer.joblib ai-healer-api-1:/app/models/
docker cp models/html_cleaner_scorer_meta.json ai-healer-api-1:/app/models/
docker cp models/dynamic_id_detector.joblib ai-healer-api-1:/app/models/
docker cp models/dynamic_id_detector_meta.json ai-healer-api-1:/app/models/
```

**Monitor Mistral download progress:**
```bash
docker compose logs -f api | grep ModelManager
# [ModelManager] Downloading Mistral Nemo 12B → models/mistral-nemo/
# [ModelManager] Download complete: Mistral Nemo 12B (1800s)
# [ModelManager] Mistral Nemo 12B loaded and ready
```

## Common Docker Commands

```bash
# Start all 9 services
docker compose up -d

# Check everything is running
docker compose ps

# View API logs in real time
docker logs ai-healer-api-1 -f

# View worker logs
docker logs ai-healer-worker-healing-1 -f

# Restart one service after code change
docker compose restart api

# Rebuild API image after code changes
docker compose up -d --build api

# Run database migrations
docker exec ai-healer-api-1 alembic upgrade head

# Access PostgreSQL directly
docker exec -it ai-healer-db-1 psql -U ai_healer -d ai_healer

# Retrain ML models (needs project venv, not system Python)
D:/AI-Healer/.venv/Scripts/python.exe scripts/retrain_real_data.py
```

---

# Chapter 17: Configuration

Every setting in `.env` explained:

```env
# ══════════════════════════════════════════════════════════
# APPLICATION
# ══════════════════════════════════════════════════════════
APP_NAME=AI-Healer
APP_VERSION=0.1.0
DEBUG=false
# DEBUG=true enables: verbose SQL logging, hot-reload, detailed error pages

# ══════════════════════════════════════════════════════════
# DATABASE
# ══════════════════════════════════════════════════════════
DATABASE_URL=postgresql+asyncpg://ai_healer:ai_healer_pass@db:5432/ai_healer
# Format: driver://user:password@host:port/dbname
# "db" = Docker service name (auto-resolves to the PostgreSQL container's IP)
# asyncpg = async PostgreSQL driver (required for FastAPI's async event loop)

# ══════════════════════════════════════════════════════════
# REDIS
# ══════════════════════════════════════════════════════════
REDIS_URL=redis://redis:6379/0
# DB 0 = general app cache (semantic cache, rate limiting)

CELERY_BROKER_URL=redis://redis:6379/1
# DB 1 = Celery task queue (task messages go here)

CELERY_RESULT_BACKEND=redis://redis:6379/2
# DB 2 = Celery result store (task results stored here)
# Using separate DB numbers prevents key collisions

REDIS_CACHE_TTL=3600
# Cache time-to-live in seconds (1 hour = 3600)

# ══════════════════════════════════════════════════════════
# LLM PROVIDERS
# ══════════════════════════════════════════════════════════
LLM_PROVIDER=local
# Which provider to try first: local | gemini | openai

LLM_PROVIDER_PRIORITY=["local","gemini","openai"]
# Order to try providers (JSON array or comma-separated)
# Change to ["gemini","openai"] if you don't have Ollama running

HF_TOKEN=hf_your_token_here
# HuggingFace token — REQUIRED for downloading gated Mistral models
# Get from: huggingface.co → Settings → Access Tokens → New token (read permission)
# Without this, ModelManager download will fail with 401 Unauthorized
# Format: hf_xxxxxxxxxxxxxxxxxxxx

GEMINI_API_KEY=your_gemini_api_key_here
# Get from: console.cloud.google.com → AI Studio → API Keys

GEMINI_MODEL=gemini-2.5-flash-lite
# Fast and cheap model. Alternatives: gemini-1.5-pro (smarter but slower)

OPENAI_API_KEY=your_openai_api_key_here
# Get from: platform.openai.com → API Keys

OPENAI_MODEL=gpt-4o
# Most powerful OpenAI model

OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5-coder:3b
# Must pull model first: ollama pull qwen2.5-coder:3b
# This model is specialized for code/HTML understanding

# ══════════════════════════════════════════════════════════
# ML MODELS
# ══════════════════════════════════════════════════════════
ML_MODELS_DIR=./models
MODEL_DIR=./models
# Directory where .joblib files are stored

EMBEDDING_MODEL=all-MiniLM-L6-v2
# Sentence transformer model for creating vector embeddings
# 384 dimensions, runs on CPU, very fast

EMBEDDING_DIMENSION=384
# Must match the model's output dimension (all-MiniLM = 384)

EMBEDDING_BATCH_SIZE=64
# How many texts to embed at once

# ══════════════════════════════════════════════════════════
# LOCAL LLM (for GPU systems)
# ══════════════════════════════════════════════════════════
LOCAL_LLM_MODEL=Qwen/Qwen2.5-Coder-3B-Instruct
LOCAL_LLM_DEVICE=cuda
# cuda = GPU, cpu = CPU only
LOCAL_LLM_QUANTIZE=4bit
# 4-bit quantization: fits 3B model in 6GB VRAM
LOCAL_LLM_MAX_TOKENS=2048

# ══════════════════════════════════════════════════════════
# VECTOR DATABASE (ChromaDB)
# ══════════════════════════════════════════════════════════
CHROMA_PERSIST_DIR=./data/chromadb
# Where ChromaDB stores vector embeddings

# ══════════════════════════════════════════════════════════
# CHUNKING
# ══════════════════════════════════════════════════════════
MAX_CHUNK_TOKENS=512
# Maximum tokens per DOM chunk (512 = good balance of context vs cost)

CHUNK_OVERLAP_TOKENS=64
# Overlap between consecutive chunks (prevents losing context at boundaries)

MAX_RAG_CONTEXT_TOKENS=3072
# Maximum tokens to include in LLM context from RAG retrieval

# ══════════════════════════════════════════════════════════
# HEALING
# ══════════════════════════════════════════════════════════
HEAL_CONFIDENCE_THRESHOLD=0.75
# Below this score = "proposed" status (flagged for human review)
# Above this score = high confidence fix
# Range: 0.0 to 1.0

MAX_HEAL_CANDIDATES=10
# Maximum number of candidates to generate per broken selector

# ══════════════════════════════════════════════════════════
# SCRAPING
# ══════════════════════════════════════════════════════════
PLAYWRIGHT_TIMEOUT_MS=30000
# How long to wait for page to load (30 seconds)
# Increase for slow pages: 60000

MAX_HTML_FILE_SIZE_MB=100
# Maximum HTML file size to process

# ══════════════════════════════════════════════════════════
# AGENT PIPELINE (3-agent local LLM healing)
# ══════════════════════════════════════════════════════════
AGENT_MISTRAL_12B=mistralai/Mistral-Nemo-Instruct-2407
# Primary HuggingFace model ID for agent healing (Mistral Nemo 12B)

AGENT_MISTRAL_7B=mistralai/Mistral-7B-Instruct-v0.3
# Fallback model if 12B download fails or VRAM is insufficient

AGENT_MAX_RETRIES=3
# How many times ValidatorAgent re-calls HealerAgent if selector validation fails

AGENT_ARTIFACTS_DIR=./data/agents
# Root directory for per-run pipeline artifacts (7 JSON files per run_id)

# ══════════════════════════════════════════════════════════
# LOGGING
# ══════════════════════════════════════════════════════════
LOG_LEVEL=INFO
# DEBUG = very verbose, INFO = normal, WARNING = problems only, ERROR = critical only

LOG_DIR=./logs
# Where log files are written
```

---

# Chapter 18: Technology Stack

## Why Each Technology Was Chosen

### Python 3.11
Best ecosystem for combining ML (scikit-learn, LightGBM, XGBoost), web APIs (FastAPI), and async I/O. The `async/await` model lets us handle many concurrent requests without threads.

### FastAPI
- **Native async** — perfectly matches the async ML inference and LLM calls
- **Auto-generates OpenAPI docs** — Swagger UI and ReDoc come for free
- **Pydantic v2** — type-safe request/response validation with automatic 422 errors
- **Dependency injection** — clean way to provide DB sessions, settings to endpoints
- **100x faster than Flask** for async workloads

### PostgreSQL 16
- **Concurrent writes** — unlike SQLite which locks the whole database
- **Native UUID type** — faster indexing than VARCHAR(36)
- **Schema isolation** — `tbl_ai` namespace isolates our tables
- **ACID transactions** — data integrity guaranteed
- **JSON column type** — flexible storage for metadata and features

### SQLAlchemy 2.x (async)
- **Type-safe ORM** — `Mapped[UUID]` catches errors at development time
- **Async support** — `AsyncSession` works natively with FastAPI's event loop
- **Works with Alembic** — smooth migration management

### Alembic
- Database schema changes are version-controlled just like code
- Can roll forward (upgrade) and roll backward (downgrade)
- Essential for production deployments where schema must change without data loss

### Celery + Redis
- **Celery** — battle-tested Python job queue library
- **Redis as broker** — fast, reliable message passing
- **Three separate queues** — isolation between ingestion, analysis, and healing
- **Automatic retry** — tasks retry on failure with configurable delays
- **Task tracking** — status updates stored in DB for polling

### ChromaDB
- **Local vector database** — no cloud service needed
- **Fast similarity search** — finds the 5 most similar chunks in milliseconds
- **Simple API** — easy to integrate without complex infrastructure
- **Persistent storage** — vectors survive container restarts

### LightGBM
- **Fast gradient boosting** — trains in seconds on our scale of data
- **Excellent on tabular features** — perfect for our 35 DOM features
- **Low memory** — models are small (<10MB)
- **No GPU needed** — runs fine on CPU at inference time
- Used for: `NoiseNodeDetector`, `HtmlCleanerScorer`

### XGBoost
- **Strong on sparse features** — `DynamicIdDetector` has many zero features
- **Different algorithm** from LightGBM — useful for the specific ID detection task
- Also runs on CPU at inference time

### sentence-transformers (`all-MiniLM-L6-v2`)
- **384-dimensional embeddings** — compact but expressive
- **Fast** — CPU inference is under 50ms per chunk
- **High quality** — trained on billions of sentence pairs
- **Free, local** — no API calls needed for embeddings

### Playwright
- **The only tool** that renders JavaScript (React/Vue/Angular apps)
- **Handles login flows** — can fill forms, click buttons, capture post-login pages
- **Chromium engine** — same as real Chrome browser
- **Native async** — `async with async_playwright() as p` works with asyncio

### BeautifulSoup4 + lxml
- **Fast HTML parsing** — lxml backend is C-based, very fast
- **CSS selector support** — `soup.select("#login-btn")` returns matching elements
- **Reliable** — handles malformed HTML gracefully

### Structlog
- **Structured logging** — log records are JSON with typed fields
- **Context propagation** — request_id flows through all log lines for a request
- **Production-ready** — searchable in any log aggregation system (ELK, Datadog, etc.)

---

# Chapter 19: Data Flow Diagrams

## Flow 1: Ingesting a URL

```
External Client
    │
    │ POST /ingest/url {"url": "https://example.com"}
    │
    ▼
FastAPI API (api/v1/ingest.py)
    │ Creates Job record in DB (status="pending")
    │ Sends task message to Redis queue "ingestion"
    │ Returns {"job_id": "abc123", "status": "pending"}
    │
    ▼
Redis Broker
    │ Stores message: {"task": "ingest_url", "url": "..."}
    │
    ▼
Celery Worker (worker-ingestion container)
    │ Picks up task
    │ Updates Job: status="processing"
    │
    ├── Playwright launches headless Chrome
    │       └── Chrome loads https://example.com
    │       └── Waits for JavaScript to finish
    │       └── Captures full rendered HTML
    │
    ├── HybridChunker.chunk(html)
    │       └── DOMChunker splits by DOM boundaries
    │       └── Returns 14 chunks
    │
    ├── Normalizer.normalize_with_ml(html)
    │       └── Removes scripts, ads, hidden nodes
    │       └── Returns cleaner HTML
    │
    ├── SnapshotRepository.create(snapshot)
    │       └── INSERT INTO tbl_ai.snapshots (...)
    │       └── Returns snapshot_id = "xyz789"
    │
    ├── Dispatches analyze_snapshot(snapshot_id="xyz789")
    │       └── Sends another task to Redis "analysis" queue
    │
    └── Updates Job: status="success", result_json={"snapshot_id": "xyz789", "chunk_count": 14}

Client (polling)
    │
    │ GET /jobs/abc123
    │
    ▼
FastAPI API
    └── Returns {"status": "success", "result_json": {"snapshot_id": "xyz789"}}
```

## Flow 2: Synchronous Selector Healing

```
External Client
    │
    │ POST /heal/sync {html: "...", selectors: [{"selector": "#login-btn"}]}
    │
    ▼
FastAPI Middleware
    │ Logs request, starts timer
    │
    ▼
Pydantic Validation (schemas/heal_sync.py)
    │ Validates html is non-empty string
    │ Validates selectors is list with required fields
    │ Returns 422 if invalid
    │
    ▼
heal_selectors_sync() (api/v1/heal_sync.py)
    │
    ├── Normalizer.normalize_with_ml(html)
    │       └── ML: Remove noise nodes
    │       └── ML: Keep selector-relevant nodes
    │       └── Returns: 45KB → 8KB (noise removed)
    │
    ├── SelectorMatcher.test_selector("#login-btn")
    │       └── BeautifulSoup.select("#login-btn")
    │       └── Returns: [] (empty = broken)
    │       └── is_broken = True
    │
    ├── _extract_context(html, "#login-btn")
    │       └── Finds nearest form/section as context
    │       └── Returns 1800 chars of relevant HTML
    │
    ├── StrategySelector.determine_strategy("#login-btn")
    │       └── ID selector → use both rule + llm
    │
    ├── RuleHealer.generate_candidates("#login-btn")
    │       └── ID selector: no quick rules apply
    │       └── Returns: 0 candidates
    │
    ├── LLMHealer.generate_candidates_async(...)
    │   │
    │   ├── Builds prompt (selector + old HTML + new HTML)
    │   │
    │   ├── FallbackLLMProvider.generate_completion(prompt)
    │   │   ├── Tries Ollama → Available! Returns JSON
    │   │   └── Confidence = 0.97 ≥ 0.6 → use this response
    │   │
    │   ├── LLMParser.extract_json(response)
    │   │       └── Extracts: [{"selector": "[data-testid='login-button']", "confidence": 0.97}]
    │   │
    │   └── Returns: 2 candidates
    │
    ├── CandidateRanker.rank(candidates, html)
    │   │
    │   ├── For "[data-testid='login-button']":
    │   │       └── soup.select("[data-testid='login-button']") → 1 element ✓
    │   │       └── Extract features: has_data_testid=1, is_unique=1
    │   │       └── Score: 0.97 + 0.4(testid) = capped at 1.0
    │   │
    │   ├── For "button[type='submit']":
    │   │       └── soup.select("button[type='submit']") → 3 elements ✗ (not unique)
    │   │       └── Score: 0.6 * 0.5 (not unique penalty) = 0.30
    │   │
    │   └── Returns sorted: [data-testid='login-button'] (1.0) > button[type='submit'] (0.30)
    │
    ├── Validation: test winner "[data-testid='login-button']" → finds 1 element ✓
    │
    └── Returns SyncHealResponse:
            {
              "selectors_healed": 1,
              "results": [{
                "original_selector": "#login-btn",
                "new_selector": "[data-testid='login-button']",
                "confidence": 0.97,
                "was_healed": true
              }]
            }

Middleware
    │ Logs: status=200, duration_ms=1340
    ▼
Client receives response in ~1.3 seconds
```

## Flow 3: HTML Comparison

```
External Client
    │
    │ POST /compare/selectors {previous_html, current_html, selectors}
    │
    ▼
compare_selectors() (api/v1/compare.py)
    │ Validates: html length > 50 chars
    │
    ▼
compare_and_find_broken() (services/compare_service.py)
    │
    ├── _normalize(current_html) → ML-cleaned version for LLM
    ├── _normalize(previous_html) → ML-cleaned version for LLM
    │
    ├── BeautifulSoup(previous_html) → prev_soup (raw, for selector matching)
    ├── BeautifulSoup(current_html) → curr_soup (raw, for selector matching)
    │
    ├── For each explicit selector:
    │   │
    │   ├── _find(prev_soup, selector) → find element in previous HTML
    │   ├── _find(curr_soup, selector) → find element in current HTML
    │   │
    │   ├── If found in prev, not in curr → BROKEN
    │   │       └── _find_closest(curr_soup, prev_element)
    │   │               ├── Try data-testid match (0.97)
    │   │               ├── Try aria-label match (0.95)
    │   │               ├── Try stable id match (0.92)
    │   │               ├── Try name attribute (0.90)
    │   │               ├── Try tag + text match (0.75)
    │   │               └── Try tag + type match (0.60)
    │   │
    │   └── If found in both → HEALTHY
    │
    ├── Auto-discovery (if auto_discover=True):
    │       └── Scan prev_soup for: inputs, buttons, forms, [data-testid] elements
    │       └── Check each one against curr_soup
    │       └── Report unexpected breakages
    │
    ├── _structural_diff(prev_soup, curr_soup)
    │       └── Find IDs in prev but not curr (removed)
    │       └── Find data-testid in curr but not prev (added)
    │       └── Returns: "Removed IDs: login-btn | Added testids: login-button"
    │
    ├── For broken selectors → AgentPipeline.run() (PRIMARY PATH)
    │   │
    │   ├── Stage 1 — InvestigatorAgent (no LLM)
    │   │       └── Per selector: extract prev element, parent chain, form context
    │   │       └── Find candidate elements in curr_html using attribute hierarchy:
    │   │           data-testid → aria-label → stable id → name → text → type
    │   │
    │   ├── Stage 2 — HealerAgent (local Mistral)
    │   │       └── If no model loaded → raises RuntimeError → falls through to cloud LLM
    │   │       └── Per selector: builds compact prompt (< 2.5K tokens)
    │   │       └── Calls Mistral via transformers (run_in_executor → non-blocking)
    │   │       └── Parses JSON: suggested_selector, root_cause, confidence, test_diagnostic
    │   │
    │   ├── Stage 3 — ValidatorAgent (BeautifulSoup + retry loop)
    │   │       └── soup.select(suggested_selector) → must find ≥1 element
    │   │       └── If fails: calls HealerAgent again with validation_error context
    │   │       └── Up to 3 retries per selector
    │   │       └── Status: valid | removed | retry_succeeded | retry_failed
    │   │
    │   └── All 7 artifacts saved to data/agents/<run_id>/
    │
    ├── If AgentPipeline raises → _llm_analyze() (FALLBACK PATH)
    │   │
    │   └── Sends context to Gemini/OpenAI → gets back per-selector:
    │           previous_working_code, current_broken_code,
    │           suggested_selector, suggested_code, root_cause
    │
    └── Returns: {results, ai_summary, html_change_summary, run_id, validation_summary}
```

---

# Chapter 20: Glossary

| Term | Definition |
|------|-----------|
| **Selector** | A string used to find an HTML element: `#login-btn`, `.submit-btn`, `[data-testid='login']` |
| **CSS Selector** | Finds elements by their HTML attributes: `#id`, `.class`, `[attr=value]`, `tag` |
| **XPath** | XML Path Language — finds elements by their position in the document tree: `//form/button[1]` |
| **data-testid** | A custom HTML attribute added specifically for testing: `<button data-testid="login-submit">`. Very stable because its only purpose is testing. |
| **DOM** | Document Object Model — the tree structure of a parsed HTML page |
| **Selector fragility** | The tendency of selectors to break when HTML changes |
| **Healing** | The process of finding a replacement for a broken selector |
| **Candidate** | A potential replacement selector generated by rule/ML/LLM |
| **Confidence score** | 0.0-1.0 number indicating how certain we are a fix is correct |
| **Snapshot** | A point-in-time copy of a web page's HTML stored in the database |
| **Chunk** | A small (512 token) piece of a web page's DOM used for vector search |
| **Embedding** | A list of 384 numbers representing the semantic meaning of a text |
| **Vector search** | Finding similar texts by comparing their embeddings in vector space |
| **ChromaDB** | The vector database that stores embeddings for semantic search |
| **RAG** | Retrieval-Augmented Generation — finding relevant chunks before calling LLM |
| **LLM** | Large Language Model — an AI (like Gemini, GPT-4) that understands text and code |
| **AgentPipeline** | The 3-agent orchestrator (`src/agents/pipeline.py`) that runs Investigator → Healer → Validator for broken selector healing |
| **InvestigatorAgent** | Agent 1 — pure DOM analysis using BeautifulSoup, extracts per-selector context with no LLM calls |
| **HealerAgent** | Agent 2 — calls local Mistral to generate stable selector replacements; raises if no model loaded |
| **ValidatorAgent** | Agent 3 — validates healed selectors with BS4 CSS check, retries via HealerAgent up to 3× |
| **ModelManager** | Singleton that downloads Mistral via HuggingFace Hub and loads it with transformers |
| **HuggingFace Hub** | Platform for downloading AI model weights; `snapshot_download()` pulls model files to `./models/` |
| **safetensors** | Efficient, safe file format for storing model weight tensors; replaces `.bin` files |
| **bitsandbytes** | Python library for 4-bit quantization; reduces Mistral 12B VRAM from 24 GB to ~4 GB |
| **HF_TOKEN** | HuggingFace access token — required to download gated models like Mistral; stored in `.env` only |
| **run_id** | 12-character hex ID assigned to each agent pipeline run; used as the artifact directory name |
| **device_map="auto"** | `transformers` setting that automatically distributes model layers across available GPU/CPU |
| **Ollama** | A tool that runs AI models locally on your own GPU (used by older LLM provider; replaced by HuggingFace direct download in agent pipeline) |
| **Gemini** | Google's AI model, used via cloud API |
| **Celery** | Python background job library — runs tasks outside of HTTP requests |
| **Redis** | In-memory data store used as Celery's message broker and application cache |
| **PostgreSQL** | The relational database storing all persistent data |
| **asyncpg** | Async PostgreSQL driver for Python (no threads, works with FastAPI) |
| **Schema (tbl_ai)** | A namespace inside PostgreSQL that contains all 7 AI-Healer tables |
| **Alembic** | Database migration tool — manages schema changes over time |
| **Pydantic** | Python library for data validation using type hints |
| **FastAPI** | Python web framework with built-in async support and auto-generated docs |
| **Uvicorn** | The ASGI server that runs FastAPI in production |
| **LightGBM** | Microsoft's fast gradient boosting ML library |
| **XGBoost** | Popular gradient boosting ML library |
| **joblib** | Python library for saving/loading ML model files |
| **Group-K-Fold** | Cross-validation method that keeps related samples (same domain) together |
| **Data leakage** | When training data includes information that shouldn't be available at prediction time |
| **Overfitting** | When a model memorizes training data instead of learning general patterns |
| **CORS** | Cross-Origin Resource Sharing — allows frontend apps on different domains to call the API |
| **Middleware** | Code that runs before and after every HTTP request (logging, timing, auth) |
| **Dependency injection** | FastAPI pattern for providing shared resources (DB sessions) to endpoints |
| **Patch** | A generated fix: old selector → new selector, stored in the patches table |
| **Proposed / Validated / Rejected** | Patch lifecycle states |
| **Flower** | Celery monitoring dashboard (web UI at port 5555) |
| **pgAdmin** | PostgreSQL database administration web UI (port 5050) |
| **named volume** | Docker-managed persistent storage that survives container restarts |
| **HEAL_CONFIDENCE_THRESHOLD** | Fixes below 0.75 confidence are flagged for human review |
| **auto_discover** | Compare endpoint feature that finds important elements beyond your explicit list |
| **root_cause** | Why a selector broke: "id renamed" / "class changed" / "element removed" / "restructured" |
| **SecretStr** | Pydantic type that masks sensitive values in logs and API responses |
| **Singleton** | Design pattern where a class has only one instance (used for Settings) |
| **ACID** | Atomicity, Consistency, Isolation, Durability — database transaction guarantees |
| **UUID** | Universally Unique Identifier — 128-bit random ID used as primary keys |
| **Structlog** | Structured logging library that outputs JSON logs with typed fields |

---

---

# Chapter 21: 3-Agent Self-Healing Pipeline

## Overview

When `POST /compare/selectors` finds broken selectors, it first tries the **3-agent self-healing pipeline** before falling back to cloud LLM. The pipeline is fully local — it uses a locally downloaded Mistral model and produces auditable artifacts for every run.

```
compare_service.compare_and_find_broken()
        │
        ├── [AgentPipeline — PRIMARY]
        │       │
        │       ├── Stage 1: InvestigatorAgent  ← pure DOM, no AI
        │       │       └── data/agents/<run_id>/01_investigator_*.json
        │       │
        │       ├── Stage 2: HealerAgent         ← local Mistral (HF transformers)
        │       │       └── data/agents/<run_id>/02_healer_*.json
        │       │
        │       └── Stage 3: ValidatorAgent      ← BS4 CSS check + retry loop
        │               └── data/agents/<run_id>/03_validator_*.json
        │                                        pipeline_result.json
        │
        └── [_llm_analyze() — FALLBACK if no model loaded or pipeline crashes]
                └── Gemini → OpenAI
```

## Agent 1 — InvestigatorAgent (`src/agents/investigator.py`)

**No LLM. Pure BeautifulSoup DOM analysis.**

For each broken selector, extracts:
- `prev_element` — full HTML of the element in previous page
- `prev_parent_chain` — ancestor elements 3 levels up (structural context)
- `prev_form_context` — nearest `<form>` ancestor HTML (if applicable)
- `dom_observations` — why the selector broke (heuristic analysis)
- `curr_candidates` — up to 5 candidate elements from current HTML, each scored by attribute type

**Candidate search priority:**
```
1. data-testid attribute match (confidence 0.97)
2. aria-label attribute match (confidence 0.95)
3. Stable id (no 4+ consecutive digits) (confidence 0.92)
4. name attribute (confidence 0.90)
5. tag + visible text content (confidence 0.75)
6. tag + type attribute (confidence 0.60)
```

Output: `investigator_output` with `selector_contexts` list and `page_diff_observations`.

## Agent 2 — HealerAgent (`src/agents/healer.py`)

**Calls local Mistral. Focused prompt per selector (< 2.5K tokens).**

**Upfront model check:** Before processing any selectors, HealerAgent checks if a model is loaded. If `ModelManager.get_loaded()` returns `None`, it immediately raises `RuntimeError("No local model loaded yet")` — this propagates up to compare_service which then uses the cloud LLM fallback. No silent empty results.

**Prompt format:**
```
BROKEN SELECTOR: {selector}
ELEMENT IN PREVIOUS HTML: {prev_element}
PARENT CHAIN: {prev_parent_chain}
FORM CONTEXT: {form_section}
INVESTIGATOR OBSERVATIONS: {observations}
CANDIDATE ELEMENTS IN CURRENT HTML: {candidates}
PAGE-LEVEL CHANGES: {page_diff}
[PREVIOUS ATTEMPT FAILED: {retry_section}]  ← only on retries

TASK: Choose the best replacement selector using stability priority order.
Respond ONLY with JSON: {original_selector, root_cause, suggested_selector,
suggested_code, confidence, fix_explanation, test_diagnostic}
```

**Output:** `healed_selectors` list with suggested_selector, root_cause, confidence, test_diagnostic, model_used.

## Agent 3 — ValidatorAgent (`src/agents/validator.py`)

**Verifies healed selectors with BeautifulSoup. Retries via HealerAgent if needed.**

**Validation checks (in order):**
1. Not empty
2. No `:contains()` pseudo-selector (not supported by cssselect/BS4)
3. No hash-class tokens (fragile patterns like `.css-3kL9x`, `.sc-abc123`)
4. `soup.select(selector)` returns ≥ 1 element in current HTML

**Retry loop:**
```
Selector fails check
      ↓
Create retry_context: {selector, validation_error, last_attempt}
      ↓
HealerAgent.run(retry_context=retry_ctx)
  → Prompt now includes: "Previous attempt failed — choose a DIFFERENT selector"
      ↓
Validate new suggestion
      ↓
Repeat up to MAX_RETRIES=3 times
```

**Result statuses:**
| Status | Meaning |
|--------|---------|
| `valid` | Selector passed validation on first try |
| `removed` | Element no longer exists (suggested_selector = null) |
| `retry_succeeded` | Failed first try, passed after 1-3 retries |
| `retry_failed` | Failed all 3 retry attempts |

## Model Manager (`src/agents/model_manager.py`)

**Key behaviors:**
- `startup_check()` called once at container startup from `src/main.py` lifespan
- Downloads to Docker named volume `ai_healer_models` → `/app/models/`
- Download runs in background thread — API is immediately available (falls back to cloud LLM while downloading)
- `_is_complete()` checks for both `config.json` AND `.safetensors` weight files — config.json alone means the previous download was interrupted
- After download finishes, loads model into memory automatically
- `get_loaded()` returns `(hf_id, model, tokenizer)` or `None` — agents call this before inference

## Artifacts Directory (`data/agents/<run_id>/`)

Every `POST /compare/selectors` call that runs the agent pipeline creates a unique `run_id` (12-char hex) and saves 7 JSON files:

| File | Contents |
|------|----------|
| `01_investigator_input.json` | Broken selector list, HTML lengths |
| `01_investigator_output.json` | Per-selector DOM context, candidates |
| `02_healer_input.json` | Selector count, retry context |
| `02_healer_output.json` | Healed selectors with LLM responses |
| `03_validator_input.json` | Healed count, HTML length |
| `03_validator_output.json` | Validated results, summary stats |
| `pipeline_result.json` | Final merged output, timing, model used |

These files are the complete audit trail. If a fix looks wrong, check `01_investigator_output.json` to see what DOM context the investigator found, and `02_healer_output.json` to see what the LLM actually said.

## compare_service.py Integration

```python
# src/services/compare_service.py (simplified)

_agent_ok = False
try:
    from src.agents.pipeline import AgentPipeline
    _agent_out = await AgentPipeline().run(broken_results=broken, ...)
    # Merge agent updates into results
    for r in results:
        upd = _update_map.get(r["original_selector"])
        if upd:
            r.update({k: v for k, v in upd.items() if v is not None})
    ai_summary = _agent_out.get("ai_summary", "")
    _agent_ok = True
except Exception as exc:
    logger.warning("[Compare] Agent pipeline unavailable — falling back: %s", exc)

if not _agent_ok:
    ai_summary = await _llm_analyze(...)   # Cloud LLM fallback
```

The response from `POST /compare/selectors` now includes two extra fields when the agent pipeline ran:
- `run_id` — the pipeline run ID for artifact lookup
- `validation_summary` — `{valid, removed, retry_succeeded, retry_failed}` counts

---

## Quick Reference

```bash
# Start the system
docker compose up -d

# Health check
curl http://localhost:8000/api/v1/health/

# Heal a broken selector
curl -X POST http://localhost:8000/api/v1/heal/sync \
  -H "Content-Type: application/json" \
  -d '{"html": "...", "selectors": [{"selector": "#my-selector"}]}'

# Compare HTML snapshots
curl -X POST http://localhost:8000/api/v1/compare/selectors \
  -H "Content-Type: application/json" \
  -d '{"previous_html": "...", "current_html": "...", "selectors": [{"name": "btn", "selector": "#btn"}]}'

# Analyze a test failure
curl -X POST http://localhost:8000/api/v1/test/analyze \
  -H "Content-Type: application/json" \
  -d '{"traceback": "...(paste from terminal)...", "framework": "playwright"}'

# View database
# http://localhost:5050  (admin@aihealer.com / admin123)

# View API docs (interactive)
# http://localhost:8000/docs

# View worker dashboard
# http://localhost:5555

# Retrain ML models
D:/AI-Healer/.venv/Scripts/python.exe scripts/retrain_real_data.py

# Monitor Mistral model download (first run only, ~20-40 min)
docker compose logs -f api | grep ModelManager

# View agent pipeline artifacts for a specific run
ls data/agents/<run_id>/

# Test the full agent pipeline with real HTML
D:/AI-Healer/.venv/Scripts/python.exe scripts/test_real_compare_with_agents.py
```
