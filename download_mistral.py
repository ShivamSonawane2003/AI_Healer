"""
Download Mistral 7B directly to D:\\AI-Healer\\models\\mistral-7b\\

Run from PowerShell (no Docker needed):
  cd D:\\AI-Healer
  python download_mistral.py

Or from inside Docker:
  docker exec -it ai-healer-api-1 python download_mistral.py
"""
import os, sys, time, json
from pathlib import Path

MODEL_ID  = "mistralai/Mistral-7B-Instruct-v0.3"
# Resolve to the actual models folder relative to this script
SCRIPT_DIR = Path(__file__).parent
LOCAL_DIR  = SCRIPT_DIR / "models" / "mistral-7b"
STATE_FILE = SCRIPT_DIR / "data" / "agent_model_state.json"

def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

def save_state(s):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    d = {}
    if STATE_FILE.exists():
        try: d = json.loads(STATE_FILE.read_text())
        except: pass
    d["mistral-7b"] = s
    STATE_FILE.write_text(json.dumps(d, indent=2))

def get_token():
    # 1. environment variable
    t = os.environ.get("HF_TOKEN", "").strip()
    if t: return t
    # 2. .env file next to this script
    env_file = SCRIPT_DIR / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("HF_TOKEN="):
                t = line.split("=", 1)[1].strip().strip('"').strip("'")
                if t: return t
    return None

def show_status():
    if not LOCAL_DIR.exists():
        log("  models/mistral-7b/ does not exist yet")
        return
    total = sum(f.stat().st_size for f in LOCAL_DIR.rglob("*") if f.is_file())
    shards = sorted(LOCAL_DIR.glob("model-*.safetensors"))
    cache_dir = LOCAL_DIR / ".cache" / "huggingface" / "download"
    incomplete = list(cache_dir.glob("*.incomplete")) if cache_dir.exists() else []
    log(f"  folder size      : {total/1e9:.2f} GB")
    log(f"  completed shards : {len(shards)} / 3")
    log(f"  .incomplete parts: {len(incomplete)}")
    for s in shards:
        log(f"    ✓ {s.name}  ({s.stat().st_size/1e9:.2f} GB)")

def is_complete():
    if not (LOCAL_DIR / "config.json").exists():
        return False
    return any(LOCAL_DIR.glob("model-*.safetensors"))

def main():
    log("=" * 60)
    log("  AI-Healer — Mistral 7B Downloader")
    log(f"  Model  : {MODEL_ID}")
    log(f"  Target : {LOCAL_DIR}")
    log("=" * 60)

    # Check huggingface_hub installed
    try:
        import huggingface_hub
        log(f"  huggingface_hub  : {huggingface_hub.__version__}")
    except ImportError:
        log("ERROR: huggingface_hub not installed.")
        log("  Run: pip install huggingface_hub")
        sys.exit(1)

    token = get_token()
    if not token:
        log("ERROR: HF_TOKEN not found.")
        log("  Set it in .env: HF_TOKEN=hf_your_token_here")
        sys.exit(1)
    log(f"  HF Token : {token[:8]}...{token[-4:]} (masked)")

    LOCAL_DIR.mkdir(parents=True, exist_ok=True)

    if is_complete():
        log("\n  Model already fully downloaded!")
        show_status()
        save_state("downloaded")
        sys.exit(0)

    log("\n  Current state:")
    show_status()
    log("")
    log("  Starting download (~14 GB total, 3 shards × ~4.8 GB each).")
    log("  Progress bar will appear below. Do NOT close this window.")
    log("  You can watch files appear in:  models\\mistral-7b\\")
    log("")

    save_state("downloading")

    import logging
    logging.getLogger("filelock").setLevel(logging.WARNING)
    logging.getLogger("huggingface_hub").setLevel(logging.WARNING)

    from huggingface_hub import snapshot_download

    t0 = time.monotonic()
    try:
        snapshot_download(
            repo_id=MODEL_ID,
            local_dir=str(LOCAL_DIR),
            ignore_patterns=["*.bin", "*.pt", "original/*"],
            token=token,
        )
    except KeyboardInterrupt:
        log("\n  Download interrupted — partial files kept.")
        log("  Re-run this script to resume from where it stopped.")
        save_state("interrupted")
        sys.exit(1)
    except Exception as exc:
        log(f"\n  DOWNLOAD FAILED: {exc}")
        save_state(f"download_failed: {exc}")
        sys.exit(1)

    elapsed = time.monotonic() - t0
    log(f"\n  Download finished in {elapsed:.0f}s  ({elapsed/60:.1f} min)")

    # Verify shards
    shards = sorted(LOCAL_DIR.glob("model-*.safetensors"))
    log(f"\n  Verifying {len(shards)} shards ...")
    ok = True
    for s in shards:
        sz = s.stat().st_size
        status = "✓" if sz > 1_000_000 else "✗ TOO SMALL"
        log(f"    {status}  {s.name}  ({sz/1e9:.2f} GB)")
        if sz < 1_000_000:
            ok = False

    if not is_complete() or not ok:
        log("\n  ERROR: Verification failed — re-run to retry.")
        save_state("download_failed: verification")
        sys.exit(1)

    save_state("downloaded")
    log("")
    log("=" * 60)
    log("  SUCCESS — Model downloaded and verified")
    log(f"  Location: {LOCAL_DIR}")
    log("")
    log("  Next steps:")
    log("    1. docker restart ai-healer-api-1")
    log("    2. Wait ~3-5 min for model to load into RAM")
    log('    3. curl http://localhost:8000/api/v1/health/')
    log('       → "agent_model": "loaded"')
    log("=" * 60)

if __name__ == "__main__":
    main()
