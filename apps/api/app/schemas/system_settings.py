"""SystemSettings schemas."""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

#: Mavsumiy bezak (2026-12-24) — `extra.seasonal_decor` da (migratsiyasiz). Yangi mavzu =
#: yangi kalit (bu yerda) + frontendda yangi qatlam komponenti.
SeasonalTheme = Literal["night", "newyear", "rain", "cloudy", "frost"]
SeasonalScope = Literal["banner", "page"]
SeasonalMotion = Literal["off", "light", "full"]
SeasonalRole = Literal["student", "supervisor", "admin"]
SEASONAL_ROLES_ORDER: tuple[str, ...] = ("student", "supervisor", "admin")


def _default_seasonal_roles() -> list[str]:
    return list(SEASONAL_ROLES_ORDER)


class SystemSettingsRead(BaseModel):
    id: UUID
    site_name: str
    site_description: str | None
    max_file_size_mb: int
    allowed_file_types: list[str]
    email_notifications_enabled: bool
    maintenance_mode: bool
    maintenance_message: str | None
    min_practice_minutes: int
    force_password_change_students: bool
    force_password_change_supervisors: bool
    #: Qurilma: xuddi shu telefon tanilsa avtomatik qayta bog'lash (iOS — alohida)
    device_auto_rebind_enabled: bool = False
    device_auto_rebind_ios: bool = False
    #: Davomat nazorati (2026-11-26) — `extra.attendance_control` da saqlanadi (migratsiyasiz)
    attendance_control_enabled: bool = False
    attendance_threshold: int = 60
    #: Yakuniy hisobot muddati (2026-12-20) — `extra.final_report_window` da (migratsiyasiz)
    final_report_deadline_enabled: bool = True
    final_report_grace_days: int = 7
    #: Amaliyot rahbari baholash muddati (2026-12-23) — `extra.supervisor_grading_deadline` da.
    #: Semestr sanasi qo'yilgan bo'lsa — o'sha, aks holda amaliyot tugagach N kun.
    grading_deadline_enabled: bool = False
    grading_deadline_days: int = 14
    grading_deadline_fall_date: date | None = None
    grading_deadline_spring_date: date | None = None
    #: Oxirgi marta yoqilgan kun (undan oldin tugagan amaliyotlarga N kun shu kundan)
    grading_deadline_enabled_on: date | None = None
    #: Mavsumiy bezak (2026-12-24) — `extra.seasonal_decor`; standart holatda o'chiq
    seasonal_decor_enabled: bool = False
    seasonal_decor_theme: str = "newyear"
    seasonal_decor_start: date | None = None
    seasonal_decor_end: date | None = None
    seasonal_decor_scope: str = "page"
    seasonal_decor_motion: str = "full"
    seasonal_decor_roles: list[str] = Field(default_factory=_default_seasonal_roles)
    seasonal_decor_student_extended: bool = True
    seasonal_decor_user_opt_out: bool = True
    #: Server hisoblaydi (Toshkent sanasi): yoqilgan va bugun sanalar oralig'ida
    seasonal_decor_active: bool = False
    extra: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SystemSettingsUpdate(BaseModel):
    site_name: str | None = Field(None, min_length=1, max_length=200)
    site_description: str | None = Field(None, max_length=2000)
    max_file_size_mb: int | None = Field(None, ge=1, le=500)
    allowed_file_types: list[str] | None = Field(None, max_length=20)
    email_notifications_enabled: bool | None = None
    maintenance_mode: bool | None = None
    maintenance_message: str | None = Field(None, max_length=2000)
    #: Kunlik majburiy amaliyot vaqti (daqiqa): 0 — cheklovsiz, ko'pi bilan 12 soat
    min_practice_minutes: int | None = Field(None, ge=0, le=720)
    force_password_change_students: bool | None = None
    force_password_change_supervisors: bool | None = None
    #: Talabaning bog'langan telefoni identifikatorlari yo'qolsa (tozalash dasturi, iOS), tavsifi
    #: aynan mos kelsa — login'da avtomatik qayta bog'lash (30 kunda ko'pi bilan 2 marta)
    device_auto_rebind_enabled: bool | None = None
    #: Avto qayta bog'lash iPhone uchun ham (iPhone modeli ajratilmaydi — ishonchliligi past)
    device_auto_rebind_ios: bool | None = None
    #: Davomat nazorati: yoqilsa — chegaradan past talabalar Super Admin'ga ogohlantirish
    #: sifatida ko'rinadi. Kirish FAQAT admin tasdiqlagandan keyin cheklanadi (avtomatik emas).
    attendance_control_enabled: bool | None = None
    #: Past davomat chegarasi (%): bugungacha davomat shundan past bo'lsa — ogohlantirish
    attendance_threshold: int | None = Field(None, ge=1, le=100)
    #: Yakuniy hisobot: amaliyot tugagach yangi hisobot faqat N kun ichida yuklanadi
    #: (qaytarilgan hisobotni qayta yuklash har doim mumkin). O'chirilsa — cheklovsiz.
    final_report_deadline_enabled: bool | None = None
    final_report_grace_days: int | None = Field(None, ge=0, le=365)
    #: Amaliyot rahbari baholash muddati: o'tgach rahbar baholay olmaydi, qaydnoma yakuniy
    #: bo'ladi (baholanmagan — 0). Admin va Super Admin uchun cheklov yo'q.
    grading_deadline_enabled: bool | None = None
    grading_deadline_days: int | None = Field(None, ge=0, le=365)
    #: Semestr uchun aniq sana; null — o'chirish (shu semestrga N kun qoidasi ishlaydi)
    grading_deadline_fall_date: date | None = None
    grading_deadline_spring_date: date | None = None
    #: Mavsumiy bezak — faqat ko'rinish. Sanalar ixtiyoriy: aniq null — o'chirish,
    #: yuborilmasa — saqlangani qoladi. `end < start` (saqlangani bilan birga) — 422.
    seasonal_decor_enabled: bool | None = None
    seasonal_decor_theme: SeasonalTheme | None = None
    seasonal_decor_start: date | None = None
    seasonal_decor_end: date | None = None
    seasonal_decor_scope: SeasonalScope | None = None
    seasonal_decor_motion: SeasonalMotion | None = None
    #: Qaysi panellarda — takrorsiz to'plam (bo'sh bo'lishi mumkin)
    seasonal_decor_roles: list[SeasonalRole] | None = None
    seasonal_decor_student_extended: bool | None = None
    seasonal_decor_user_opt_out: bool | None = None

    @field_validator("seasonal_decor_roles")
    @classmethod
    def _unique_roles(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return [r for r in SEASONAL_ROLES_ORDER if r in set(value)]


class AttendanceSettingsRead(BaseModel):
    """Davomat sozlamalari — har qanday admin o'qiydi (talaba kartasida umumiy qiymat)."""

    min_practice_minutes: int


class SeasonalDecorPublic(BaseModel):
    """Mavsumiy bezak — mijozga faqat ko'rinish uchun kerakli maydonlar (ichki ma'lumot yo'q).

    `active` ni server Toshkent sanasi bo'yicha hisoblaydi — telefon soati noto'g'ri bo'lsa ham
    natija to'g'ri. `active=false` bo'lsa ham obyekt qaytadi.
    """

    active: bool = False
    theme: str = "newyear"
    scope: str = "page"
    motion: str = "full"
    roles: list[str] = Field(default_factory=list)
    student_extended: bool = True
    user_opt_out: bool = True
    end: date | None = None


class SystemSettingsPublic(BaseModel):
    """Login sahifasi va public verify uchun (auth talab qilmaydi)."""

    site_name: str
    site_description: str | None
    maintenance_mode: bool
    maintenance_message: str | None
    #: Fayl hajmi chegarasi (MB) — sayt yuklashdan OLDIN tekshiradi (2026-12-20): sekin
    #: internetda talaba katta faylni daqiqalab yuborib, keyin rad javobini olmasin
    max_file_size_mb: int = 10
    #: Mavsumiy bezak (2026-12-24) — eski mijozlar bu maydonni e'tiborsiz qoldiradi
    seasonal_decor: SeasonalDecorPublic = Field(default_factory=SeasonalDecorPublic)
