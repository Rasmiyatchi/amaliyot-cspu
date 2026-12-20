"""SystemSettings schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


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


class AttendanceSettingsRead(BaseModel):
    """Davomat sozlamalari — har qanday admin o'qiydi (talaba kartasida umumiy qiymat)."""

    min_practice_minutes: int


class SystemSettingsPublic(BaseModel):
    """Login sahifasi va public verify uchun (auth talab qilmaydi)."""

    site_name: str
    site_description: str | None
    maintenance_mode: bool
    maintenance_message: str | None
    #: Fayl hajmi chegarasi (MB) — sayt yuklashdan OLDIN tekshiradi (2026-12-20): sekin
    #: internetda talaba katta faylni daqiqalab yuborib, keyin rad javobini olmasin
    max_file_size_mb: int = 10
