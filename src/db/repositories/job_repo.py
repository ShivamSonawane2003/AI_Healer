"""Job repository."""

from __future__ import annotations

from typing import Sequence
from uuid import UUID

from sqlalchemy import select, update, delete
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import Job


class JobRepository:
    """Repository for Job model."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, job: Job) -> Job:
        """Persist a Job ORM instance."""
        self.session.add(job)
        await self.session.commit()
        await self.session.refresh(job)
        return job

    async def get(self, job_id: UUID) -> Job | None:
        return await self.session.get(Job, job_id)

    async def get_by_status(self, status: str) -> Sequence[Job]:
        stmt = select(Job).where(Job.status == status).order_by(Job.created_at.desc())
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_all(self) -> Sequence[Job]:
        stmt = select(Job).order_by(Job.created_at.desc())
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def update(self, job_id: UUID, **kwargs) -> Job | None:
        if kwargs:
            stmt = update(Job).where(Job.id == job_id).values(**kwargs)
            await self.session.execute(stmt)
            await self.session.commit()
        return await self.get(job_id)

    async def delete(self, job_id: UUID) -> bool:
        stmt = delete(Job).where(Job.id == job_id)
        result = await self.session.execute(stmt)
        await self.session.commit()
        return result.rowcount > 0
