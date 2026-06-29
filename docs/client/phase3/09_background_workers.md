# Module 9 — Background Workers

**Phase:** 3 | **Week:** 9  
**Files:** `src/workers/tasks/`, `src/workers/celery_app.py`, `src/workers/beat_schedule.py`

---

## What Was Built

Background Workers handle all long-running operations asynchronously — so API requests return immediately while the system processes work in the background. This is critical for operations like ingesting a full website (which may take 10–30 seconds) or healing multiple selectors at once.

---

## Why Background Workers?

HTTP has a 30-second timeout by default. Crawling a web page, generating embeddings, calling an LLM, and storing results can easily exceed this. Without background workers:

```
Client: POST /ingest/url
Server: [crawls page... 8s] [chunks HTML... 2s] [embeds chunks... 3s] [stores... 1s]
Total: 14 seconds ← clients timeout, mobile networks disconnect, load balancers cut connections
```

With background workers:
```
Client: POST /ingest/url
Server: [creates job record] → returns job_id in 50ms
Worker: [processes everything in background]
Client: GET /jobs/{job_id} → polls until status="success"
```

---

## Celery + Redis Architecture

**Celery** is the task queue framework. **Redis** is the message broker that holds the queue.

```
API receives request
    ↓
Creates job record (status="pending") in SQLite
    ↓
Publishes task to Redis queue
    ↓
Returns job_id to client (50ms response)
    ↓
[Background] Celery worker picks up task from Redis
    ↓
Worker executes task
    ↓
Worker updates job record (status="success" or "failed")
    ↓
Client polls GET /jobs/{job_id} until complete
```

---

## Three Specialised Worker Types

Each worker type has its own Celery queue and dedicated Docker container:

### Worker: Ingestion (`worker-ingestion`)

Handles `POST /ingest/url` tasks:
1. Launch Playwright browser (headless Chromium)
2. Navigate to URL, handle login if credentials provided
3. Wait for page to fully load (`networkidle`)
4. Capture full rendered HTML
5. Run DOM Normalization (Tier 1 + Tier 2 ML cleaning)
6. Run HybridChunker to split into semantic chunks
7. Generate embeddings for each chunk
8. Store chunks in SQLite + ChromaDB
9. Mark job `success`

**Queue:** `ingestion`  
**Concurrency:** 2 workers (Playwright is memory-intensive)

### Worker: Analysis (`worker-analysis`)

Handles `POST /analyze/` tasks:
1. Load snapshot from DB
2. Load all tracked selectors for the URL
3. Test each selector against the current DOM
4. Mark broken selectors in `selector_states` table
5. Trigger healing jobs for broken selectors
6. Mark job `success`

**Queue:** `analysis`  
**Concurrency:** 4 workers (CPU-bound, no browser)

### Worker: Healing (`worker-healing`)

Handles `POST /heal/` tasks:
1. Load broken selector + DOM snapshot
2. Run RAG Pipeline (retrieve relevant chunks)
3. Call LLM Router for selector replacement
4. Run ML Candidate Ranker
5. Store patch proposal
6. Update selector state
7. Mark job `success`

**Queue:** `healing`  
**Concurrency:** 4 workers

---

## Celery Beat — Scheduled Tasks

Celery Beat runs scheduled background tasks on a cron-like schedule:

```python
CELERYBEAT_SCHEDULE = {
    "health-check-all-selectors": {
        "task": "workers.tasks.analysis.check_all_selectors",
        "schedule": crontab(minute="*/15"),  # Every 15 minutes
    },
    "cleanup-old-jobs": {
        "task": "workers.tasks.maintenance.cleanup_old_jobs",
        "schedule": crontab(hour="2", minute="0"),  # Daily at 2am
    },
}
```

This means broken selectors are automatically detected within 15 minutes of a page change — without any user action.

---

## Job Status Tracking

Every background operation has a job record in the `jobs` table:

```
jobs.status values:
  "pending"    → task dispatched, not yet started
  "processing" → worker is actively running
  "success"    → completed successfully
  "failed"     → failed with error_message populated

API polling:
  GET /api/v1/jobs/{job_id}
  Response: {status, result_json, error_message, created_at, updated_at}
```

---

## Monitoring — Flower Dashboard

Flower is a real-time Celery monitoring web UI running at `http://localhost:5555`:

- Live view of all active workers
- Queue depths (pending task counts per queue)
- Task history (completed, failed, retried)
- Worker resource usage (CPU, memory)
- Ability to manually revoke stuck tasks

This gives full operational visibility without needing to check Docker logs.
