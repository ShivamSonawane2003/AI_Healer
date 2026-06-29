"""Patch repository."""

from __future__ import annotations

from typing import Sequence
from uuid import UUID

from sqlalchemy import select, update, delete
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import Patch


class PatchRepository:
    """Repository for Patch model."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, patch: Patch) -> Patch:
        """Persist a Patch ORM instance."""
        self.session.add(patch)
        await self.session.commit()
        await self.session.refresh(patch)
        return patch

    async def get(self, patch_id: UUID) -> Patch | None:
        return await self.session.get(Patch, patch_id)

    async def get_by_selector(self, selector_id: UUID) -> Sequence[Patch]:
        stmt = select(Patch).where(Patch.selector_id == selector_id).order_by(Patch.created_at.desc())
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_by_status(self, status: str) -> Sequence[Patch]:
        stmt = select(Patch).where(Patch.status == status).order_by(Patch.created_at.desc())
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_all(self) -> Sequence[Patch]:
        stmt = select(Patch).order_by(Patch.created_at.desc())
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def update(self, patch_id: UUID, **kwargs) -> Patch | None:
        if kwargs:
            stmt = update(Patch).where(Patch.id == patch_id).values(**kwargs)
            await self.session.execute(stmt)
            await self.session.commit()
        return await self.get(patch_id)

    async def delete(self, patch_id: UUID) -> bool:
        stmt = delete(Patch).where(Patch.id == patch_id)
        result = await self.session.execute(stmt)
        await self.session.commit()
        return result.rowcount > 0
