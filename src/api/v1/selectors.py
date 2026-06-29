"""Selectors API endpoints."""
from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.schemas.selector import SelectorResponse, SelectorStateResponse, PatchResponse
from src.db.repositories.selector_repo import SelectorRepository
from src.db.repositories.patch_repo import PatchRepository
from src.dependencies import get_db

router = APIRouter()

@router.get("/", response_model=List[SelectorResponse])
async def list_selectors(db: AsyncSession = Depends(get_db)):
    """List all selectors."""
    repo = SelectorRepository(db)
    selectors = await repo.get_all()
    return selectors

@router.get("/{selector_id}", response_model=SelectorResponse)
async def get_selector(selector_id: UUID, db: AsyncSession = Depends(get_db)):
    """Get a selector by ID."""
    repo = SelectorRepository(db)
    selector = await repo.get(selector_id)
    if not selector:
        raise HTTPException(status_code=404, detail="Selector not found")
    return selector

@router.get("/{selector_id}/patches", response_model=List[PatchResponse])
async def get_selector_patches(selector_id: UUID, db: AsyncSession = Depends(get_db)):
    """Get patches for a selector."""
    repo = PatchRepository(db)
    patches = await repo.get_by_selector(selector_id)
    return patches
