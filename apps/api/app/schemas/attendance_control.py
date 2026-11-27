"""Davomat nazorati sxemalari (2026-11-26)."""

from datetime import UTC, date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.core.clock import UZB_TZ


class AttendanceWarning(BaseModel):
    """Chegaradan past davomatli talaba-amaliyot (faol)."""

    assignment_id: UUID
    student_id: UUID
    user_id: UUID
    student_full_name: str
    student_hemis_id: str | None = None
    group_name: str | None = None
    course: int | None = None
    direction_name: str | None = None
    faculty_name: str | None = None
    practice_type_name: str | None = None
    start_date: date
    end_date: date
    percent: int
    green_days: int
    expected_days: int | None = None
    red_count: int = 0
    #: Shaxsan yoki guruhi orqali amaldagi kirish cheklovi bor
    restricted: bool
    restriction_id: UUID | None = None


class AttendanceWarnings(BaseModel):
    enabled: bool
    threshold: int
    items: list[AttendanceWarning]


class AttendanceWarningConfirm(BaseModel):
    assignment_ids: list[UUID] = Field(..., min_length=1, max_length=200)
    #: Talabaga ko'rinadigan matn; bo'sh bo'lsa — standart matn
    message: str | None = Field(None, max_length=1000)
    ends_at: datetime | None = None

    @field_validator("ends_at")
    @classmethod
    def _ends_at(cls, v: datetime | None) -> datetime | None:
        if v is None:
            return v
        if v.tzinfo is None:
            v = v.replace(tzinfo=UZB_TZ)
        if v <= datetime.now(UTC):
            raise ValueError("Tugash vaqti hozirgi vaqtdan keyin bo'lishi kerak")
        return v


class ConfirmedItem(BaseModel):
    assignment_id: UUID
    restriction_id: UUID
    user_id: UUID
    student_full_name: str
    percent: int
    practice_type_name: str | None = None


class SkippedItem(BaseModel):
    assignment_id: UUID
    reason: Literal["not_below_threshold", "already_restricted"]


class AttendanceWarningConfirmResult(BaseModel):
    threshold: int
    restricted: list[ConfirmedItem]
    skipped: list[SkippedItem]
