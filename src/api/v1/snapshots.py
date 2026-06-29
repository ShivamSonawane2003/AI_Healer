"""Snapshots API endpoints."""
from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.schemas.snapshot import SnapshotResponse
from src.db.repositories.snapshot_repo import SnapshotRepository
from src.dependencies import get_db

router = APIRouter()

@router.get("/", response_model=List[SnapshotResponse])
async def list_snapshots(db: AsyncSession = Depends(get_db)):
    """List all snapshots."""
    repo = SnapshotRepository(db)
    snapshots = await repo.get_all()
    return snapshots

@router.get("/{snapshot_id}", response_model=SnapshotResponse)
async def get_snapshot(snapshot_id: UUID, db: AsyncSession = Depends(get_db)):
    """Get a snapshot by ID."""
    repo = SnapshotRepository(db)
    snapshot = await repo.get(snapshot_id)
    if not snapshot:
        raise HTTPException(status_code=404, detail="Snapshot not found")
    return snapshot
