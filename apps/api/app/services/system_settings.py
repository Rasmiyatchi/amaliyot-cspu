"""SystemSettings service — singleton get/update + cache.

Bir nechta yozuvlar bo'lmasligini ta'minlash uchun har get'da birinchi yozuv
olinadi, yo'q bo'lsa default'lar bilan yaratiladi.

In-memory cache — middleware har request'da DB'ga bormasin uchun.
"""

import asyncio
from datetime import date, datetime
from typing import Any

from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.models.system_settings import SystemSettings
from app.schemas.system_settings import SEASONAL_ROLES_ORDER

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
#: amaliyot tugagach yana N kun yangi hisobot yuklash mumkin; standart — 7 kun
FINAL_REPORT_WINDOW_KEY = "final_report_window"
DEFAULT_FINAL_REPORT_GRACE_DAYS = 7
MAX_FINAL_REPORT_GRACE_DAYS = 365
_FINAL_REPORT_FIELDS = {
    "final_report_deadline_enabled": "enabled",
    "final_report_grace_days": "grace_days",
}


#: Amaliyot rahbari baholash muddati (2026-12-23) — `extra` ichida, o'qish `grading_lock` da.
#: Sanalarni null bilan o'chirish mumkin, shuning uchun umumiy (None'ni tashlab yuboradigan)
#: yo'ldan alohida yoziladi.
_GRADING_DEADLINE_FIELDS = {
    "grading_deadline_enabled": "enabled",
    "grading_deadline_days": "days",
    "grading_deadline_fall_date": "fall_date",
    "grading_deadline_spring_date": "spring_date",
}


def _apply_grading_deadline(s: SystemSettings, payload: dict[str, Any]) -> None:
    from app.core.clock import today_uzb
    from app.services.grading_lock import GRADING_DEADLINE_KEY

    control = {k: payload.pop(k) for k in list(payload) if k in _GRADING_DEADLINE_FIELDS}
    if not control:
        return
    extra = dict(s.extra or {})
    cfg = dict(extra.get(GRADING_DEADLINE_KEY) or {})
    was_enabled = cfg.get("enabled") is True
    for key, value in control.items():
        field = _GRADING_DEADLINE_FIELDS[key]
        if field in ("enabled", "days"):
            if value is not None:
                cfg[field] = value
        else:
            cfg[field] = value.isoformat() if value is not None else None
    if cfg.get("enabled") is True and not was_enabled:
        # Yoqilgan kun — undan oldin tugagan amaliyotlar birdaniga yopilib qolmasin
        cfg["enabled_on"] = today_uzb().isoformat()
    extra[GRADING_DEADLINE_KEY] = cfg
    s.extra = extra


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


#: Mavsumiy bezak (2026-12-24) — `extra.seasonal_decor` da (migratsiyasiz), faqat ko'rinish.
#: Standart holatda o'chiq; sanalarni null bilan o'chirish mumkin (umumiy yo'ldan alohida).
SEASONAL_DECOR_KEY = "seasonal_decor"
_SEASONAL_THEMES = frozenset({"night", "newyear", "rain", "cloudy", "frost"})
_SEASONAL_SCOPES = frozenset({"banner", "page"})
_SEASONAL_MOTIONS = frozenset({"off", "light", "full"})
_SEASONAL_DECOR_FIELDS = {
    "seasonal_decor_enabled": "enabled",
    "seasonal_decor_theme": "theme",
    "seasonal_decor_start": "start",
    "seasonal_decor_end": "end",
    "seasonal_decor_scope": "scope",
    "seasonal_decor_motion": "motion",
    "seasonal_decor_roles": "roles",
    "seasonal_decor_student_extended": "student_extended",
    "seasonal_decor_user_opt_out": "user_opt_out",
}
_SEASONAL_DATE_FIELDS = frozenset({"start", "end"})
SEASONAL_END_BEFORE_START = "Tugash sanasi boshlanish sanasidan oldin bo'lishi mumkin emas"


def _stored_date(value: Any) -> date | None:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def _stored_choice(value: Any, allowed: frozenset[str], default: str) -> str:
    return value if isinstance(value, str) and value in allowed else default


def _stored_flag(value: Any, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _normalize_seasonal(cfg: dict[str, Any]) -> dict[str, Any]:
    """Har maydon alohida: buzuq yoki yo'q bo'lsa — standart qiymat (xato ko'tarilmaydi)."""
    raw_roles = cfg.get("roles")
    if isinstance(raw_roles, list):
        wanted = {r for r in raw_roles if isinstance(r, str)}
        roles = [r for r in SEASONAL_ROLES_ORDER if r in wanted]
    else:
        roles = list(SEASONAL_ROLES_ORDER)
    return {
        "enabled": _stored_flag(cfg.get("enabled"), False),
        "theme": _stored_choice(cfg.get("theme"), _SEASONAL_THEMES, "newyear"),
        "start": _stored_date(cfg.get("start")),
        "end": _stored_date(cfg.get("end")),
        "scope": _stored_choice(cfg.get("scope"), _SEASONAL_SCOPES, "page"),
        "motion": _stored_choice(cfg.get("motion"), _SEASONAL_MOTIONS, "full"),
        "roles": roles,
        "student_extended": _stored_flag(cfg.get("student_extended"), True),
        "user_opt_out": _stored_flag(cfg.get("user_opt_out"), True),
    }


def seasonal_decor(s: SystemSettings) -> dict[str, Any]:
    """Mavsumiy bezak sozlamasi — `final_report_window` usulida: buzuq qiymat standartga qaytadi."""
    raw = (getattr(s, "extra", None) or {}).get(SEASONAL_DECOR_KEY)
    return _normalize_seasonal(raw if isinstance(raw, dict) else {})


def seasonal_decor_active(cfg: dict[str, Any], today: date) -> bool:
    """Yoqilgan va bugun (Toshkent sanasi) [start, end] oralig'ida — ikki chegarasi bilan."""
    start: date | None = cfg.get("start")
    end: date | None = cfg.get("end")
    return (
        cfg.get("enabled") is True
        and (start is None or start <= today)
        and (end is None or today <= end)
    )


def seasonal_decor_public(data: dict[str, Any]) -> dict[str, Any]:
    """`/public` uchun — `_to_dict` natijasidan; maydonlar yo'q bo'lsa bo'sh (standartlar)."""
    if "seasonal_decor_enabled" not in data:
        return {}
    return {
        "active": bool(data.get("seasonal_decor_active")),
        "theme": data.get("seasonal_decor_theme", "newyear"),
        "scope": data.get("seasonal_decor_scope", "page"),
        "motion": data.get("seasonal_decor_motion", "full"),
        "roles": list(data.get("seasonal_decor_roles") or []),
        "student_extended": bool(data.get("seasonal_decor_student_extended", True)),
        "user_opt_out": bool(data.get("seasonal_decor_user_opt_out", True)),
        "end": data.get("seasonal_decor_end"),
    }


def _apply_seasonal_decor(s: SystemSettings, payload: dict[str, Any]) -> None:
    """`extra.seasonal_decor` ga yozadi: aniq null sanani o'chiradi, boshqa `extra` kalitlari
    o'zgarmaydi, yangi dict tayinlanadi. Saqlangani bilan birlashtirilgach `end < start` — 422."""
    control = {k: payload.pop(k) for k in list(payload) if k in _SEASONAL_DECOR_FIELDS}
    if not control:
        return
    extra = dict(s.extra or {})
    raw = extra.get(SEASONAL_DECOR_KEY)
    cfg = dict(raw) if isinstance(raw, dict) else {}
    for key, value in control.items():
        field = _SEASONAL_DECOR_FIELDS[key]
        if field in _SEASONAL_DATE_FIELDS:
            cfg[field] = value.isoformat() if value is not None else None
        elif value is not None:
            cfg[field] = list(value) if field == "roles" else value
    merged = _normalize_seasonal(cfg)
    if merged["start"] and merged["end"] and merged["end"] < merged["start"]:
        field = "seasonal_decor_end" if "seasonal_decor_end" in control else "seasonal_decor_start"
        raise RequestValidationError(
            [{"loc": ("body", field), "msg": SEASONAL_END_BEFORE_START, "type": "value_error"}]
        )
    extra[SEASONAL_DECOR_KEY] = cfg
    s.extra = extra


def _to_dict(s: SystemSettings) -> dict[str, Any]:
    from app.services.grading_lock import deadline_config

    enabled, threshold = attendance_control(s)
    report_deadline_enabled, grace_days = final_report_window(s)
    grading = deadline_config(s)
    decor = seasonal_decor(s)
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
        "grading_deadline_enabled": grading.enabled,
        "grading_deadline_days": grading.days,
        "grading_deadline_fall_date": grading.fall_date,
        "grading_deadline_spring_date": grading.spring_date,
        "grading_deadline_enabled_on": grading.enabled_on,
        "seasonal_decor_enabled": decor["enabled"],
        "seasonal_decor_theme": decor["theme"],
        "seasonal_decor_start": decor["start"],
        "seasonal_decor_end": decor["end"],
        "seasonal_decor_scope": decor["scope"],
        "seasonal_decor_motion": decor["motion"],
        "seasonal_decor_roles": decor["roles"],
        "seasonal_decor_student_extended": decor["student_extended"],
        "seasonal_decor_user_opt_out": decor["user_opt_out"],
        "seasonal_decor_active": seasonal_decor_active(decor, clock.today_uzb()),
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
    # Avval bezak: `end < start` bo'lsa hech narsa o'zgartirilmasdan 422 qaytadi
    _apply_seasonal_decor(s, payload)
    _apply_grading_deadline(s, payload)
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
