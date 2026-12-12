"""Attendance schemas."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import (
    AssignmentStatus,
    AttendanceDayStatus,
    AttendanceEventKind,
    Semester,
)

# ─── Events ──────────────────────────────────────────────


class GeoSample(BaseModel):
    """Brauzer `watchPosition` bergan bitta GPS o'lchovi (soxta GPS kuzatuvi uchun).

    Qiymatlar ataylab cheklanmagan: noto'g'ri o'lchov davomatni buzmasin — server
    (`services/geo_risk.py`) yaroqsizlarini o'zi tashlab yuboradi.
    """

    lat: float | None = None
    lng: float | None = None
    acc: float | None = None
    alt: float | None = None
    alt_acc: float | None = None
    speed: float | None = None
    heading: float | None = None
    #: O'lchov vaqti — brauzer soati bo'yicha (ms, epoch)
    t: float | None = None


class CheckInRequest(BaseModel):
    """Talaba tomonidan yuboriladigan check-in."""

    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    accuracy_m: float | None = Field(None, ge=0, le=100000)
    wifi_ssid: str | None = Field(None, max_length=64)
    device_id: str | None = Field(None, max_length=128)
    note: str | None = None
    #: Kelish/ketish oldidan ~8 soniyada yig'ilgan o'lchovlar (eski klientda bo'lmaydi)
    geo_samples: list[GeoSample] | None = Field(None, max_length=60)
    #: So'rov yuborilgan payt — brauzer soati bo'yicha (ms, epoch)
    client_time: float | None = None


class CheckOutRequest(CheckInRequest):
    """Check-out — check-in bilan bir xil payload."""


class AttendanceEventRead(BaseModel):
    id: UUID
    attendance_day_id: UUID
    assignment_id: UUID
    kind: AttendanceEventKind
    event_at: datetime
    lat: Decimal | float | None = None
    lng: Decimal | float | None = None
    accuracy_m: Decimal | float | None = None
    distance_m: Decimal | float | None = None
    is_within_fence: bool = False
    wifi_ssid: str | None = None
    device_id: str | None = None
    note: str | None = None
    created_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


# ─── Days ────────────────────────────────────────────────


class AttendanceDayRead(BaseModel):
    id: UUID
    assignment_id: UUID
    date: date
    status: AttendanceDayStatus
    check_in_at: datetime | None = None
    check_out_at: datetime | None = None
    approved_by_id: UUID | None = None
    approved_by_name: str | None = None
    approved_at: datetime | None = None
    note: str | None = None

    # Kontekst ma'lumotlari (listda)
    student_id: UUID | None = None
    student_full_name: str | None = None
    student_hemis_id: str | None = None
    organization_name: str | None = None
    area_name: str | None = None

    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class AttendanceDayDetail(AttendanceDayRead):
    """Kunlik ma'lumot + shu kundagi barcha event'lar."""

    events: list[AttendanceEventRead] = []
    #: Talaba javoblarida: "ketish" ochiladigan majburiy vaqt (daqiqa) — taymer shu bo'yicha
    required_minutes: int | None = None


# ─── Supervizor actions ──────────────────────────────────


class AttendanceApproveRequest(BaseModel):
    note: str | None = Field(None, max_length=2000)


class AttendanceRejectRequest(BaseModel):
    note: str = Field(..., min_length=3, max_length=2000, description="Rad etish sababi")


# ─── Super admin override ────────────────────────────────


class AttendanceOverrideRequest(BaseModel):
    new_status: AttendanceDayStatus = Field(..., description="Yangi status (odatda 'green')")
    reason: str = Field(..., min_length=3, max_length=2000)


class AttendanceOverrideRead(BaseModel):
    id: UUID
    attendance_day_id: UUID
    super_admin_id: UUID
    super_admin_name: str | None = None
    previous_status: AttendanceDayStatus
    new_status: AttendanceDayStatus
    reason: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ─── Admin mark-red ─────────────────────────────────────


class AttendanceMarkRedRequest(BaseModel):
    """Admin tomonidan kunni qizilga belgilash (check-in qilmagan kunlar uchun)."""

    date: date
    note: str | None = Field(None, max_length=2000)


# ─── Bulk Action ─────────────────────────────────────────


class BulkAttendanceActionRequest(BaseModel):
    day_ids: list[UUID] = Field(
        ...,
        min_length=1,
        max_length=500,
        description="Ommaviy o'zgartiriladigan kunlar ID ro'yxati",
    )
    status: AttendanceDayStatus = Field(..., description="Yangi status (green/red)")
    note: str | None = Field(None, max_length=2000)

    @field_validator("status")
    @classmethod
    def _only_final_statuses(cls, v: AttendanceDayStatus) -> AttendanceDayStatus:
        # "pending" ga qaytarilgan o'tgan kun keyingi sinxronizatsiyada jimgina qizil bo'lardi
        if v == AttendanceDayStatus.PENDING:
            raise ValueError("Faqat green yoki red")
        return v


class BulkAttendanceActionResult(BaseModel):
    updated_count: int
    requested_count: int


# ─── Super admin: kunni to'liq tahrirlash (upsert) ──────


class AttendanceDaySetRequest(BaseModel):
    """Super admin bitta kunni to'liq boshqaradi: status + vaqtlar + izoh.

    `check_in_at` / `check_out_at` berilmasa — o'zgarmaydi, `null` bo'lsa — tozalanadi.
    Kun mavjud bo'lmasa (masalan kelajakdagi kun) — yaratiladi (oldindan yashil belgilash).
    """

    model_config = ConfigDict(extra="forbid")

    status: AttendanceDayStatus
    check_in_at: datetime | None = None
    check_out_at: datetime | None = None
    note: str | None = Field(None, max_length=2000)
    reason: str = Field(..., min_length=3, max_length=2000, description="O'zgartirish sababi")


class AttendanceRangeSetRequest(BaseModel):
    """Sana oralig'ini (yoki butun oyni) oldindan yashil/qizil belgilash."""

    model_config = ConfigDict(extra="forbid")

    date_from: date
    date_to: date
    status: AttendanceDayStatus = Field(..., description="green yoki red")
    reason: str = Field(..., min_length=3, max_length=2000)
    only_required_weekdays: bool = Field(
        True, description="Faqat majburiy hafta kunlari (yo'q bo'lsa Du–Sha) belgilanadi"
    )
    mode: Literal["fill", "overwrite"] = Field(
        "fill",
        description="fill — faqat yozuvi yo'q yoki kutilayotgan kunlar; overwrite — barcha kunlar",
    )

    @model_validator(mode="after")
    def _check(self) -> AttendanceRangeSetRequest:
        if self.date_to < self.date_from:
            raise ValueError("date_to sanasi date_from dan oldin bo'lishi mumkin emas")
        if (self.date_to - self.date_from).days > 366:
            raise ValueError("Oraliq 366 kundan oshmasligi kerak")
        if self.status == AttendanceDayStatus.PENDING:
            raise ValueError("Oraliq uchun faqat green yoki red status beriladi")
        return self


class AttendanceRangeSetResult(BaseModel):
    created: int
    updated: int
    skipped: int
    total_days: int
    date_from: date
    date_to: date


class AttendanceBulkRangeSetRequest(AttendanceRangeSetRequest):
    assignment_ids: list[UUID] = Field(..., min_length=1, max_length=500)


class AttendanceBulkRangeSetError(BaseModel):
    assignment_id: UUID
    error: str


class AttendanceBulkRangeSetResult(BaseModel):
    assignments: int
    created: int
    updated: int
    skipped: int
    failed: list[AttendanceBulkRangeSetError]


# ─── Talaba-markazli jamlanma (summary) ──────────────────


class AttendanceSummaryRow(BaseModel):
    """Bir biriktirish = bir qator: talaba + obyekt + davomat ko'rsatkichlari."""

    assignment_id: UUID
    student_id: UUID
    student_full_name: str
    student_hemis_id: str | None = None
    student_username: str | None = None
    group_name: str | None = None
    course: int | None = None
    direction_name: str | None = None
    faculty_name: str | None = None
    practice_type_name: str | None = None
    organization_name: str | None = None
    area_name: str | None = None
    supervisor_full_name: str | None = None
    start_date: date
    end_date: date
    required_weekdays: list[int] | None = None
    assignment_status: AssignmentStatus
    semester: Semester | None = None
    expected_days_to_date: int | None = None
    green_count: int = 0
    red_count: int = 0
    pending_count: int = 0
    total_records: int = 0
    attendance_percent: int | None = None
    last_check_in_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class AttendanceDashboardBucket(BaseModel):
    """Davomat dashboardi kesimi (fakultet / yo'nalish / guruh / kurs yoki umumiy).

    `percent` — biriktirishlar (talaba-amaliyot) bugungacha davomat foizlarining oddiy
    o'rtachasi; hali boshlanmaganlar (`not_started`) o'rtachaga kirmaydi."""

    id: UUID | None = None
    name: str | None = None
    code: str | None = None
    course: int | None = None
    faculty_name: str | None = None
    direction_name: str | None = None
    assignments: int
    students: int
    measured: int
    not_started: int
    percent: int | None = None
    below_threshold: int
    green_days: int
    expected_days: int


class AttendanceDashboard(BaseModel):
    threshold: int
    overall: AttendanceDashboardBucket
    faculties: list[AttendanceDashboardBucket]
    directions: list[AttendanceDashboardBucket]
    groups: list[AttendanceDashboardBucket]
    courses: list[AttendanceDashboardBucket]


# ─── Soxta GPS kuzatuvi: "Shubhali davomatlar" ──────────

#: Belgilar — `services/geo_risk.py`. Seriya belgilari kelish/ketish paytida saqlanadi,
#: nuqta belgilari bazadagi kelish/ketishlardan so'rov paytida hisoblanadi (eski kunlar ham).
GeoRiskFlag = Literal[
    "frozen_series",
    "constant_accuracy",
    "zero_accuracy",
    "at_center",
    "repeated_point",
]
SuspiciousState = Literal["open", "red", "dismissed", "all"]
SuspiciousSort = Literal["student", "recent"]


class GeoMetaRead(BaseModel):
    """Telefon yuborgan o'lchovlar seriyasining qisqa tavsifi (`geo_risk.summarize_samples`)."""

    n: int = 0
    span_s: float | None = None
    spread_m: float | None = None
    unique_points: int | None = None
    acc_min: float | None = None
    acc_max: float | None = None
    acc_distinct: int | None = None
    alt_n: int | None = None
    speed_n: int | None = None
    age_s: float | None = None


class SuspiciousEventRead(BaseModel):
    id: UUID
    kind: AttendanceEventKind
    event_at: datetime
    lat: float | None = None
    lng: float | None = None
    accuracy_m: float | None = None
    distance_m: float | None = None
    flags: list[GeoRiskFlag] = []
    #: Shu biriktirishning boshqa kelish/ketishlarida aynan shu nuqta necha marta uchragan
    repeat_count: int = 0
    geo_meta: GeoMetaRead | None = None


class SuspiciousDayRead(AttendanceDayRead):
    flags: list[GeoRiskFlag] = []
    #: Shu filtrlar bo'yicha talabaning shubhali kunlari soni
    student_flagged_days: int = 0
    organization_geo_lat: float | None = None
    organization_geo_lng: float | None = None
    organization_geo_radius_m: int | None = None
    geo_dismissed_at: datetime | None = None
    geo_dismissed_by_name: str | None = None
    events: list[SuspiciousEventRead] = []


class SuspiciousSummary(BaseModel):
    """Filtrlar bo'yicha jami: shubhali kunlar, talabalar va har bir belgi uchun kunlar soni."""

    days: int = 0
    students: int = 0
    by_flag: dict[str, int] = {}


class SuspiciousDaysPage(BaseModel):
    items: list[SuspiciousDayRead]
    total: int
    page: int
    page_size: int
    summary: SuspiciousSummary
