"""Chunk registry and persistence."""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.chunking.base_chunker import Chunk
from src.db.models import Chunk as DbChunk
from src.db.repositories.chunk_repo import ChunkRepository

logger = logging.getLogger(__name__)


class ChunkRegistry:
    """Manages saving chunks to the relational database."""

    def __init__(self, session: AsyncSession) -> None:
        self.repo = ChunkRepository(session)

    async def save_chunks(self, snapshot_id: UUID, chunks: list[Chunk]) -> list[DbChunk]:
        """Save a list of extracted chunks into the DB for a snapshot."""
        db_chunks = []
        for i, c in enumerate(chunks):
            db_chunk = DbChunk(
                snapshot_id=snapshot_id,
                chunk_index=i,
                text_content=c.text_content,
                html_content=c.html_content,
                tokens=c.tokens,
                node_type=c.metadata.get("strategy", "unknown")
            )
            db_chunks.append(db_chunk)
            
        return await self.repo.bulk_create(db_chunks)

    async def get_chunks_for_snapshot(self, snapshot_id: UUID) -> list[DbChunk]:
        """Retrieve all chunks for a given snapshot."""
        return await self.repo.get_by_snapshot(snapshot_id)
