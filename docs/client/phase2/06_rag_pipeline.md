# Module 6 — RAG Pipeline

**Phase:** 2 | **Week:** 6  
**Files:** `src/core/rag/rag_pipeline.py`, `src/core/rag/context_builder.py`, `src/core/rag/retriever.py`

---

## What Was Built

The RAG (Retrieval-Augmented Generation) Pipeline is the bridge between the Vector Store and the LLM. Instead of sending the entire page to the LLM (expensive, slow, hits token limits), the RAG Pipeline retrieves only the most relevant chunks and builds a focused context window — then sends that to the LLM for reasoning.

---

## What is RAG?

**Without RAG:**
```
LLM receives: entire 200KB page HTML + broken selector
LLM produces: best guess based on noisy context
Problems: slow, expensive, often wrong due to noise
```

**With RAG:**
```
1. Embed the broken selector into a query vector
2. Search ChromaDB for the 5 most similar DOM chunks
3. Build a focused context: only those 5 chunks
4. LLM receives: 5 focused chunks + broken selector
5. LLM produces: accurate replacement selector
Benefits: fast, cheap, high-quality context
```

---

## Pipeline Flow

```
Input: broken_selector, snapshot_id, page_url
          ↓
[1] Retriever.embed(broken_selector)
    → query_vector [384 floats]
          ↓
[2] ChromaDB.search(query_vector, filters={url: page_url}, top_k=5)
    → List[ChunkResult]
          ↓
[3] ContextBuilder.build(broken_selector, chunks, page_url)
    → structured prompt string
          ↓
[4] FallbackLLMProvider.generate_completion(prompt)
    → LLM response text
          ↓
[5] LLMParser.extract_json(response)
    → {selector, confidence, explanation}
          ↓
Output: healed_selector (e.g., "button[data-testid='login-submit-btn']")
```

---

## Retriever

The `Retriever` class handles query embedding and vector search:

```python
class Retriever:
    async def retrieve(
        self,
        query: str,
        snapshot_id: str,
        url: str,
        top_k: int = 5,
    ) -> list[ChunkResult]:
        vector = self.embedding_service.encode(query)
        results = await self.chroma_store.search(
            vector=vector,
            filters={"snapshot_id": snapshot_id},
            top_k=top_k,
        )
        return results
```

**Why filter by snapshot_id?** The same URL may have been crawled multiple times as the page changes. The snapshot_id ensures the RAG pipeline retrieves context from the specific DOM version where the selector broke — not an older version of the page.

---

## ContextBuilder — Prompt Construction

The `ContextBuilder` assembles the retrieved chunks into a structured LLM prompt:

```python
HEAL_PROMPT_TEMPLATE = """\
You are an expert UI testing engineer specialising in CSS selectors and XPath.

## Task
The following selector is broken (no longer matches any element on the page):
Broken selector: {broken_selector}

## Page Context
URL: {url}

## Relevant DOM Sections (retrieved by semantic similarity)
{context_chunks}

## Instructions
1. Identify which element the broken selector was likely targeting
2. Find a stable replacement selector from the DOM sections above
3. Prefer: data-testid > aria-label > role > stable class > text content
4. Avoid: auto-generated IDs, hash-suffixed classes, positional selectors

## Output (JSON only)
{{
  "healed_selector": "...",
  "confidence": 0.0-1.0,
  "explanation": "...",
  "selector_type": "css|xpath"
}}
"""
```

The `context_chunks` are the top-5 retrieved HTML chunks, formatted with their similarity scores and chunk types.

---

## Selector Priority Hierarchy

The RAG prompt instructs the LLM to follow this priority order when selecting replacements:

| Priority | Attribute | Example | Reason |
|----------|-----------|---------|--------|
| 1 | `data-testid` | `[data-testid="login-btn"]` | Purpose-built for testing — developers add these intentionally |
| 2 | `aria-label` | `[aria-label="Sign in"]` | Accessibility attribute — stable by design |
| 3 | `role` | `button[role="submit"]` | Semantic role — rarely changes |
| 4 | Stable class | `.login-form__submit` | BEM-named classes — stable across builds |
| 5 | Text content | `button:has-text("Sign In")` | Last resort — fragile to copy changes |
| ❌ | Auto-generated ID | `#btn-1748291029` | Never — timestamp-based, breaks immediately |

---

## Integration with Selector Matching

The RAG pipeline operates as the second-level healing strategy after rule-based matching fails:

```
POST /heal/sync
    ↓
[1] RuleHealer: simple rule-based ID/class substitution
    → if confidence ≥ 0.75: return immediately
    ↓
[2] RAG Pipeline: retrieve context + LLM reasoning  ← this module
    → if confidence ≥ 0.6: return
    ↓
[3] LLMHealer: direct LLM with full HTML (fallback)
    → always returns best-effort result
```

---

## Performance Characteristics

| Operation | Typical Latency |
|-----------|----------------|
| Embed query | ~8ms (local, all-MiniLM-L6-v2) |
| ChromaDB search (top-5) | ~15ms |
| Context building | <1ms |
| LLM completion (Gemini) | 800–1500ms |
| **Total pipeline** | **~1–2 seconds** |

The RAG approach keeps LLM calls focused — a typical context window is 800–1200 tokens versus 15,000+ tokens if the full page were sent.
