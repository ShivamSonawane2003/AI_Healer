"""Snapshot manager for creating and persisting DOM snapshots."""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.db.models import Snapshot
from src.db.repositories.snapshot_repo import SnapshotRepository
from src.utils.file_utils import write_file

logger = logging.getLogger(__name__)


class SnapshotManager:
    """Manages creation and persistence of DOM snapshots."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = SnapshotRepository(session)
        self.settings = get_settings()

    async def create_snapshot(
        self,
        source_type: str,
        url: str,
        dom_hash: str,
        html_content: str,
        metadata: dict | None = None,
    ) -> Snapshot:
        """
        Create a new Snapshot record and save the raw HTML to disk.
        
        Args:
            source_type: 'url', 'file', or 'repo'
            url: Origin URL or file path
            dom_hash: SHA-256 hash of the HTML content
            html_content: The raw HTML/JSX content
            metadata: Additional metadata dictionary
            
        Returns:
            The created Snapshot ORM object.
        """
        # First, check if this exact snapshot already exists
        existing = await self.repo.get_by_hash(url, dom_hash)
        if existing:
            logger.info(f"Snapshot already exists for {url} with hash {dom_hash}")
            return existing

        # Generate a new Snapshot ID
        snapshot = Snapshot(
            url=url,
            source_type=source_type,
            dom_hash=dom_hash,
            metadata_json=metadata or {}
        )
        
        # Save raw HTML to disk
        file_name = f"{snapshot.id}.{metadata.get('file_type', 'html') if metadata else 'html'}"
        file_path = self.settings.snapshots_dir / file_name
        
        write_file(file_path, html_content)
        
        snapshot.raw_html_path = str(file_path.absolute())
        
        # Save to DB
        created = await self.repo.create(snapshot)
        logger.info(f"Created new snapshot {created.id} for {url}")
        
        return created

    async def get_snapshot_html(self, snapshot_id: UUID) -> str:
        """Load the raw HTML for a snapshot from disk."""
        snapshot = await self.repo.get(snapshot_id)
        if not snapshot:
            raise ValueError(f"Snapshot {snapshot_id} not found")
            
        from src.utils.file_utils import read_file
        from pathlib import Path
        
        path = Path(snapshot.raw_html_path)
        if not path.exists():
            raise FileNotFoundError(f"Raw HTML file not found at {path}")
            
        return read_file(path)
