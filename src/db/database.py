"""Database connection and session management."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from src.config import get_settings


def get_engine() -> AsyncEngine:
    """Create and return the SQLAlchemy async engine."""
    settings = get_settings()
    return create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG,
        future=True,
        pool_pre_ping=True,
    )


engine = get_engine()

# Create async session factory
async_session_maker = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency that provides an async database session.
    Yields the session and ensures it is closed after the request.
    """
    async with async_session_maker() as session:
        try:
            yield session
        finally:
            await session.close()


# Backwards-compatible alias used by worker tasks.
@asynccontextmanager
async def get_sync_session() -> AsyncGenerator[AsyncSession, None]:
    """Provide an async DB session for worker code that expects this helper."""
    async with async_session_maker() as session:
        try:
            yield session
        finally:
            await session.close()
