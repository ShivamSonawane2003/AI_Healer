# Module 3 — Chunking Engine

**Phase:** 1 | **Week:** 3  
**Files:** `src/core/chunking/hybrid_chunker.py`, `src/core/chunking/dom_chunker.py`, `src/core/chunking/semantic_chunker.py`, `src/core/chunking/react_chunker.py`

---

## What Was Built

The Chunking Engine splits captured HTML or source code into meaningful, bite-sized segments for storage and vector search. Chunking is the bridge between raw DOM capture and the AI pipeline — without proper chunking, the entire page is one giant blob that is too large to embed, search, or reason about.

---

## Why Chunking Is Necessary

A typical web application page can be 50,000–200,000 characters of HTML. Problems with storing this as a single unit:

- **Embedding models have input limits** — `all-MiniLM-L6-v2` accepts a maximum of 512 tokens. A 50KB page far exceeds this.
- **Retrieval quality degrades** — searching a 50KB blob for "login button context" returns the entire page, not the relevant section
- **LLM context windows are precious** — sending a full page to an LLM wastes tokens on irrelevant content
- **Semantic meaning is diluted** — a single vector for an entire page captures nothing specific

The solution: split the page into meaningful chunks, embed each chunk separately, store them, and retrieve only the relevant ones when needed.

---

## HybridChunker — Strategy Selection

The `HybridChunker` is the entry point. It inspects the file type and routes to the appropriate specialist chunker:

```python
class HybridChunker:
    def chunk(self, content, metadata=None):
        file_type = metadata.get("file_type", "html")

        if file_type in ("jsx", "tsx", "vue", "svelte"):
            return self.react.chunk(content)     # Component-aware splitting

        if file_type == "html":
            return self.dom.chunk(content)       # Semantic DOM splitting

        return self.semantic.chunk(content)      # Fallback: token-based splitting
```

---

## DOMChunker — Semantic HTML Splitting

The primary chunker for web pages. Instead of splitting by character count (which would cut in the middle of a form or a button's context), `DOMChunker` splits along **semantic HTML boundaries**.

**Semantic landmark tags used as split points:**
- `<nav>` — Navigation sections
- `<header>` — Page header
- `<main>` — Main content area
- `<section>` — Content sections
- `<form>` — Form containers (critical for login/checkout pages)
- `<footer>` — Page footer
- `<article>` — Article content
- `<aside>` — Sidebar content

**Why this matters:** A login form chunk contains the email input, password input, and submit button together. When the selector for the submit button breaks, the RAG system retrieves the form chunk — which contains all the surrounding context needed to understand and fix it.

**Chunk output format:**
```python
Chunk(
    content="<form id='login-form'>...<button data-testid='submit'>Sign In</button></form>",
    metadata={
        "chunk_type": "form",
        "chunk_index": 2,
        "token_count": 87,
        "node_type": "form",
    }
)
```

---

## ReactChunker — Component-Aware Splitting

Handles `.jsx`, `.tsx`, `.vue`, and `.svelte` files — frontend component source code rather than rendered HTML.

React source code has a different structure than HTML:
- Components are functions or classes, not HTML tags
- JSX mixes JavaScript and HTML-like syntax
- Props replace HTML attributes
- State management is interleaved with markup

`ReactChunker` identifies component boundaries (function declarations, class declarations, exported components) and splits along those boundaries rather than at HTML semantic tags. This ensures that a component's JSX template, its event handlers, and its selector strings stay together in the same chunk.

---

## SemanticChunker — Token-Based Fallback

Used when the file type is plain text, CSS, JSON, or any format that doesn't have HTML or JSX structure. Splits by token count with overlap to preserve context across boundaries.

```
MAX_CHUNK_TOKENS = 512
CHUNK_OVERLAP_TOKENS = 64
```

The 64-token overlap ensures that a selector or class name mentioned at the end of one chunk also appears at the start of the next, so retrieval can find it from either chunk.

---

## Chunk Storage

After chunking, each chunk is stored in two places:

**Database (SQLite):**
```sql
chunks (
    id UUID PRIMARY KEY,
    snapshot_id FK → snapshots,
    chunk_index INTEGER,
    text_content TEXT,    -- plain text for keyword search
    html_content TEXT,    -- raw HTML for LLM context
    tokens INTEGER,
    node_type VARCHAR(100)
)
```

**Vector Store (ChromaDB):**
- Each chunk is embedded to a 384-dimensional vector using `all-MiniLM-L6-v2`
- Stored with metadata for filtered retrieval (by URL, by snapshot, by chunk type)
- Enables semantic similarity search across all chunks

---

## Example: Chunking a Login Page

**Input:** Full login page HTML (4,200 chars)

**Output after DOMChunker:**

| Chunk | Content | Tokens |
|-------|---------|--------|
| 0 | `<header>` — Logo, navigation links | 43 |
| 1 | `<main>` → hero section, marketing copy | 128 |
| 2 | `<form id="login-form">` — email, password, submit button | 87 |
| 3 | `<footer>` — copyright, links | 31 |

When the login submit button selector breaks, **only Chunk 2** is retrieved for analysis — not the marketing copy or the footer. The LLM receives exactly the relevant context.

---

## Configuration

```python
MAX_CHUNK_TOKENS = 512     # Max tokens per chunk
CHUNK_OVERLAP_TOKENS = 64  # Overlap between adjacent chunks
```

Both values are configurable via environment variables.
