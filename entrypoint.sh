#!/usr/bin/env bash
# Ensure the Playwright Chromium binary is present before starting the app.
# This covers two edge cases:
#   1. The ms-playwright directory is mounted as an empty named volume on
#      the very first `docker-compose up` (volume didn't exist yet).
#   2. A new playwright version was installed but the browser layer was
#      cached from an older image.
set -euo pipefail

CHROMIUM_DIR="${PLAYWRIGHT_BROWSERS_PATH:-/root/.cache/ms-playwright}"

# Only install if the browser binary is missing.
if ! find "$CHROMIUM_DIR" -name "chrome" -o -name "chromium" -o -name "chrome-linux" 2>/dev/null | grep -q .; then
    echo "[entrypoint] Playwright browser not found — installing Chromium…"
    python -m playwright install chromium
else
    echo "[entrypoint] Playwright browser found — skipping install."
fi

# OLD LOCAL MODEL IMPLEMENTATION
if false && [ -f "scripts/download_model.py" ]; then
    echo "[entrypoint] Ensuring local Mistral model is available…"
    python scripts/download_model.py
elif false; then
    echo "[entrypoint] Mistral downloader not found — skipping model bootstrap."
fi

exec "$@"
