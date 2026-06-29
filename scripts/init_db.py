"""
Initialise the PostgreSQL database — creates the tbl_ai schema and all tables.

Run from the project root:
    python scripts/init_db.py

This is idempotent — safe to run multiple times.
Prefer running Alembic migrations instead for production:
    alembic upgrade head
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text

from src.config import get_settings
from src.db.database import engine
from src.db.models import Base, DB_SCHEMA
from src.utils.logging import get_logger, setup_logging


async def init_db() -> None:
    settings = get_settings()
    setup_logging(debug=settings.DEBUG, log_dir=str(settings.logs_path))
    logger = get_logger("init_db")

    settings.ensure_directories()

    logger.info("creating_database_tables", db_url=settings.DATABASE_URL)
    async with engine.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {DB_SCHEMA}"))
        await conn.run_sync(Base.metadata.create_all)

    # Verify by listing tables in the tbl_ai schema
    async with engine.connect() as conn:
        result = await conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = :schema ORDER BY table_name"
            ),
            {"schema": DB_SCHEMA},
        )
        tables = [row[0] for row in result.fetchall()]

    logger.info("database_ready", schema=DB_SCHEMA, tables=tables)
    print(f"\n[OK] Database initialised: {settings.DATABASE_URL}")
    print(f"     Schema : {DB_SCHEMA}")
    print(f"     Tables : {', '.join(tables)}\n")


if __name__ == "__main__":
    asyncio.run(init_db())
