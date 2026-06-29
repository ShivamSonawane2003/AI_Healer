"""Models API endpoints."""
from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.repositories.model_repo import ModelRepository
from src.dependencies import get_db

# Assuming we don't have a specific schema file for models in src/api/schemas/ yet, 
# we will just use dict or basic responses for now or return the DB models directly (not ideal but works for a mock).
# Since I didn't see models.py in schemas, I will create a basic mock response.

router = APIRouter()

@router.get("/{model_id}")
async def get_model(model_id: UUID, db: AsyncSession = Depends(get_db)):
    """Get a model by ID."""
    repo = ModelRepository(db)
    model = await repo.get(model_id)
    if not model:
        raise HTTPException(status_code=404, detail="Model not found")
    return model

@router.get("/active/{model_name}")
async def get_active_model(model_name: str, db: AsyncSession = Depends(get_db)):
    """Get the active model by name."""
    repo = ModelRepository(db)
    model = await repo.get_active_model(model_name)
    if not model:
        raise HTTPException(status_code=404, detail="Active model not found")
    return model
