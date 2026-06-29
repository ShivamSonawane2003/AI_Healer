# ─────────────────────────────────────────────────────────────────────────────
# AI-Healer Model Server
# Minimal image: only the ML stack needed to load + serve the HF model.
# No Playwright, no API web deps.
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.11-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# Install only what the model server needs
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install \
        --extra-index-url https://download.pytorch.org/whl/cpu \
        fastapi "uvicorn[standard]" \
        torch \
        transformers \
        accelerate \
        huggingface_hub \
        pydantic "pydantic-settings>=2" \
        bitsandbytes

# Copy only the code the model server uses
COPY src/config.py          ./src/config.py
COPY src/__init__.py        ./src/__init__.py
COPY src/agents/__init__.py ./src/agents/__init__.py
COPY src/agents/model_manager.py ./src/agents/model_manager.py
COPY src/agents/base.py     ./src/agents/base.py
COPY model_server/server.py ./model_server/server.py

CMD ["uvicorn", "model_server.server:app", "--host", "0.0.0.0", "--port", "8001"]
