"""
Base agent — structured logging, artifact persistence, LLM inference.

All agents (API 1 healer pipeline) AND LLMAgent (API 2) use call_model()
as the single entry point for inference. OpenRouter is the active provider.
The local HuggingFace/model-server implementation remains below as commented
rollback code.

Inference routing inside call_model():
  1. POST to OpenRouter chat/completions
  2. Old local model-server / ModelManager path is preserved in comments
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)


# ── Single inference entry point ──────────────────────────────────────────────
# Used by BaseAgent.call_llm() AND LLMAgent — one place to change routing.

async def call_model(
    prompt: str,
    temperature: float = 0.1,
    max_tokens: int = 2048,
) -> str:
    """
    Send a prompt to the active LLM and return the response text.

    TESTING  (current): OpenRouter → Gemini fallback (cloud APIs, no GPU needed)
    PRODUCTION (switch): Local HuggingFace model in ./models/ — see commented block below.

    Both API 1 (HealerAgent) and API 2 (LLMAgent) call this function.
    """
    from src.config import get_settings
    settings = get_settings()

    # ── PRODUCTION: Local HuggingFace model ───────────────────────────────────
    # Uncomment this block for production. Comment out the OpenRouter + Gemini
    # sections below. Model files must be present in ./models/mistral-7b/ or
    # ./models/mistral-nemo/ (downloaded via HuggingFace Hub).
    #
    # Two sub-modes, controlled by MODEL_SERVER_URL in .env / docker-compose:
    #
    #   A) Docker  — set MODEL_SERVER_URL=http://model-server:8001
    #      The model-server container loads Mistral once at startup and keeps it
    #      in RAM. Restarting the api container does NOT reload the model.
    #      docker-compose api service must have:
    #        depends_on: { model-server: { condition: service_healthy } }
    #
    #   B) Local dev — leave MODEL_SERVER_URL unset
    #      ModelManager loads the model in-process (via main.py startup_check).
    #      First load takes 1-3 min; stays in RAM for the process lifetime.
    #
    # _model_server = os.environ.get("MODEL_SERVER_URL", "").rstrip("/")
    # if _model_server:
    #     # Docker path: HTTP call to model-server container
    #     import httpx
    #     async with httpx.AsyncClient(timeout=120.0) as client:
    #         resp = await client.post(
    #             f"{_model_server}/generate",
    #             json={
    #                 "prompt": prompt,
    #                 "temperature": temperature,
    #                 "max_tokens": max_tokens,
    #             },
    #         )
    #         resp.raise_for_status()
    #         return resp.json()["response"]
    # else:
    #     # In-process path: ModelManager (loaded at startup via main.py lifespan)
    #     from src.agents.model_manager import ModelManager
    #     loaded = ModelManager.get_instance().get_loaded()
    #     if loaded is None:
    #         raise RuntimeError(
    #             "Local model not loaded yet — startup_check() still running. "
    #             "Wait for 'agent_model_loaded' in startup logs before sending requests."
    #         )
    #     hf_id, model, tokenizer = loaded
    #     return await asyncio.get_event_loop().run_in_executor(
    #         None, _generate_sync, model, tokenizer, prompt, temperature, max_tokens
    #     )

    # ── TESTING: OpenRouter ───────────────────────────────────────────────────
    # Comment this section out when switching to the local model block above.
    openrouter_key = (
        settings.OPENROUTER_API_KEY.get_secret_value()
        if settings.OPENROUTER_API_KEY else ""
    )
    if openrouter_key and openrouter_key != "your_api_key_here":
        try:
            from src.llm.openrouter import OpenRouterProvider
            provider = OpenRouterProvider(
                api_key=openrouter_key,
                model=settings.OPENROUTER_MODEL,
                base_url=settings.OPENROUTER_BASE_URL,
            )
            return await provider.generate_completion(
                prompt, temperature=temperature, max_tokens=max_tokens,
            )
        except Exception as exc:
            logger.warning("call_model: OpenRouter failed, trying Gemini: %s", exc)

    # ── TESTING: Gemini fallback ──────────────────────────────────────────────
    # Comment this section out when switching to the local model block above.
    gemini_key = (
        settings.GEMINI_API_KEY.get_secret_value()
        if settings.GEMINI_API_KEY else ""
    )
    if gemini_key:
        from src.llm.gemini import GeminiProvider
        provider = GeminiProvider(api_key=gemini_key, model=settings.GEMINI_MODEL)
        return await provider.generate_completion(
            prompt, temperature=temperature, max_tokens=max_tokens,
        )

    raise RuntimeError(
        "No LLM provider available. Set OPENROUTER_API_KEY or GEMINI_API_KEY in .env"
    )


def _get_model_name() -> Optional[str]:
    """Return the loaded model's HF id. Cached after the first call."""
    global _cached_model_name
    if _cached_model_name:
        return _cached_model_name

    # TESTING: return OpenRouter model name
    from src.config import get_settings
    _cached_model_name = get_settings().OPENROUTER_MODEL
    return _cached_model_name

    # PRODUCTION: uncomment below and remove the two lines above when switching
    # to the local HuggingFace model.
    #
    # _model_server_url = os.environ.get("MODEL_SERVER_URL", "").rstrip("/")
    # if _model_server_url:
    #     try:
    #         import httpx
    #         r = httpx.get(f"{_model_server_url}/health", timeout=5)
    #         if r.status_code == 200:
    #             _cached_model_name = r.json().get("model")
    #     except Exception:
    #         pass
    #     return _cached_model_name
    # from src.agents.model_manager import ModelManager
    # _cached_model_name = ModelManager.get_instance().get_best_model_name()
    # return _cached_model_name


_cached_model_name: Optional[str] = None


# ── BaseAgent ─────────────────────────────────────────────────────────────────

class BaseAgent(ABC):
    """Abstract base for InvestigatorAgent, HealerAgent, ValidatorAgent."""

    def __init__(self, run_id: str):
        self.run_id = run_id
        self.artifacts_dir = Path("data/agents") / run_id
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.logger = logging.getLogger(f"src.agents.{self.__class__.__name__.lower()}")
        self._timers: dict[str, float] = {}

    # ── Artifact persistence ───────────────────────────────────────────────────

    def save_artifact(self, name: str, data: Any) -> Path:
        """Save data as JSON (dict/list) or raw text to the run's artifact dir."""
        path = self.artifacts_dir / name
        try:
            if isinstance(data, (dict, list)):
                path.write_text(
                    json.dumps(data, indent=2, default=str, ensure_ascii=False),
                    encoding="utf-8",
                )
            else:
                path.write_text(str(data), encoding="utf-8")
            self.logger.debug(
                "[%s] Saved artifact %s (%d bytes)",
                self.__class__.__name__, name, path.stat().st_size,
            )
        except Exception as exc:
            self.logger.warning(
                "[%s] Could not save artifact %s: %s",
                self.__class__.__name__, name, exc,
            )
        return path

    # ── Inference ──────────────────────────────────────────────────────────────

    async def call_llm(
        self,
        prompt: str,
        model: Optional[str] = None,  # unused — single model is always used
        temperature: float = 0.1,
        max_tokens: int = 2048,
    ) -> str:
        """Run inference via call_model() and log timing."""
        t0 = time.monotonic()
        result = await call_model(prompt, temperature, max_tokens)
        self.logger.info(
            "[%s] Inference done  elapsed=%.1fs",
            self.__class__.__name__, time.monotonic() - t0,
        )
        return result

    # ── Timing helpers ─────────────────────────────────────────────────────────

    def start_timer(self, step: str) -> None:
        self._timers[step] = time.monotonic()

    def elapsed(self, step: str) -> float:
        return time.monotonic() - self._timers.get(step, time.monotonic())

    # ── Abstract ───────────────────────────────────────────────────────────────

    @abstractmethod
    async def run(self, **kwargs) -> dict:
        """Execute the agent. Returns agent-specific output dict."""
        ...


# ── Synchronous inference (runs in thread executor) ───────────────────────────

def _generate_sync(
    model,
    tokenizer,
    prompt: str,
    temperature: float,
    max_new_tokens: int,
) -> str:
    """
    Format prompt as a chat message, run model.generate(), return decoded text.

    Uses tokenizer.apply_chat_template() for proper Mistral Instruct formatting:
      <s>[INST] {prompt} [/INST]
    Falls back to plain prompt if chat template unavailable.
    """
    import torch

    messages = [{"role": "user", "content": prompt}]
    input_device = _resolve_inference_device(model)

    def _move_to_device(value):
        if input_device is None or not hasattr(value, "to"):
            return value
        try:
            return value.to(input_device)
        except Exception:
            # Some accelerate/device_map setups prefer CPU inputs.
            return value

    # Apply chat template (Mistral Instruct format)
    try:
        encoded_inputs = tokenizer.apply_chat_template(
            messages,
            add_generation_prompt=True,
            return_tensors="pt",
        )
    except Exception:
        # Tokenizer has no chat template — encode raw prompt
        encoded_inputs = tokenizer.encode(prompt, return_tensors="pt")

    generation_inputs: dict[str, Any]
    prompt_input_ids = encoded_inputs

    if hasattr(encoded_inputs, "items"):
        generation_inputs = {
            key: _move_to_device(value)
            for key, value in encoded_inputs.items()
        }
        prompt_input_ids = generation_inputs["input_ids"]
    else:
        prompt_input_ids = _move_to_device(encoded_inputs)
        generation_inputs = {"input_ids": prompt_input_ids}

    with torch.no_grad():
        output_ids = model.generate(
            **generation_inputs,
            max_new_tokens=max_new_tokens,
            temperature=max(temperature, 1e-6),
            do_sample=temperature > 0.05,
            pad_token_id=tokenizer.eos_token_id,
            eos_token_id=tokenizer.eos_token_id,
        )

    # Decode only the newly generated tokens (not the input prompt)
    new_token_ids = output_ids[0][prompt_input_ids.shape[-1]:]
    return tokenizer.decode(new_token_ids, skip_special_tokens=True).strip()


def _resolve_inference_device(model):
    """Best-effort device selection for plain and accelerate-managed models."""
    try:
        device = getattr(model, "device", None)
        if device is not None and str(device) != "meta":
            return device
    except Exception:
        pass

    hf_device_map = getattr(model, "hf_device_map", None) or {}
    for mapped_device in hf_device_map.values():
        if mapped_device not in {"disk", "cpu", "meta"}:
            return mapped_device

    for mapped_device in hf_device_map.values():
        if mapped_device not in {"disk", "meta"}:
            return mapped_device

    return None
