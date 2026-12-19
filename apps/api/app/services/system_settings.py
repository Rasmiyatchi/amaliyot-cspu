"""SystemSettings service — singleton get/update + cache.

Bir nechta yozuvlar bo'lmasligini ta'minlash uchun har get'da birinchi yozuv
olinadi, yo'q bo'lsa default'lar bilan yaratiladi.

In-memory cache — middleware har request'da DB'ga bormasin uchun.
"""

import asyncio
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system_settings import SystemSettings

_cache: SystemSettings | None = None
_cache_lock = asyncio.Lock()

#: Davomat nazorati `extra` JSONB ichida (migratsiyasiz) — kalit va standart qiymatlar
ATTENDANCE_CONTROL_KEY = "attendance_control"
DEFAULT_ATTENDANCE_THRESHOLD = 60
_ATTENDANCE_FIELDS = {
    "attendance_control_enabled": "enabled",
    "attendance_threshold": "threshold",
}


#: Yakuniy hisobot topshirish muddati (2026-12-20) — `extra` ichida (migratsiyasiz):
#: amaliyot tugagach yana N kun yangi hisobot yuklash mumkin; standart — 7 hafta
FINAL_REPORT_WINDOW_KEY = "final_report_window"
DEFAULT_FINAL_REPORT_GRACE_DAYS = 49
MAX_FINAL_REPORT_GRACE_DAYS = 365
_FINAL_REPORT_FIELDS = {
    "final_report_deadline_enabled": "enabled",
    "final_report_grace_days": "grace_days",
}


def final_report_window(s: SystemSettings) -> tuple[bool, int]:
    """(muddat cheklovi yoqilganmi, imtiyozli kunlar) — kalit yo'q yoki buzuq bo'lsa standart."""
    raw = (getattr(s, "extra", None) or {}).get(FINAL_REPORT_WINDOW_KEY)
    cfg = raw if isinstance(raw, dict) else {}
    days = cfg.get("grace_days")
    if (
        not isinstance(days, int)
        or isinstance(days, bool)
        or not 0 <= days <= MAX_FINAL_REPORT_GRACE_DAYS
    ):
        days = DEFAULT_FINAL_REPORT_GRACE_DAYS
    return bool(cfg.get("enabled", True)), days


def attendance_control(s: SystemSettings) -> tuple[bool, int]:
    """(yoqilganmi, chegara %) — `extra` bo'lmasa yoki buzuq bo'lsa standart qiymatlar."""
    raw = (s.extra or {}).get(ATTENDANCE_CONTROL_KEY)
    cfg = raw if isinstance(raw, dict) else {}
    threshold = cfg.get("threshold")
    if not isinstance(threshold, int) or not 1 <= threshold <= 100:
        threshold = DEFAULT_ATTENDANCE_THRESHOLD
    return bool(cfg.get("enabled", False)), threshold


def _to_dict(s: SystemSettings) -> dict[str, Any]:
    enabled, threshold = attendance_control(s)
    report_deadline_enabled, grace_days = final_report_window(s)
    return {
        "id": s.id,
        "site_name": s.site_name,
        "site_description": s.site_description,
        "max_file_size_mb": s.max_file_size_mb,
        "allowed_file_types": list(s.allowed_file_types or []),
        "email_notifications_enabled": s.email_notifications_enabled,
        "maintenance_mode": s.maintenance_mode,
        "maintenance_message": s.maintenance_message,
        "min_practice_minutes": s.min_practice_minutes,
        "force_password_change_students": s.force_password_change_students,
        "force_password_change_supervisors": s.force_password_change_supervisors,
        "device_auto_rebind_enabled": s.device_auto_rebind_enabled,
        "device_auto_rebind_ios": s.device_auto_rebind_ios,
        "attendance_control_enabled": enabled,
        "attendance_threshold": threshold,
        "final_report_deadline_enabled": report_deadline_enabled,
        "final_report_grace_days": grace_days,
        "extra": s.extra or {},
        "created_at": s.created_at,
        "updated_at": s.updated_at,
    }


async def ensure_settings(db: AsyncSession) -> SystemSettings:
    """Singleton row mavjudligini ta'minlaydi."""
    existing = (await db.execute(select(SystemSettings).limit(1))).scalar_one_or_none()
    if existing:
        return existing
    s = SystemSettings()
    db.add(s)
    await db.commit()
    await db.refresh(s)
    return s


async def get_settings(db: AsyncSession) -> dict[str, Any]:
    s = await ensure_settings(db)
    return _to_dict(s)


async def update_settings(db: AsyncSession, data: BaseModel) -> dict[str, Any]:
    global _cache
    s = await ensure_settings(db)
    payload = data.model_dump(exclude_unset=True)
    # Davomat nazorati maydonlari — ustun emas, `extra` JSONB ichiga yoziladi. Yangi dict
    # tayinlanadi (joyida o'zgartirish SQLAlchemy'da o'zgarish sifatida aniqlanmaydi).
    for extra_key, fields in (
        (ATTENDANCE_CONTROL_KEY, _ATTENDANCE_FIELDS),
        (FINAL_REPORT_WINDOW_KEY, _FINAL_REPORT_FIELDS),
    ):
        control = {k: payload.pop(k) for k in list(payload) if k in fields}
        control = {k: v for k, v in control.items() if v is not None}
        if control:
            extra = dict(s.extra or {})
            cfg = dict(extra.get(extra_key) or {})
            for key, value in control.items():
                cfg[fields[key]] = value
            extra[extra_key] = cfg
            s.extra = extra
    for key, value in payload.items():
        setattr(s, key, value)
    await db.commit()
    await db.refresh(s)
    async with _cache_lock:
        _cache = s
    return _to_dict(s)


async def get_cached(db: AsyncSession) -> SystemSettings:
    """Middleware uchun cached singleton — har 30s yangilanadi (oddiy)."""
    global _cache
    async with _cache_lock:
        if _cache is None:
            _cache = await ensure_settings(db)
    return _cache


async def invalidate_cache() -> None:
    global _cache
    async with _cache_lock:
        _cache = None
