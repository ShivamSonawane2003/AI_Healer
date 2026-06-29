"""
Model manager for agent local LLMs.

Downloads models directly to ./models/ via HuggingFace Hub.
Loads and holds them in memory with transformers. No Ollama dependency.

Model hierarchy (first available wins, 7B is primary):
  1. mistralai/Mistral-7B-Instruct-v0.3    → ./models/mistral-7b/     (7B)
  2. mistralai/Mistral-Nemo-Instruct-2407  → ./models/mistral-nemo/   (12B, upgrade)

Loading strategy:
  - With bitsandbytes + CUDA:   4-bit quantization (~3.5 GB VRAM for 7B)
  - Without bitsandbytes, CUDA: float16 on CUDA / float32 on CPU
  - device_map="auto" lets accelerate handle VRAM/RAM placement

Startup:
  - startup_check() is called once from main.py lifespan (non-blocking)
  - Checks which model dirs are complete (config.json + .safetensors weight files)
  - Loads the best already-complete model immediately (background thread)
  - If nothing complete, downloads PRIMARY model (7B) only — avoids pulling 12B on first run
  - Agents call get_loaded() which returns (hf_id, model, tokenizer) or None
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# ── Model catalogue ────────────────────────────────────────────────────────────
#  7B is PRIMARY (downloaded on first run, fits 6 GB VRAM with 4-bit or ~14 GB RAM).
#  12B is UPGRADE only — only used if already downloaded; never auto-downloaded.
PREFERRED_MODELS: list[dict] = [
    {
        "hf_id":       "mistralai/Mistral-7B-Instruct-v0.3",
        "local_dir":   "mistral-7b",
        "display":     "Mistral 7B Instruct",
    },
    {
        "hf_id":       "mistralai/Mistral-Nemo-Instruct-2407",
        "local_dir":   "mistral-nemo",
        "display":     "Mistral Nemo 12B",
    },
]

_STATE_FILE = Path("data/agent_model_state.json")


class ModelManager:
    """Singleton: downloads, loads, and exposes the local Mistral model."""

    _instance: Optional["ModelManager"] = None
    _lock = threading.Lock()

    def __init__(self, models_dir: str = "./models"):
        self.models_dir = Path(models_dir)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        # Loaded model state: (hf_id, model, tokenizer) or None
        self._loaded: Optional[tuple] = None
        self._load_lock = threading.Lock()
        self._state: dict = {}
        self._load_state()

    @classmethod
    def get_instance(cls) -> "ModelManager":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    from src.config import get_settings
                    s = get_settings()
                    cls._instance = cls(models_dir=s.ML_MODELS_DIR)
        return cls._instance

    # ── Public API ─────────────────────────────────────────────────────────────

    def get_loaded(self) -> Optional[tuple]:
        """
        Returns (hf_id, model, tokenizer) if a model is loaded, else None.
        Agents call this before inference.
        """
        return self._loaded

    def get_best_model_name(self) -> Optional[str]:
        """Returns hf_id of the best currently loaded model, or None."""
        if self._loaded:
            return self._loaded[0]
        return None

    async def startup_check(self) -> None:
        """
        Startup check:
          1. Find which models are fully downloaded (config.json + .safetensors)
          2. Load the best available model into memory before the app serves traffic
          3. If nothing is ready, download ONLY the primary (7B) model
             — avoids accidentally pulling the 24 GB 12B on first run
        """
        logger.info("[ModelManager] Startup check — models_dir=%s", self.models_dir)

        complete = self._find_complete_models()
        if complete:
            best = complete[0]
            logger.info(
                "[ModelManager] %s already downloaded — loading into memory", 
                best["display"],
            )
            await asyncio.to_thread(self._load_model_thread, best)
        else:
            # Download ONLY the primary model (7B = index 0).
            # The 12B is an upgrade path that must be triggered manually.
            primary = PREFERRED_MODELS[0]
            logger.info(
                "[ModelManager] No complete models found — downloading %s",
                primary["display"],
            )
            await asyncio.to_thread(self._download_and_load_thread, primary)

    # ── Model presence checks ──────────────────────────────────────────────────

    def _model_local_path(self, spec: dict) -> Path:
        return self.models_dir / spec["local_dir"]

    def _is_complete(self, spec: dict) -> bool:
        """
        A download is complete only when actual weight shard files exist.
        model.safetensors.index.json is metadata only — NOT a weight file.
        Both config.json and at least one *.safetensors shard must be present.
        """
        path = self._model_local_path(spec)
        if not (path / "config.json").exists():
            return False
        # Glob for actual tensor shards — index file alone does NOT count
        return any(path.glob("*.safetensors"))

    def _find_complete_models(self) -> list[dict]:
        """Return specs for models that are fully downloaded, in priority order."""
        return [s for s in PREFERRED_MODELS if self._is_complete(s)]

    # ── Download ───────────────────────────────────────────────────────────────

    def _download_and_load_thread(self, spec: dict) -> None:
        """Thread entry: download model then load it."""
        if self._download_model(spec):
            self._load_model_thread(spec)

    def _download_model(self, spec: dict) -> bool:
        """
        Download model files to ./models/<local_dir>/ via huggingface_hub.
        Returns True on success.
        """
        if self._is_complete(spec):
            logger.info("[ModelManager] %s already complete", spec["display"])
            return True

        local_path = self._model_local_path(spec)
        local_path.mkdir(parents=True, exist_ok=True)

        logger.info(
            "[ModelManager] Downloading %s (%s) → %s",
            spec["display"], spec["hf_id"], local_path,
        )
        t0 = time.monotonic()
        try:
            from huggingface_hub import snapshot_download
            from src.config import get_settings
            _s = get_settings()
            _token = _s.HF_TOKEN.get_secret_value() if _s.HF_TOKEN else None
            snapshot_download(
                repo_id=spec["hf_id"],
                local_dir=str(local_path),
                ignore_patterns=["*.bin", "*.pt"],  # skip PyTorch .bin, prefer safetensors
                token=_token,
            )
            elapsed = time.monotonic() - t0
            logger.info(
                "[ModelManager] Download complete: %s (%.0fs)", spec["display"], elapsed
            )
            self._state[spec["local_dir"]] = "downloaded"
            self._save_state()
            return True
        except Exception as exc:
            logger.error(
                "[ModelManager] Download failed for %s: %s", spec["display"], exc
            )
            self._state[spec["local_dir"]] = f"download_failed: {exc}"
            self._save_state()
            return False

    # ── Loading ────────────────────────────────────────────────────────────────

    def _load_model_thread(self, spec: dict) -> None:
        """Thread entry: load model + tokenizer into self._loaded."""
        with self._load_lock:
            if self._loaded and self._loaded[0] == spec["hf_id"]:
                logger.info("[ModelManager] %s already loaded", spec["display"])
                return
            try:
                model, tokenizer = self._load_transformers(spec)
                self._loaded = (spec["hf_id"], model, tokenizer)
                self._state[spec["local_dir"]] = "loaded"
                self._save_state()
                logger.info("[ModelManager] %s loaded and ready", spec["display"])
            except Exception as exc:
                logger.error(
                    "[ModelManager] Failed to load %s: %s", spec["display"], exc
                )
                self._state[spec["local_dir"]] = f"load_failed: {exc}"
                self._save_state()

    def _load_transformers(self, spec: dict):
        """
        Load model and tokenizer from local directory.

        Quantization (4-bit) is used when bitsandbytes is available.
        Falls back to float16 on CUDA or float32 on CPU.
        """
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        local_path = str(self._model_local_path(spec))
        logger.info(
            "[ModelManager] Loading %s from %s ...", spec["display"], local_path
        )
        t0 = time.monotonic()

        tokenizer = AutoTokenizer.from_pretrained(local_path, fix_mistral_regex=True)

        # Choose loading config
        load_kwargs: dict = {
            "device_map": "auto",
            "trust_remote_code": False,
        }

        # Try 4-bit quantization first (needs bitsandbytes + CUDA torch)
        try:
            from transformers import BitsAndBytesConfig
            import bitsandbytes  # noqa: F401  — just import to check availability

            if torch.cuda.is_available():
                bnb_config = BitsAndBytesConfig(
                    load_in_4bit=True,
                    bnb_4bit_use_double_quant=True,
                    bnb_4bit_quant_type="nf4",
                    bnb_4bit_compute_dtype=torch.float16,
                )
                load_kwargs["quantization_config"] = bnb_config
                logger.info(
                    "[ModelManager] Loading %s with 4-bit quantization (bitsandbytes)",
                    spec["display"],
                )
            else:
                raise RuntimeError("CUDA not available — cannot use bitsandbytes on CPU")

        except (ImportError, RuntimeError, Exception) as bnb_exc:
            # bitsandbytes not installed or no CUDA — use float16 on GPU / float32 on CPU
            logger.info(
                "[ModelManager] bitsandbytes unavailable (%s) — loading %s in %s",
                bnb_exc, spec["display"],
                "float16" if torch.cuda.is_available() else "float32",
            )
            load_kwargs["dtype"] = (
                torch.float16 if torch.cuda.is_available() else torch.float32
            )

        model = AutoModelForCausalLM.from_pretrained(local_path, **load_kwargs)
        model.eval()

        elapsed = time.monotonic() - t0
        device = next(model.parameters()).device
        logger.info(
            "[ModelManager] %s loaded in %.1fs — device=%s",
            spec["display"], elapsed, device,
        )
        return model, tokenizer

    # ── State persistence ──────────────────────────────────────────────────────

    def _load_state(self) -> None:
        try:
            if _STATE_FILE.exists():
                self._state = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass

    def _save_state(self) -> None:
        try:
            _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            _STATE_FILE.write_text(
                json.dumps(self._state, indent=2), encoding="utf-8"
            )
        except Exception:
            pass
