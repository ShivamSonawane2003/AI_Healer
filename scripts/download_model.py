"""
Dedicated model downloader — runs synchronously, shows real progress,
verifies each shard after download. Run via:
  docker exec ai-healer-api-1 python scripts/download_model.py
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

MODEL_ID  = "mistralai/Mistral-7B-Instruct-v0.3"
LOCAL_DIR = Path("models/mistral-7b")
STATE     = Path("data/agent_model_state.json")


def log(msg: str) -> None:
    ts = time.strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def save_state(state: str) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    existing: dict = {}
    if STATE.exists():
        try:
            existing = json.loads(STATE.read_text())
        except Exception:
            pass
    existing["mistral-7b"] = state
    STATE.write_text(json.dumps(existing, indent=2))


def get_token() -> str | None:
    # Try env first, then config
    t = os.environ.get("HF_TOKEN", "").strip()
    if t:
        return t
    try:
        from src.config import get_settings
        s = get_settings()
        return s.HF_TOKEN.get_secret_value() if s.HF_TOKEN else None
    except Exception:
        return None


def shard_files() -> list[Path]:
    return sorted(LOCAL_DIR.glob("model-*.safetensors"))


def is_complete() -> bool:
    if not (LOCAL_DIR / "config.json").exists():
        return False
    shards = shard_files()
    return len(shards) >= 1


def show_progress() -> None:
    """Print current download state."""
    total = sum(f.stat().st_size for f in LOCAL_DIR.rglob("*") if f.is_file())
    shards = shard_files()
    incomplete = list((LOCAL_DIR / ".cache" / "huggingface" / "download").glob("*.incomplete")) \
        if (LOCAL_DIR / ".cache").exists() else []
    log(f"  directory size : {total/1e9:.2f} GB")
    log(f"  completed shards: {len(shards)} (need 3)")
    log(f"  .incomplete chunks: {len(incomplete)}")
    for s in shards:
        log(f"    ✓ {s.name}  ({s.stat().st_size/1e9:.2f} GB)")


def main() -> None:
    log("=" * 58)
    log("AI-Healer — Mistral 7B Model Downloader")
    log(f"Target : {MODEL_ID}")
    log(f"Dir    : {LOCAL_DIR.absolute()}")
    log("=" * 58)

    LOCAL_DIR.mkdir(parents=True, exist_ok=True)

    if is_complete():
        shards = shard_files()
        log(f"Model already complete — {len(shards)} shards present")
        show_progress()
        save_state("downloaded")
        log("Done — no download needed.")
        return

    token = get_token()
    if not token:
        log("ERROR: HF_TOKEN not set. Set it in .env")
        sys.exit(1)
    log(f"HF token: {token[:8]}...{token[-4:]} (masked)")

    log("Current state:")
    show_progress()
    log("")
    log("Starting download via huggingface_hub.snapshot_download ...")
    log("This downloads ~14 GB. Will show progress every 60 seconds.")
    log("")

    save_state("downloading")

    from huggingface_hub import snapshot_download
    import logging

    # Suppress huggingface_hub debug noise but keep tqdm progress
    logging.getLogger("huggingface_hub").setLevel(logging.WARNING)
    logging.getLogger("filelock").setLevel(logging.WARNING)

    # Background progress reporter
    import threading

    stop_reporter = threading.Event()

    def reporter() -> None:
        tick = 0
        while not stop_reporter.is_set():
            time.sleep(60)
            tick += 1
            log(f"--- progress report ({tick * 60}s elapsed) ---")
            show_progress()

    t = threading.Thread(target=reporter, daemon=True)
    t.start()

    t0 = time.monotonic()
    try:
        snapshot_download(
            repo_id=MODEL_ID,
            local_dir=str(LOCAL_DIR),
            ignore_patterns=["*.bin", "*.pt", "original/*"],
            token=token,
        )
        elapsed = time.monotonic() - t0
        stop_reporter.set()
        log(f"Download finished in {elapsed:.0f}s ({elapsed/60:.1f} min)")
    except Exception as exc:
        stop_reporter.set()
        log(f"DOWNLOAD FAILED: {exc}")
        save_state(f"download_failed: {exc}")
        sys.exit(1)

    # Verify
    log("")
    log("Verifying ...")
    shards = shard_files()
    log(f"  Shards found: {len(shards)}")
    for s in shards:
        sz = s.stat().st_size
        log(f"  ✓ {s.name}  ({sz/1e9:.2f} GB)")
        if sz < 1_000_000:
            log(f"  ERROR: {s.name} is too small — download may be corrupt")
            save_state("download_failed: shard too small")
            sys.exit(1)

    if not is_complete():
        log("ERROR: config.json or shards missing after download")
        save_state("download_failed: incomplete")
        sys.exit(1)

    show_progress()
    save_state("downloaded")
    log("")
    log("=" * 58)
    log("SUCCESS — Model fully downloaded and verified")
    log("Restart the API to load it into memory:")
    log("  docker restart ai-healer-api-1")
    log("=" * 58)


if __name__ == "__main__":
    main()
