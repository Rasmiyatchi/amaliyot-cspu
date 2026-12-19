"""FinalReport schemas."""

from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models.enums import AssignmentStatus, FinalReportStatus, Semester


class FinalReportRead(BaseModel):
    id: UUID
    assignment_id: UUID
    student_full_name: str | None = None
    group_name: str | None = None
    practice_type_name: str | None = None
    final_grade: int | None = None
    credit_earned: bool | None = None
    title: str
    file_attachment: dict[str, Any]
    status: FinalReportStatus
    reviewer_id: UUID | None = None
    reviewer_name: str | None = None
    reviewer_note: str | None = None
    submitted_at: datetime | None = None
    reviewed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    #: Qo'shimcha (2026-12-19): almashtirilgan oldingi variantlar — faqat admin va rahbarga;
    #: talabaga `None`, faqat soni (`previous_files_count`)
    previous_files: list[dict[str, Any]] | None = None
    previous_files_count: int = 0
    #: Biriktirish holati — «Qayta ishlashga qaytarish» tugmasini ko'rsatish uchun
    assignment_status: AssignmentStatus | None = None
    #: Qo'shimcha (TZ 2026-12-19, B): biriktirish semestri (bo'sh bo'lsa sanadan) —
    #: kuzgi biriktirish hisoboti «Kuzgi semestr hisoboti» deb ko'rsatiladi
    assignment_semester: Semester | None = None

    model_config = ConfigDict(from_attributes=True)


class FinalReportWindowRead(BaseModel):
    """Talaba hisobot yuklay oladimi va qachongacha (2026-12-20)."""

    can_submit: bool
    #: Yuklab bo'lmasa — sababi (o'zbekcha)
    reason: str | None = None
    #: Faqat qaytarilgan hisobotni qayta yuklash (muddatdan qat'i nazar)
    resubmit_only: bool = False
    #: Oxirgi kun (amaliyot tugashi + imtiyozli kunlar); cheklov o'chiq bo'lsa — None
    deadline: date | None = None
    days_left: int | None = None
    grace_days: int | None = None
    today: date


class FinalReportSubmit(BaseModel):
    """Talaba: hisobot yuborish/qayta yuborish."""

    title: str = Field(..., min_length=1, max_length=500)
    file_attachment: dict[str, Any]


class FinalReportReviewRequest(BaseModel):
    """Super admin: tasdiq yoki rad."""

    approve: bool
    note: str | None = Field(None, max_length=2000)


ReturnReason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=5, max_length=1000)
]


class FinalReportReturnRequest(BaseModel):
    """Tasdiqlangan hisobotni qayta ishlashga qaytarish — sabab majburiy."""

    reason: ReturnReason
