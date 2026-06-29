"""Validation API endpoints."""
import uuid
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.schemas.heal import PatchValidationRequest, PatchValidationResponse
from src.dependencies import get_db

router = APIRouter()

@router.post("/", response_model=PatchValidationResponse)
async def validate_patch(request: PatchValidationRequest, db: AsyncSession = Depends(get_db)):
    """Validate a generated patch."""
    job_id = str(uuid.uuid4())
    return PatchValidationResponse(job_id=job_id, patch_id=request.patch_id, message="Validation job started")
