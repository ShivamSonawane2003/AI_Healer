"""Snapshot repository."""

from __future__ import annotations

from typing import Sequence
from uuid import UUID

from sqlalchemy import select, update, delete
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import Snapshot


class SnapshotRepository:
    """Repository for Snapshot model."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, snapshot: Snapshot) -> Snapshot:
        """Persist a Snapshot ORM instance."""
        self.session.add(snapshot)
        await self.session.commit()
        await self.session.refresh(snapshot)
        return snapshot

    async def get(self, snapshot_id: UUID) -> Snapshot | None:
        return await self.session.get(Snapshot, snapshot_id)

    async def get_by_url(self, url: str) -> Sequence[Snapshot]:
        stmt = select(Snapshot).where(Snapshot.url == url).order_by(Snapshot.created_at.desc())
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_by_url(self, url: str) -> Sequence[Snapshot]:
        """Return snapshots for a URL in newest-first order."""
        return await self.get_by_url(url)

    async def get_by_dom_hash(self, dom_hash: str) -> Snapshot | None:
        stmt = select(Snapshot).where(Snapshot.dom_hash == dom_hash)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_by_hash(self, url: str, dom_hash: str) -> Snapshot | None:
        """Find an existing snapshot by URL+hash pair (deduplication check)."""
        stmt = select(Snapshot).where(
            Snapshot.url == url,
            Snapshot.dom_hash == dom_hash,
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_all(self) -> Sequence[Snapshot]:
        stmt = select(Snapshot)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def update(self, snapshot_id: UUID, **kwargs) -> Snapshot | None:
        if kwargs:
            stmt = update(Snapshot).where(Snapshot.id == snapshot_id).values(**kwargs)
            await self.session.execute(stmt)
            await self.session.commit()
        return await self.get(snapshot_id)

    async def delete(self, snapshot_id: UUID) -> bool:
        stmt = delete(Snapshot).where(Snapshot.id == snapshot_id)
        result = await self.session.execute(stmt)
        await self.session.commit()
        return result.rowcount > 0
