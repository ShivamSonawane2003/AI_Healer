"""Selector and SelectorState repository."""

from __future__ import annotations

from typing import Sequence
from uuid import UUID

from sqlalchemy import select, update, delete, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import Selector, SelectorState


class SelectorRepository:
    """Repository for Selector and SelectorState models."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ── Selector CRUD ─────────────────────────────────────────────────────

    async def create(self, selector: Selector) -> Selector:
        """Persist a Selector ORM instance."""
        self.session.add(selector)
        await self.session.commit()
        await self.session.refresh(selector)
        return selector

    async def get(self, selector_id: UUID) -> Selector | None:
        return await self.session.get(Selector, selector_id)

    async def get_all(self) -> Sequence[Selector]:
        stmt = select(Selector).order_by(Selector.created_at.desc())
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_active(self) -> Sequence[Selector]:
        stmt = (
            select(Selector)
            .where(Selector.is_active == True)  # noqa: E712
            .order_by(Selector.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_by_selector(self, selector_value: str) -> Selector | None:
        stmt = select(Selector).where(Selector.original_selector == selector_value).limit(1)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_by_selectors(self, selector_values: list[str]) -> dict[str, Selector]:
        """
        Batch lookup: fetch multiple selectors by value in one query.
        Returns dict mapping selector_value → Selector (only found entries).
        """
        if not selector_values:
            return {}
        stmt = select(Selector).where(Selector.original_selector.in_(selector_values))
        result = await self.session.execute(stmt)
        return {sel.original_selector: sel for sel in result.scalars().all()}

    async def update(self, selector_id: UUID, **kwargs) -> Selector | None:
        if kwargs:
            stmt = update(Selector).where(Selector.id == selector_id).values(**kwargs)
            await self.session.execute(stmt)
            await self.session.commit()
        return await self.get(selector_id)

    async def delete(self, selector_id: UUID) -> bool:
        stmt = delete(Selector).where(Selector.id == selector_id)
        result = await self.session.execute(stmt)
        await self.session.commit()
        return result.rowcount > 0

    # ── SelectorState CRUD ────────────────────────────────────────────────

    async def add_state(self, state: SelectorState) -> SelectorState:
        """Persist a SelectorState ORM instance."""
        self.session.add(state)
        await self.session.commit()
        await self.session.refresh(state)
        return state

    async def get_state(self, state_id: UUID) -> SelectorState | None:
        return await self.session.get(SelectorState, state_id)

    async def get_states(self, selector_id: UUID) -> Sequence[SelectorState]:
        """Get all historical states for a selector, ordered oldest-first."""
        stmt = (
            select(SelectorState)
            .where(SelectorState.selector_id == selector_id)
            .order_by(SelectorState.created_at.asc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_broken_selectors(self, snapshot_id: UUID) -> Sequence[SelectorState]:
        stmt = select(SelectorState).where(
            SelectorState.snapshot_id == snapshot_id,
            SelectorState.is_broken == True,
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()
