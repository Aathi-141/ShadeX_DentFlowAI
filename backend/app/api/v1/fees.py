from fastapi import APIRouter

from app.core.db import db
from app.core.schemas import FeeScheduleItem

router = APIRouter(prefix="/fees", tags=["Fee Schedule"])


@router.get("", response_model=list[FeeScheduleItem])
def list_fees():
    """Return the clinic's configurable LKR dental fee schedule."""
    return db.list_rows("fee_schedule")


@router.put("", response_model=list[FeeScheduleItem])
def upsert_fees(items: list[FeeScheduleItem]):
    """Create or update one or more LKR fee schedule items by procedure code."""
    normalized = [
        {
            **item.model_dump(),
            "code": item.code.strip().upper(),
        }
        for item in items
    ]
    return db.upsert_rows("fee_schedule", "code", normalized)
