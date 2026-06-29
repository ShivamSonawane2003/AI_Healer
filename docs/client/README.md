# AI-Healer — Client Project Documentation

**Project:** AI-Healer — AI-Powered Self-Healing UI Test Infrastructure  
**Version:** 1.0.0  
**Delivery:** Phase 1 → Phase 3

---

## What This Project Delivers

AI-Healer is an intelligent platform that automatically detects broken UI selectors (CSS, XPath) in your test suite and repairs them without manual intervention. When a website's HTML changes — a button gets renamed, a form ID changes, a class is removed — AI-Healer detects the breakage and proposes a stable replacement selector using LLM reasoning.

In Phase 3, the platform was extended to also analyze Python test failures. When a test crashes due to an API error, a missing UI element, or a code bug, the system reads the traceback and provides plain-English explanations and minimal code fix suggestions.

---

## Three Core Capabilities

| Capability | Endpoint | What it Does |
|-----------|----------|-------------|
| **Selector Auto-Healing** | `POST /api/v1/heal/sync` | Detects broken CSS/XPath selectors and returns stable replacements |
| **Test Failure Analysis** | `POST /api/v1/test/analyze` | Analyzes Python test tracebacks and suggests fixes |
| **HTML Comparison & Broken Selector Detection** | `POST /api/v1/compare/selectors` | Compares two HTML snapshots, identifies which selectors broke and why, returns previous working code + AI-suggested fixes |

---

## Project Phases

| Phase | Weeks | Focus |
|-------|-------|-------|
| [Phase 1](./phase1/) | Week 1–4 | Core infrastructure, DOM processing, scraping engine |
| [Phase 2](./phase2/) | Week 5–8 | AI/ML pipeline, vector search, LLM routing |
| [Phase 3](./phase3/) | Week 9–12 | Background workers, test integration, reporting |

---

## Module Index

### Phase 1 — Foundation
1. [Core Framework Setup](./phase1/01_core_framework.md)
2. [DOM Normalization Engine](./phase1/02_dom_normalization.md)
3. [Chunking Engine](./phase1/03_chunking_engine.md)
4. [AST Parser](./phase1/04_ast_parser.md)

### Phase 2 — AI Intelligence
5. [Vector Store](./phase2/05_vector_store.md)
6. [RAG Pipeline](./phase2/06_rag_pipeline.md)
7. [LLM Router](./phase2/07_llm_router.md)
8. [ML Candidate Ranker](./phase2/08_ml_candidate_ranker.md)

### Phase 3 — Integration & Delivery
9. [Background Workers](./phase3/09_background_workers.md)
10. [Script Integration](./phase3/10_script_integration.md)
11. [AI Test Failure Detection](./phase3/11_ai_test_failure_detection.md)
12. [Failure Summary Report](./phase3/12_failure_summary_report.md)
13. [Regression & Smoke Test](./phase3/13_regression_smoke_test.md)
14. [Final Documentation](./phase3/14_final_documentation.md)

### Reference
- [Master Project Guide](./MASTER_PROJECT_GUIDE.md) — **Definitive reference.** 20 chapters covering every file, every API, every ML model, LLM system, RAG pipeline, Celery workers, Docker services, data flow diagrams, code explained line by line, glossary
- [Complete Project Guide](./PROJECT_COMPLETE_GUIDE.md) — Overview guide: what the project does, every API, ML models, LLM system, RAG pipeline, workers, code walkthrough, end-to-end flows
- [Database Schema](./database_schema.md) — All 7 tables, columns, types, FK constraints, indexes, migration history, common queries

---

## Live API

| URL | Description |
|-----|-------------|
| `http://localhost:8000/docs` | Interactive Swagger UI |
| `http://localhost:8000/redoc` | ReDoc API reference |
| `http://localhost:8000/api/v1/health/` | Health check |
| `http://localhost:8000/api/v1/heal/sync` | Heal broken selectors (sync) |
| `http://localhost:8000/api/v1/compare/selectors` | Compare HTML snapshots — find broken selectors |
| `http://localhost:8000/api/v1/test/analyze` | Analyze test failure traceback |
| `http://localhost:5555` | Celery worker dashboard (Flower) |
| `http://localhost:5050` | pgAdmin — PostgreSQL database UI |

---

## Technology Stack Summary

| Layer | Technology |
|-------|-----------|
| API | FastAPI + Uvicorn (16 endpoints) |
| Database | PostgreSQL 16 (`tbl_ai` schema, 7 tables, asyncpg driver) |
| Migrations | Alembic (3 versions) |
| Queue | Celery + Redis |
| Embeddings | `all-MiniLM-L6-v2` (sentence-transformers) |
| Vector DB | ChromaDB |
| ML Models | LightGBM + XGBoost (3 trained models — real HTML data, 86–99% accuracy) |
| LLM | Gemini 2.5 Flash Lite (cloud) / Ollama Qwen2.5 (local) / OpenAI (fallback) |
| HTML Cleaning | MLHtmlCleaner (noise detection + dynamic ID stripping) |
| Scraping | Playwright (primary) |
| HTML Parsing | BeautifulSoup4 + lxml |
| Containerisation | Docker Compose (9 services) |
