"""Baholash qaydnomasining ommaviy QR tekshiruvi — javob sxemalari (TZ 2026-12-17, B)."""

from datetime import datetime

from pydantic import BaseModel


class GradeSheetVerifyRow(BaseModel):
    """Qaydnoma qatori — talaba faqat «Familiya I.» ko'rinishida, ichki ID'larsiz."""

    student: str
    group: str | None = None
    practice: str | None = None
    attendance_score: int | None = None
    attendance_max: int | None = None
    tasks_score: int | None = None
    tasks_max: int | None = None
    report_score: int | None = None
    report_max: int | None = None
    total: int | None = None
    total_max: int | None = None
    total_mismatch: bool = False
    grade5: int | None = None


class GradeSheetVerifyRead(BaseModel):
    """Ommaviy tekshiruv javobi — qaydnoma yaratilgan paytdagi nusxa (`snapshot`) dan."""

    number: str
    created_at: datetime
    supervisor_name: str | None = None
    academic_year: str | None = None
    semester: str | None = None
    students_count: int
    rows: list[GradeSheetVerifyRow]
