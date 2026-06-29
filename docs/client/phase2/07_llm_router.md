# Module 7 — LLM Router

**Phase:** 2 | **Week:** 7  
**Files:** `src/core/llm/fallback_provider.py`, `src/core/llm/llm_parser.py`, `src/core/llm/providers/`

---

## What Was Built

The LLM Router is a multi-provider fallback chain that ensures AI-Healer always has access to an LLM — even when the primary provider is offline, has exhausted its quota, or returns an error. It abstracts all LLM calls behind a single interface used by every AI feature in the platform.

---

## The Problem: LLM Reliability

Depending on a single LLM provider creates fragile systems:

- **API outages** — cloud providers have downtime
- **Rate limits** — Gemini free tier has daily quota limits
- **Model deprecation** — `gemini-1.5-pro` was deprecated mid-project (encountered in production)
- **Network unavailability** — developer environments may be air-gapped

The LLM Router solves this with an automatic fallback chain: try each provider in sequence, advance to the next on failure, return the first successful response.

---

## Fallback Chain

```
Request arrives
      ↓
[1] Ollama (local LLM — Qwen2.5 7B running in Docker)
      → if unavailable or times out (10s): advance to [2]
      ↓
[2] Gemini (Google Cloud — gemini-2.5-flash-lite)
      → if quota exhausted or error: advance to [3]
      ↓
[3] OpenAI (GPT-4o-mini)
      → if all fail: return graceful fallback response
```

**Confidence gate:** If any provider returns a response with confidence ≥ 0.6, the chain stops. A low-confidence Ollama response does NOT automatically advance to Gemini — the confidence threshold is checked first.

---

## Provider Implementations

### Ollama (Local)

```python
class OllamaProvider:
    base_url = settings.OLLAMA_BASE_URL  # http://ollama:11434
    model = "qwen2.5:7b"
    timeout = 10  # seconds — fast-fail if local LLM is slow

    async def generate_completion(self, prompt: str) -> str:
        # POST /api/generate — Ollama REST API
        # Returns text, no API cost
```

**Why Ollama first:** Zero cost, zero network latency, zero quota concerns. For developers running AI-Healer locally, this is the default path.

### Gemini (Google Cloud)

```python
class GeminiProvider:
    model = settings.GEMINI_MODEL  # "gemini-2.5-flash-lite"
    api_key = settings.GEMINI_API_KEY

    async def generate_completion(self, prompt: str) -> str:
        # Google Generative AI SDK
        # Falls back to OpenAI if 429 (quota) or 404 (model deprecated)
```

**Model lifecycle issue encountered:** During the project, `gemini-1.5-pro` was deprecated (404 error). Then `gemini-2.0-flash` hit daily quota limits. The solution was updating `GEMINI_MODEL` in config — the router requires no code changes since the model name is configurable.

### OpenAI (Cloud Fallback)

```python
class OpenAIProvider:
    model = "gpt-4o-mini"
    api_key = settings.OPENAI_API_KEY
    timeout = 30  # seconds

    async def generate_completion(self, prompt: str) -> str:
        # OpenAI SDK — most reliable but has per-token cost
```

---

## FallbackLLMProvider — Orchestrator

```python
class FallbackLLMProvider:
    providers = [OllamaProvider(), GeminiProvider(), OpenAIProvider()]

    async def generate_completion(self, prompt: str) -> str:
        for provider in self.providers:
            try:
                response = await provider.generate_completion(prompt)
                if response:
                    return response
            except Exception as e:
                log.warning(f"{provider.__class__.__name__} failed: {e}")
                continue
        return ""  # All providers exhausted
```

Every AI feature in the project calls `get_llm_provider()` to get a singleton instance of this class — ensuring the fallback logic is centralised and consistent.

---

## LLMParser — Response Extraction

LLM responses are unstructured text. The `LLMParser` extracts structured data reliably:

```python
class LLMParser:
    def extract_json(self, raw: str) -> dict:
        # 1. Try to parse the entire response as JSON
        # 2. Try to extract JSON from markdown code block: ```json {...} ```
        # 3. Try to find the first { ... } block via regex
        # 4. Return empty dict on failure

    def extract_code_block(self, raw: str, language="python") -> str:
        # Extract content from: ```python ... ```
        # Returns the code string, or the raw response if no block found
```

**Why this matters:** LLMs often wrap JSON in markdown fences or add explanatory text before/after. The parser handles all common formats so upstream code always receives a clean dict — no JSON parsing errors propagate to the API response.

---

## Configuration

All LLM settings are controlled via environment variables — no code changes needed to switch providers or models:

```bash
# .env
OLLAMA_BASE_URL=http://ollama:11434
GEMINI_API_KEY=AIza...
GEMINI_MODEL=gemini-2.5-flash-lite
OPENAI_API_KEY=sk-proj-...
```

---

## Features Using the LLM Router

Every AI-powered feature in the project routes through `get_llm_provider()`:

| Feature | What it asks the LLM |
|---------|----------------------|
| Selector Healing (`/heal/sync`) | "What is the replacement for this broken CSS selector?" |
| DOM Analysis (`/analyze/`) | "What selectors on this page are at risk of breaking?" |
| Test Failure Analysis (`/test/analyze`) | "Analyze this traceback and suggest Python fixes" |
| Chunk Summarization | "Summarize this DOM section in one sentence" |

All features get the same fallback protection without duplicating any LLM-handling code.
