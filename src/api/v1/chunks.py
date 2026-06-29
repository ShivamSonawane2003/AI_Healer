"""Chunks API endpoints."""
from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.schemas.chunk import ChunkResponse
from src.db.repositories.chunk_repo import ChunkRepository
from src.dependencies import get_db

router = APIRouter()

@router.get("/snapshot/{snapshot_id}", response_model=List[ChunkResponse])
async def list_chunks_by_snapshot(snapshot_id: UUID, db: AsyncSession = Depends(get_db)):
    """List chunks for a specific snapshot."""
    repo = ChunkRepository(db)
    chunks = await repo.get_by_snapshot(snapshot_id)
    return chunks

@router.get("/{chunk_id}", response_model=ChunkResponse)
async def get_chunk(chunk_id: UUID, db: AsyncSession = Depends(get_db)):
    """Get a chunk by ID."""
    repo = ChunkRepository(db)
    chunk = await repo.get(chunk_id)
    if not chunk:
        raise HTTPException(status_code=404, detail="Chunk not found")
    return chunk
