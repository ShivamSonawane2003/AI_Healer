"""Tracks selector evolution across snapshots."""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import Selector, SelectorState
from src.db.repositories.selector_repo import SelectorRepository

logger = logging.getLogger(__name__)


class HistoryTracker:
    """Tracks the historical state and changes of selectors."""

    def __init__(self, session: AsyncSession) -> None:
        self.repo = SelectorRepository(session)

    async def register_selector_state(
        self,
        selector_id: UUID,
        snapshot_id: UUID,
        value: str,
        is_broken: bool,
        features: dict | None = None
    ) -> SelectorState:
        """
        Record a new state for a selector in a given snapshot.
        """
        state = SelectorState(
            selector_id=selector_id,
            snapshot_id=snapshot_id,
            value=value,
            is_broken=is_broken,
            features_json=features or {}
        )
        return await self.repo.add_state(state)

    async def get_breakage_history(self, selector_id: UUID) -> list[SelectorState]:
        """
        Get all historical states for a selector, ordered by time.
        Useful for calculating MTBF (Mean Time Between Failures) and temporal ML features.
        """
        return await self.repo.get_states(selector_id)
