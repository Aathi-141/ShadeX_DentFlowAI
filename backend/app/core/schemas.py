from typing import Literal
from pydantic import BaseModel, Field

LanguageCode = Literal["en", "si", "ta"]
PatientStatus = Literal["waiting", "in_chair", "completed"]
VisitStage = Literal[1, 2, 3]


class PatientCreate(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=120, examples=["Dineth Silva"])
    phone: str | None = Field(default=None, max_length=30, examples=["94770000199"])
    preferred_lang: LanguageCode = "en"
    allergy_note: str | None = Field(default=None, max_length=200, examples=["Penicillin"])
    chair_id: str = Field(default="Chair 01", max_length=40)


class PatientStatusUpdate(BaseModel):
    status: PatientStatus


class PatientOut(BaseModel):
    id: str
    full_name: str
    phone: str | None = None
    preferred_lang: LanguageCode
    allergy_note: str | None = None
    status: PatientStatus
    chair_id: str
    created_at: str


class FeeScheduleItem(BaseModel):
    code: str = Field(..., min_length=1, max_length=12, examples=["RCT"])
    name_en: str = Field(..., min_length=1, max_length=120)
    name_si: str = Field(..., min_length=1, max_length=160)
    name_ta: str = Field(..., min_length=1, max_length=160)
    default_fee_lkr: int = Field(..., ge=0)
    default_visit_stage: VisitStage = 1
