"""Generates DB Patch records from ranked candidates."""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import Patch
from src.db.repositories.patch_repo import PatchRepository

logger = logging.getLogger(__name__)


class PatchGenerator:
    """Creates database Patch records for proposed fixes."""

    def __init__(self, session: AsyncSession) -> None:
        self.repo = PatchRepository(session)

    async def create_patch(
        self,
        selector_id: UUID,
        job_id: UUID,
        old_value: str,
        best_candidate: dict
    ) -> Patch:
        """
        Creates a Patch record.
        """
        patch = Patch(
            selector_id=selector_id,
            job_id=job_id,
            old_value=old_value,
            new_value=best_candidate["new_selector"],
            strategy=best_candidate["strategy"],
            confidence=best_candidate.get("final_score", best_candidate.get("confidence", 0.0)),
            status="proposed"
        )
        return await self.repo.create(patch)
