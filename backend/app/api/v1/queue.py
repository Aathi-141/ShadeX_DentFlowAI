from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, status

from app.core.db import db
from app.core.schemas import PatientCreate, PatientOut, PatientStatusUpdate

router = APIRouter(prefix="/queue", tags=["Queue"])


@router.get("", response_model=list[PatientOut])
def list_queue(
    status_filter: Literal["all", "in_chair", "waiting", "completed"] = Query(
        default="all", alias="status"
    ),
):
    """List clinic queue patients filtered by status (all | in_chair | waiting | completed)."""
    if status_filter == "all":
        return db.list_rows("patients")
    return db.list_rows("patients", {"status": status_filter})


@router.get("/{patient_id}", response_model=PatientOut)
def get_patient(patient_id: str):
    """Fetch a single patient record by ID."""
    patient = db.get_row("patients", "id", patient_id)
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{patient_id}' not found.",
        )
    return patient


@router.post("", response_model=PatientOut, status_code=status.HTTP_201_CREATED)
def create_walk_in(payload: PatientCreate):
    """Register a quick walk-in patient (defaults status to 'waiting')."""
    new_patient = {
        "id": f"p_{uuid4().hex[:6]}",
        "full_name": payload.full_name.strip(),
        "phone": payload.phone.strip() if payload.phone else None,
        "preferred_lang": payload.preferred_lang,
        "allergy_note": payload.allergy_note.strip() if payload.allergy_note else None,
        "status": "waiting",
        "chair_id": payload.chair_id.strip() or "Chair 01",
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    return db.insert_row("patients", new_patient)


@router.patch("/{patient_id}/status", response_model=PatientOut)
def update_patient_status(patient_id: str, payload: PatientStatusUpdate):
    """Update a patient's queue status (waiting | in_chair | completed)."""
    updated = db.update_row("patients", "id", patient_id, {"status": payload.status})
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{patient_id}' not found.",
        )
    return updated
