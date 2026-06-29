# ─────────────────────────────────────────────────────────────────────────────
# Stage 1 – Python package installer
#   • Isolated so that app-code changes never invalidate the package layer.
#   • Uses BuildKit pip cache mount (no --no-cache-dir) for fast re-installs
#     when only a subset of packages change.
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.11-slim AS installer

WORKDIR /install

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential git \
    && rm -rf /var/lib/apt/lists/*

# Copy only the requirements file – changes here invalidate the pip layer,
# but NOT the code layer in the runtime stage.
COPY requirements.txt .

# Install everything.
#   --extra-index-url pulls CPU-only PyTorch wheels (~270 MB vs ~2 GB CUDA).
#   The BuildKit cache mount keeps downloaded wheels on the host between builds
#   so repeat builds are fast even after a minor dep change.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install \
        --extra-index-url https://download.pytorch.org/whl/cpu \
        -r requirements.txt

# ─────────────────────────────────────────────────────────────────────────────
# Stage 2 – Runtime image
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.11-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Chromium runtime OS libraries (Playwright needs these at runtime).
# Listed explicitly so Docker can cache this layer independently.
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl \
        libglib2.0-0 libnss3 libnspr4 \
        libatk1.0-0 libatk-bridge2.0-0 \
        libcups2 libdrm2 libxkbcommon0 \
        libxcomposite1 libxdamage1 libxfixes3 libxrandr2 \
        libgbm1 libpango-1.0-0 libcairo2 libasound2 \
    && rm -rf /var/lib/apt/lists/*

# Pull in all Python packages from the installer stage.
COPY --from=installer /usr/local/lib/python3.11/site-packages \
                      /usr/local/lib/python3.11/site-packages
COPY --from=installer /usr/local/bin /usr/local/bin

# ── Playwright browser – placed BEFORE COPY . . ──────────────────────────────
# This layer is only invalidated when the playwright package version changes,
# not on every code edit. Re-ordering this was the main fix for slow rebuilds.
RUN python -m playwright install chromium

# ── Application code – always last ───────────────────────────────────────────
COPY . .

# Entrypoint checks the browser is still reachable (handles volume-mount edge
# cases) and then execs whatever CMD is passed by docker-compose.
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]
