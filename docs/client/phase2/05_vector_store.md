# Module 5 — Vector Store

**Phase:** 2 | **Week:** 5  
**Files:** `src/core/embeddings/embedding_service.py`, `src/core/vector_store/chroma_store.py`, `src/db/repositories/chunk_repo.py`

---

## What Was Built

The Vector Store is the memory layer of AI-Healer. It stores every DOM chunk as a mathematical vector — a list of 384 numbers that encodes the semantic meaning of the HTML. When a selector breaks, the system searches this memory to find the most similar DOM context it has seen before, enabling the LLM to produce accurate, context-aware fixes.

---

## Why Vector Search?

Traditional keyword search ("find chunks containing `#login-form`") only works if the selector string is present verbatim. But when a selector breaks, the page's HTML has already changed — the old selector string may no longer exist in the new DOM.

Vector search finds chunks that are **semantically similar** — even if they use different words:

```
Query: "login form with email and password inputs"

Results (by similarity):
  0.94 → <form id="login-form"><input type="email">...<input type="password">...
  0.87 → <form class="auth-form"><input name="username">...<input name="pass">...
  0.31 → <table class="pricing-table">...</table>   ← far away, correctly ignored
```

This lets the LLM retrieve relevant DOM context even when the exact selector string has changed.

---

## Embedding Model: all-MiniLM-L6-v2

Each chunk is converted to a 384-dimensional vector using the `all-MiniLM-L6-v2` model from sentence-transformers.

**Why this model:**
- Runs entirely locally — no API calls, no network latency, no cost
- 384 dimensions: small enough for fast search, large enough for accurate semantic similarity
- Optimised for sentence/paragraph embedding (exactly our use case)
- Widely used and well-tested in production RAG systems
- Open-source (Apache 2.0 licence)

**Embedding generation:**
```python
from sentence_transformers import SentenceTransformer

model = SentenceTransformer("all-MiniLM-L6-v2")
vector = model.encode("login form submit button")
# → [0.023, -0.187, 0.445, ..., 0.091]  (384 floats)
```

The embedding is computed once per chunk at ingestion time and stored. No re-embedding is needed at query time.

---

## ChromaDB — Vector Database

ChromaDB is used as the persistent vector store. It stores vectors, their metadata, and supports fast approximate nearest-neighbour search.

**Why ChromaDB over Pinecone/Weaviate/FAISS:**

| Option | Reason Not Used |
|--------|----------------|
| Pinecone | Managed SaaS — external dependency, cost, latency |
| Weaviate | Heavy deployment footprint for this scale |
| FAISS | Flat file — no metadata filtering, no persistence built-in |
| **ChromaDB** | Lightweight, file-based, runs in the same Docker container, free |

**Collection structure:**
```
Collection: "dom_chunks"
  Document: chunk.html_content (text)
  Embedding: [384 floats] (pre-computed by all-MiniLM-L6-v2)
  Metadata:
    chunk_id:    UUID
    snapshot_id: UUID
    url:         "https://app.example.com/login"
    node_type:   "form"
    chunk_index: 2
```

---

## Dual Storage: SQLite + ChromaDB

Chunks are stored in **two places simultaneously**:

```
Ingestion
    ↓
DOMChunker produces chunks
    ↓
    ├── SQLite (via chunk_repo)
    │     id, snapshot_id, text_content, html_content, tokens, node_type
    │     Purpose: structured queries, JOIN with selectors table, admin APIs
    │
    └── ChromaDB
          embedding vector + metadata
          Purpose: semantic similarity search
```

**Why keep both?**
- SQLite answers questions like "what chunks belong to snapshot X?" efficiently with SQL
- ChromaDB answers questions like "which chunks are most similar to this broken selector?" efficiently with vector math
- The two are kept in sync: every chunk has the same UUID in both stores

---

## Search API

The vector store exposes a simple search interface used by the RAG Pipeline (Module 6):

```python
results = await chroma_store.search(
    query="submit button in login form",
    top_k=5,
    filters={"url": "https://app.example.com/login"}
)
# Returns: List[ChunkResult] with text, similarity score, metadata
```

Filtering by URL ensures the RAG pipeline only searches chunks from the same page where the broken selector was found — no cross-contamination between different sites.

---

## Storage Metrics

At project completion, the vector store contained:

| Metric | Value |
|--------|-------|
| Embedding model | all-MiniLM-L6-v2 |
| Vector dimensions | 384 |
| Similarity metric | Cosine similarity |
| Storage backend | ChromaDB (file-based) |
| Query speed | ~15ms for top-5 search over 1,000 chunks |
