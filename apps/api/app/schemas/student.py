"""Student schemas — admin barcha maydonlarni ko'radi, hech narsa yashirilmaydi."""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.models.enums import DegreeType, EducationForm, Gender, StudentStatus


class StudentRead(BaseModel):
    # Identity
    id: UUID
    user_id: UUID
    hemis_id: str
    username: str

    # User profile
    first_name: str
    last_name: str
    middle_name: str | None
    full_name: str
    email: EmailStr | None
    # Talaba emailni kod bilan tasdiqlaganmi (admin "Talabalar" ko'rinishi, 2026-11-27)
    is_email_verified: bool = False
    phone: str | None
    avatar_url: str | None
    is_active: bool
    last_login_at: datetime | None

    # Qurilma bog'lash (bitta-qurilma login)
    device_id: str | None = None
    device_label: str | None = None
    device_bound_at: datetime | None = None
    device_info: dict[str, Any] | None = None
    #: Admin ruxsati: profilni kompyuterga bog'lash mumkin (webview baribir rad etiladi)
    allow_desktop_binding: bool = False

    # Shaxsiy
    gender: Gender | None

    # Manzil
    region: str | None
    district: str | None

    # Akademik
    group_id: UUID | None
    group_name: str | None
    direction_id: UUID | None
    direction_code: str | None
    direction_name: str | None
    faculty_id: UUID | None
    faculty_name: str | None
    course: int | None
    current_semester: int | None
    is_graduating: bool
    enrollment_year: int | None

    # Ta'lim turi
    education_language: str | None
    education_form: EducationForm | None
    degree_type: DegreeType | None

    # Individual kunlik majburiy amaliyot vaqti (daqiqa); None — umumiy sozlama
    min_practice_minutes: int | None = None
    # Shartnoma olgan (QR bilan tasdiqlangan ariza yoki rasmiy shartnoma ro'yxatida)
    has_contract: bool = False

    # Status
    status: StudentStatus
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class StudentCreate(BaseModel):
    """Admin orqali bitta talaba qo'shish.

    Username va parol avto-generatsiya qilinadi (LOGIN_YEAR_PREFIX bilan).
    """

    hemis_id: str = Field(..., min_length=4, max_length=20)

    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    middle_name: str | None = Field(None, max_length=100)
    email: EmailStr | None = None
    phone: str | None = Field(None, max_length=20)

    gender: Gender | None = None
    region: str | None = Field(None, max_length=100)
    district: str | None = Field(None, max_length=100)

    group_id: UUID
    current_semester: int | None = Field(None, ge=1, le=8)
    enrollment_year: int | None = Field(None, ge=2000, le=2100)
    is_graduating: bool = False
    education_language: str | None = Field(None, max_length=20)
    education_form: EducationForm | None = None
    degree_type: DegreeType | None = None


class StudentBulkDeleteRequest(BaseModel):
    """Ko'p tanlab o'chirish — bir so'rovda maksimum 200 ta."""

    ids: list[UUID] = Field(..., min_length=1, max_length=200)


class StudentBulkDeleteError(BaseModel):
    id: UUID
    full_name: str | None = None
    error: str


class StudentBulkDeleteResult(BaseModel):
    """Qisman muvaffaqiyat: amaliyot/topshirig'i bor talaba o'chmaydi."""

    requested: int
    deleted: int
    failed: list[StudentBulkDeleteError]


class StudentUpdate(BaseModel):
    """Admin: talaba ma'lumotlarini tahrirlash (login/parol alohida endpoint orqali)."""

    # Amaliyot ID — import xato ID bilan kelsa admin tuzata olsin (unique)
    hemis_id: str | None = Field(None, min_length=4, max_length=32)
    enrollment_year: int | None = Field(None, ge=2000, le=2100)

    first_name: str | None = Field(None, min_length=1, max_length=100)
    last_name: str | None = Field(None, min_length=1, max_length=100)
    middle_name: str | None = Field(None, max_length=100)
    email: EmailStr | None = None
    phone: str | None = Field(None, max_length=20)

    gender: Gender | None = None
    region: str | None = Field(None, max_length=100)
    district: str | None = Field(None, max_length=100)

    group_id: UUID | None = None
    current_semester: int | None = Field(None, ge=1, le=8)
    is_graduating: bool | None = None
    education_language: str | None = Field(None, max_length=20)
    education_form: EducationForm | None = None
    degree_type: DegreeType | None = None
    status: StudentStatus | None = None


# ─── Ommaviy qurilma uzish (TZ 08.10.2026, 4-bo'lim) ──────────

DeviceResetScope = Literal["all", "faculty", "group", "students"]


class DeviceResetRequest(BaseModel):
    """Bog'langan qurilmalarni ommaviy uzish. `dry_run=true` — faqat sonini hisoblash.

    Qo'llashda `confirm=true` majburiy — admin tasdig'isiz bajarilmaydi.
    """

    scope: DeviceResetScope
    faculty_id: UUID | None = None
    group_id: UUID | None = None
    student_ids: list[UUID] | None = Field(None, max_length=1000)
    confirm: bool = False
    dry_run: bool = True

    @model_validator(mode="after")
    def _target(self) -> "DeviceResetRequest":
        if self.scope == "faculty" and not self.faculty_id:
            raise ValueError("Fakultet tanlanmagan")
        if self.scope == "group" and not self.group_id:
            raise ValueError("Guruh tanlanmagan")
        if self.scope == "students" and not self.student_ids:
            raise ValueError("Talabalar tanlanmagan")
        if not self.dry_run and not self.confirm:
            raise ValueError("Amalni tasdiqlang (confirm=true)")
        return self


class DeviceResetResult(BaseModel):
    dry_run: bool
    scope: DeviceResetScope
    #: Qamrovdagi talabalar soni
    students_total: int
    #: Shulardan qurilmasi bog'langanlari (uziladiganlar)
    bound: int
    #: Haqiqatda uzilganlar (dry_run'da 0)
    reset: int
    faculty_name: str | None = None
    group_name: str | None = None


class StudentPracticeHoursUpdate(BaseModel):
    """Talaba uchun individual kunlik majburiy vaqt. `null` — umumiy sozlamaga qaytarish."""

    min_practice_minutes: int | None = Field(..., ge=0, le=720)


class StudentDevicePolicyUpdate(BaseModel):
    """Admin: talabaga kompyuterni bog'lash ruxsati (telefoni yo'q talaba uchun)."""

    allow_desktop_binding: bool


class StudentDailyHoursSet(BaseModel):
    """Talaba uchun ma'lum sanaga individual majburiy vaqt (daqiqa)."""

    required_minutes: int = Field(..., ge=0, le=720)
    note: str | None = Field(None, max_length=500)


class StudentDailyHoursRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    date: date
    required_minutes: int
    note: str | None = None
    created_at: datetime
