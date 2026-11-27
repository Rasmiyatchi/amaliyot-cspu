"""Baholanmagan ishlar ro'yxati sxemalari (TZ 2026-10)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class PendingReviewRow(BaseModel):
    kind: Literal["tasks", "journals", "analyses"]
    id: UUID
    title: str
    submitted_at: datetime | None = None

    assignment_id: UUID
    student_id: UUID
    student_hemis_id: str
    student_full_name: str
    group_name: str | None = None
    #: 2026-11-26: yo'nalish va kurs (biriktirish paytidagi snapshot, bo'lmasa guruh kursi)
    direction_name: str | None = None
    course: int | None = None
    faculty_name: str | None = None
    practice_type_name: str | None = None
    supervisor_full_name: str | None = None

    model_config = ConfigDict(from_attributes=True)
