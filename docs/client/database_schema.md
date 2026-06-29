# Database Schema — AI-Healer

**Database:** PostgreSQL 16  
**Schema:** `tbl_ai`  
**Driver:** `asyncpg` (pure-async, no thread blocking)  
**ORM:** SQLAlchemy 2.x (async, `Mapped` / `mapped_column`)  
**Migrations:** Alembic — 3 versioned migration files

---

## Overview

All 7 tables live inside a dedicated PostgreSQL schema named `tbl_ai`. This isolates AI-Healer data from any other service sharing the same database instance — no name collisions, clean backup scope.

```
tbl_ai
├── snapshots        → Point-in-time HTML captures of web pages
├── selectors        → Tracked CSS/XPath selectors with health status
├── selector_states  → Per-snapshot health state for each selector
├── chunks           → Semantic DOM chunks for RAG / vector search
├── jobs             → Background task tracking (ingest, analyze, heal)
├── patches          → Generated fix proposals for broken selectors
└── model_registry   → Registry of trained ML models
```

---

## Entity-Relationship Diagram

```
snapshots
    │  id (PK)
    │
    ├──< chunks           (snapshot_id FK, CASCADE DELETE)
    │
    └──< selector_states  (snapshot_id FK, CASCADE DELETE)
              │
              └──> selectors  (selector_id FK, CASCADE DELETE)
                       │
                       └──< patches  (selector_id FK)
                                │
                                └──> jobs  (job_id FK, nullable)
```

---

## Tables

### `tbl_ai.snapshots`

A point-in-time capture of a web page's rendered DOM. Created by `POST /api/v1/ingest/url` when Playwright crawls a URL.

| Column | Type | Nullable | Default | Description |
|--------|------|----------|---------|-------------|
| `id` | UUID | NO | `gen_random_uuid()` | Primary key |
| `url` | VARCHAR(1024) | NO | — | Crawled URL (indexed) |
| `source_type` | VARCHAR(50) | NO | `'url'` | `url` · `file` · `repo` |
| `dom_hash` | VARCHAR(64) | NO | `''` | SHA-256 of the DOM (indexed) — duplicate crawls detected here |
| `raw_html_path` | VARCHAR(1024) | NO | `''` | Filesystem path if HTML stored on disk |
| `raw_html` | TEXT | YES | NULL | Full HTML stored in-DB (dev/small pages) |
| `metadata_json` | JSON | NO | `{}` | Title, screenshot base64, custom tags |
| `created_at` | TIMESTAMPTZ | NO | `NOW()` | Capture timestamp |

**Indexes:** `url`, `dom_hash`  
**Cascade:** deleting a snapshot removes all its `chunks` and `selector_states`

**Sample row:**
```json
{
  "id": "a6452b03-4d01-48bb-aa44-ac67e457320e",
  "url": "https://app.example.com/login",
  "source_type": "url",
  "dom_hash": "431808a4199f1cb02fad640db05436e9d31b56c4a28dc91a5d780c534b823384",
  "raw_html_path": "",
  "raw_html": null,
  "metadata_json": { "title": "Login — Example App", "screenshot_base64": null },
  "created_at": "2026-06-15T08:23:29.000691Z"
}
```

---

### `tbl_ai.selectors`

A tracked UI selector — a CSS or XPath locator used in a test suite. Created by the engineer or auto-registered during healing.

| Column | Type | Nullable | Default | Description |
|--------|------|----------|---------|-------------|
| `id` | UUID | NO | `gen_random_uuid()` | Primary key |
| `name` | VARCHAR(255) | NO | `''` | Human-readable label, e.g. `"Login Submit Button"` |
| `original_selector` | TEXT | NO | `''` | The actual selector string (CSS / XPath) |
| `target_url_pattern` | VARCHAR(1024) | YES | NULL | URL pattern this selector belongs to |
| `selector_type` | VARCHAR(50) | NO | `'css'` | `css` · `xpath` · `id` |
| `framework` | VARCHAR(50) | YES | NULL | `playwright` · `selenium` · `cypress` · `puppeteer` |
| `status` | VARCHAR(50) | NO | `'unknown'` | `unknown` → `healthy` or `broken` |
| `is_active` | BOOLEAN | NO | `TRUE` | Soft-delete flag |
| `created_at` | TIMESTAMPTZ | NO | `NOW()` | Registration timestamp |

**Status lifecycle:** `unknown` → (first analysis) → `healthy` or `broken` → (healing) → `healthy`

**Sample row:**
```json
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
```

---

### `tbl_ai.selector_states`

Join table — records the health of a selector *within a specific snapshot*. One row per (selector × snapshot) pair. Used to track selector health over time.

| Column | Type | Nullable | Default | Description |
|--------|------|----------|---------|-------------|
| `id` | UUID | NO | `gen_random_uuid()` | Primary key |
| `selector_id` | UUID | NO | — | FK → `selectors.id` (CASCADE DELETE, indexed) |
| `snapshot_id` | UUID | NO | — | FK → `snapshots.id` (CASCADE DELETE, indexed) |
| `value` | TEXT | NO | `''` | Selector value at this point in time |
| `is_broken` | BOOLEAN | NO | `FALSE` | Whether the selector fails on this snapshot |
| `stability_score` | FLOAT | YES | NULL | ML model output: 0.0 (unstable) – 1.0 (stable) |
| `breakage_probability` | FLOAT | YES | NULL | ML model output: probability of future breakage |
| `features_json` | JSON | NO | `{}` | 35-40 DOM features used by ML models |
| `created_at` | TIMESTAMPTZ | NO | `NOW()` | Analysis timestamp |

**Indexes:** `selector_id`, `snapshot_id`  
**Foreign keys:** both CASCADE on delete

**`features_json` structure (35 base features):**
```json
{
  "has_data_testid": 1,
  "has_aria_label": 0,
  "tag_is_button": 1,
  "tag_is_input": 0,
  "id_length": 0,
  "class_count": 2,
  "depth_in_dom": 4,
  "sibling_count": 3,
  "text_word_count": 2,
  "..."
}
```

---

### `tbl_ai.chunks`

A semantic chunk of the DOM stored for RAG (Retrieval-Augmented Generation). When a page is ingested, the DOM is split into overlapping chunks and each is embedded into ChromaDB for vector search.

| Column | Type | Nullable | Default | Description |
|--------|------|----------|---------|-------------|
| `id` | UUID | NO | `gen_random_uuid()` | Primary key |
| `snapshot_id` | UUID | NO | — | FK → `snapshots.id` (CASCADE DELETE, indexed) |
| `chunk_index` | INTEGER | NO | `0` | Chunk position within the snapshot |
| `text_content` | TEXT | NO | `''` | Plain text extracted from the HTML chunk |
| `html_content` | TEXT | NO | `''` | Raw HTML of the chunk |
| `tokens` | INTEGER | NO | `0` | Token count (capped at 512 per chunk) |
| `node_type` | VARCHAR(100) | YES | NULL | Dominant tag type: `form`, `nav`, `section`, etc. |

**Indexes:** `snapshot_id`  
**Cascade:** removed when parent snapshot is deleted

**Chunking strategy:** `HybridChunker` — DOM-boundary-aware, 512-token max, 64-token overlap.  
After insertion, each `chunk_id` + embedding is stored in **ChromaDB** (the vector store). PostgreSQL holds the raw content; ChromaDB holds the embeddings.

---

### `tbl_ai.jobs`

Tracks every background Celery task. Created immediately when a job is queued; updated by the worker as it progresses.

| Column | Type | Nullable | Default | Description |
|--------|------|----------|---------|-------------|
| `id` | UUID | NO | `gen_random_uuid()` | Primary key |
| `job_type` | VARCHAR(50) | NO | — | `ingest_url` · `analyze` · `heal` · `train` |
| `status` | VARCHAR(50) | NO | `'pending'` | `pending` → `processing` → `success` or `failed` |
| `target_id` | VARCHAR(255) | YES | NULL | URL string or UUID of the target snapshot/selector |
| `result_json` | JSON | YES | NULL | Output from the worker (snapshot_id, healed selectors, etc.) |
| `error_message` | TEXT | YES | NULL | Exception message if `status = 'failed'` |
| `created_at` | TIMESTAMPTZ | NO | `NOW()` | Job creation time |
| `updated_at` | TIMESTAMPTZ | NO | `NOW()` | Last status update (auto-updated on write) |

**Status lifecycle:** `pending` → `processing` → `success` or `failed`

**Sample `result_json` for a completed ingest job:**
```json
{
  "status": "success",
  "url": "https://app.example.com/login",
  "snapshot_id": "a6452b03-4d01-48bb-aa44-ac67e457320e",
  "chunk_count": 14
}
```

---

### `tbl_ai.patches`

A generated fix proposal for a broken selector. Created by the healing pipeline. Can be `proposed`, reviewed by a human, then `validated` (applied to source file) or `rejected`.

| Column | Type | Nullable | Default | Description |
|--------|------|----------|---------|-------------|
| `id` | UUID | NO | `gen_random_uuid()` | Primary key |
| `selector_id` | UUID | NO | — | FK → `selectors.id` (indexed) |
| `job_id` | UUID | YES | NULL | FK → `jobs.id` — the heal job that produced this patch |
| `old_value` | TEXT | NO | `''` | The broken selector being replaced |
| `new_value` | TEXT | NO | `''` | The proposed replacement selector |
| `strategy` | VARCHAR(50) | NO | `'rule'` | `rule` · `ml` · `llm` — which healing strategy produced this |
| `confidence` | FLOAT | NO | `0.0` | 0.0–1.0 confidence in the replacement |
| `status` | VARCHAR(50) | NO | `'proposed'` | `proposed` → `validated` or `rejected` |
| `validation_diff` | TEXT | YES | NULL | Unified diff of the source file change when validated |
| `created_at` | TIMESTAMPTZ | NO | `NOW()` | Patch creation time |

**Status lifecycle:** `proposed` → (human review via `POST /validate/`) → `validated` or `rejected`

**Strategy values:**
- `rule` — simple rule-based match (tag + attribute lookup)
- `ml` — ML candidate ranker selected this replacement
- `llm` — LLM reasoning produced this replacement (highest quality)

---

### `tbl_ai.model_registry`

Registry of trained ML models. Tracks which model version is currently active for inference.

| Column | Type | Nullable | Default | Description |
|--------|------|----------|---------|-------------|
| `id` | UUID | NO | `gen_random_uuid()` | Primary key |
| `model_name` | VARCHAR(100) | NO | — | `noise_node_detector` · `html_cleaner_scorer` · `dynamic_id_detector` |
| `version` | VARCHAR(50) | NO | `'0.1.0'` | Semantic version string |
| `is_active` | BOOLEAN | NO | `FALSE` | Only one row per `model_name` should be `TRUE` at a time |
| `metrics_json` | JSON | NO | `{}` | Training metrics: accuracy, AUC, train/test gap |
| `file_path` | VARCHAR(1024) | NO | `''` | Path to the `.joblib` file on disk |
| `created_at` | TIMESTAMPTZ | NO | `NOW()` | Training/registration timestamp |

**The three registered models:**

| `model_name` | What it detects | Training accuracy |
|-------------|----------------|------------------|
| `noise_node_detector` | Script tags, ads, trackers, hidden nodes — remove from DOM | test=98.4% |
| `html_cleaner_scorer` | Whether an HTML node should be kept for selector analysis | test=99.2% |
| `dynamic_id_detector` | Whether an element's ID is stable vs auto-generated (CSS hash, random) | test=97.5% |

Models trained on real HTML from 9 public domains + 40% synthetic data mix.  
Files: `models/{model_name}.joblib` + `models/{model_name}_meta.json`

---

## Migration History

| Version | File | What Changed |
|---------|------|-------------|
| `001_initial_schema` | `alembic/versions/001_initial_schema.py` | Created `tbl_ai` schema + all 7 tables with VARCHAR(36) PKs |
| `002_add_missing_columns` | `alembic/versions/002_add_missing_columns.py` | Added `snapshots.raw_html`, `selectors.original_selector`, `selectors.status`, `selectors.framework` |
| `003_varchar_to_uuid` | `alembic/versions/003_varchar_to_uuid.py` | Converted all `id` / FK columns from VARCHAR(36) → native PostgreSQL UUID type |

**Run migrations:**
```bash
# Apply all pending migrations
docker exec ai-healer-api-1 alembic upgrade head

# Check current version
docker exec ai-healer-api-1 alembic current

# Roll back one version
docker exec ai-healer-api-1 alembic downgrade -1
```

---

## Connection & Configuration

```python
# src/config.py
DATABASE_URL = "postgresql+asyncpg://ai_healer:ai_healer_pass@db:5432/ai_healer"
```

```python
# src/db/database.py — async engine setup
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

engine = create_async_engine(settings.DATABASE_URL, echo=False, pool_size=10, max_overflow=20)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)
```

All queries use `async with AsyncSessionLocal() as session:` — never blocks the event loop.

---

## Indexes Summary

| Table | Indexed Columns | Purpose |
|-------|----------------|---------|
| `snapshots` | `url`, `dom_hash` | Fast duplicate detection on re-crawl |
| `selector_states` | `selector_id`, `snapshot_id` | Fast join queries in analysis pipeline |
| `chunks` | `snapshot_id` | Retrieve all chunks for a snapshot |
| `patches` | `selector_id` | List all patches for a given selector |
| `selectors` | (PK only) | Looked up by ID from selector_states |

---

## Foreign Key Constraints

| Constraint Name | From | To | On Delete |
|----------------|------|----|-----------|
| `selector_states_selector_id_fkey` | `selector_states.selector_id` | `selectors.id` | CASCADE |
| `selector_states_snapshot_id_fkey` | `selector_states.snapshot_id` | `snapshots.id` | CASCADE |
| `chunks_snapshot_id_fkey` | `chunks.snapshot_id` | `snapshots.id` | CASCADE |
| `patches_selector_id_fkey` | `patches.selector_id` | `selectors.id` | RESTRICT |
| `patches_job_id_fkey` | `patches.job_id` | `jobs.id` | SET NULL (nullable) |

---

## Quick Reference — Common Queries

```sql
-- All broken selectors
SELECT name, original_selector, status
FROM tbl_ai.selectors
WHERE status = 'broken' AND is_active = TRUE;

-- Latest snapshot for a URL
SELECT id, dom_hash, created_at
FROM tbl_ai.snapshots
WHERE url = 'https://app.example.com/login'
ORDER BY created_at DESC
LIMIT 1;

-- All proposed patches with confidence > 0.8
SELECT p.old_value, p.new_value, p.confidence, p.strategy, s.name
FROM tbl_ai.patches p
JOIN tbl_ai.selectors s ON s.id = p.selector_id
WHERE p.status = 'proposed' AND p.confidence > 0.8
ORDER BY p.confidence DESC;

-- Selector health history across snapshots
SELECT ss.created_at, st.is_broken, st.stability_score, st.breakage_probability
FROM tbl_ai.selector_states st
JOIN tbl_ai.snapshots ss ON ss.id = st.snapshot_id
WHERE st.selector_id = 'b1c2d3e4-f5a6-7890-abcd-ef1234567890'
ORDER BY ss.created_at DESC;

-- Jobs that failed in the last 24 hours
SELECT id, job_type, error_message, created_at
FROM tbl_ai.jobs
WHERE status = 'failed'
  AND created_at > NOW() - INTERVAL '24 hours'
ORDER BY created_at DESC;
```

---

## pgAdmin Access

pgAdmin is included in the Docker Compose stack for visual database inspection.

| Setting | Value |
|---------|-------|
| URL | `http://localhost:5050` |
| Login email | `admin@aihealer.com` |
| Login password | `admin` |
| DB host (inside Docker) | `db` |
| DB port | `5432` |
| DB name | `ai_healer` |
| DB user | `ai_healer` |
| DB schema | `tbl_ai` |
