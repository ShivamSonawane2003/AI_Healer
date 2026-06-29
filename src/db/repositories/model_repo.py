"""ModelRegistry repository."""

from __future__ import annotations

from typing import Sequence
from uuid import UUID

from sqlalchemy import select, update, delete
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import ModelRegistry


class ModelRepository:
    """Repository for ModelRegistry model."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, model: ModelRegistry) -> ModelRegistry:
        """Persist a ModelRegistry ORM instance."""
        self.session.add(model)
        await self.session.commit()
        await self.session.refresh(model)
        return model

    async def get(self, model_id: UUID) -> ModelRegistry | None:
        return await self.session.get(ModelRegistry, model_id)

    async def get_active_model(self, model_name: str) -> ModelRegistry | None:
        stmt = select(ModelRegistry).where(
            ModelRegistry.model_name == model_name,
            ModelRegistry.is_active == True,
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_by_name(self, model_name: str) -> Sequence[ModelRegistry]:
        stmt = (
            select(ModelRegistry)
            .where(ModelRegistry.model_name == model_name)
            .order_by(ModelRegistry.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_all(self) -> Sequence[ModelRegistry]:
        stmt = select(ModelRegistry).order_by(ModelRegistry.created_at.desc())
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def set_active(self, model_id: UUID, model_name: str) -> ModelRegistry | None:
        """Deactivate all versions of model_name, then activate the given one."""
        # Deactivate all
        deactivate_stmt = (
            update(ModelRegistry)
            .where(ModelRegistry.model_name == model_name)
            .values(is_active=False)
        )
        await self.session.execute(deactivate_stmt)
        # Activate this one
        activate_stmt = (
            update(ModelRegistry)
            .where(ModelRegistry.id == model_id)
            .values(is_active=True)
        )
        await self.session.execute(activate_stmt)
        await self.session.commit()
        return await self.get(model_id)

    async def update(self, model_id: UUID, **kwargs) -> ModelRegistry | None:
        if kwargs:
            stmt = update(ModelRegistry).where(ModelRegistry.id == model_id).values(**kwargs)
            await self.session.execute(stmt)
            await self.session.commit()
        return await self.get(model_id)

    async def delete(self, model_id: UUID) -> bool:
        stmt = delete(ModelRegistry).where(ModelRegistry.id == model_id)
        result = await self.session.execute(stmt)
        await self.session.commit()
        return result.rowcount > 0
