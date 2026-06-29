"""FastAPI dependencies."""

from __future__ import annotations

from pathlib import Path
from typing import AsyncGenerator, Optional

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.database import get_db_session


# ── Database ──────────────────────────────────────────────────────────────────

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependency to get DB session."""
    async for session in get_db_session():
        yield session


# ── API Key Authentication ────────────────────────────────────────────────────

async def verify_api_key(
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    authorization: Optional[str] = Header(None),
) -> None:
    """
    Validate API key from X-API-Key header or Authorization: Bearer <key>.

    Set API_KEY in .env. Endpoints that don't call this dependency are public.
    Health check (/health) is always public — don't add this dependency there.
    """
    from src.config import get_settings
    settings = get_settings()
    expected = settings.API_KEY.get_secret_value()

    # Skip auth entirely when using the default dev key — avoids locking out
    # local development where API_KEY hasn't been changed yet.
    if expected == "dev-key-change-me":
        return

    # Accept X-API-Key header
    if x_api_key and x_api_key == expected:
        return

    # Accept Authorization: Bearer <key>
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and token == expected:
            return

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing API key. Provide X-API-Key header or Authorization: Bearer <key>.",
        headers={"WWW-Authenticate": "Bearer"},
    )


# ── HTML File Path Allowlist ──────────────────────────────────────────────────

def resolve_allowed_html_path(raw_path: str) -> Path:
    """
    Resolve and validate a server-side HTML file path against the allowlist.

    Prevents path traversal attacks (../../etc/passwd).
    If ALLOWED_HTML_DIRS is "*" (default dev mode) all absolute paths are accepted.
    In production, set ALLOWED_HTML_DIRS to a comma-separated list of allowed dirs.
    """
    from src.config import get_settings
    settings = get_settings()

    p = Path(raw_path).resolve()

    if not p.exists():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"File not found: {raw_path}",
        )
    if not p.is_file():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Path is not a file: {raw_path}",
        )
    if not p.suffix.lower() in {".html", ".htm"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Only .html / .htm files are accepted via file path.",
        )

    allowed_raw = settings.ALLOWED_HTML_DIRS.strip()
    if allowed_raw == "*":
        return p  # dev mode — no restriction

    allowed_dirs = [Path(d.strip()).resolve() for d in allowed_raw.split(",") if d.strip()]
    for allowed in allowed_dirs:
        try:
            p.relative_to(allowed)
            return p  # path is inside an allowed directory
        except ValueError:
            continue

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=(
            "File path is outside the allowed directories. "
            "Configure ALLOWED_HTML_DIRS in your environment to permit this path."
        ),
    )
