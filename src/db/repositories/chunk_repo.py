"""Chunk repository."""

from __future__ import annotations

from typing import Sequence
from uuid import UUID

from sqlalchemy import select, update, delete
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import Chunk


class ChunkRepository:
    """Repository for Chunk model."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, chunk: Chunk) -> Chunk:
        """Persist a single Chunk ORM instance."""
        self.session.add(chunk)
        await self.session.commit()
        await self.session.refresh(chunk)
        return chunk

    async def bulk_create(self, chunks: list[Chunk]) -> list[Chunk]:
        """Persist multiple Chunk instances in a single transaction."""
        self.session.add_all(chunks)
        await self.session.commit()
        for chunk in chunks:
            await self.session.refresh(chunk)
        return chunks

    async def get(self, chunk_id: UUID) -> Chunk | None:
        return await self.session.get(Chunk, chunk_id)

    async def get_by_snapshot(self, snapshot_id: UUID) -> Sequence[Chunk]:
        stmt = (
            select(Chunk)
            .where(Chunk.snapshot_id == snapshot_id)
            .order_by(Chunk.chunk_index)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def update(self, chunk_id: UUID, **kwargs) -> Chunk | None:
        if kwargs:
            stmt = update(Chunk).where(Chunk.id == chunk_id).values(**kwargs)
            await self.session.execute(stmt)
            await self.session.commit()
        return await self.get(chunk_id)

    async def delete(self, chunk_id: UUID) -> bool:
        stmt = delete(Chunk).where(Chunk.id == chunk_id)
        result = await self.session.execute(stmt)
        await self.session.commit()
        return result.rowcount > 0
