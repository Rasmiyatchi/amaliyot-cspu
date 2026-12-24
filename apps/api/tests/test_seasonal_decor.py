"""Mavsumiy bezak sozlamasi (2026-12-24) — `system_settings.extra.seasonal_decor`.

Faqat ko'rinish: standart holatda o'chiq, migratsiyasiz, buzuq qiymat standartga qaytadi,
faollikni server Toshkent sanasi bo'yicha hisoblaydi. DB testlari `TEST_DATABASE_URL` bilan.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, tzinfo
from typing import Any
from uuid import uuid4

import httpx
import pytest
from app.api.deps import get_current_user
from app.api.v1 import system_settings as settings_api
from app.core import clock
from app.db.session import get_db
from app.main import app as main_app
from app.models.audit_log import AuditLog
from app.models.enums import UserRole
from app.models.system_settings import SystemSettings
from app.models.user import User
from app.schemas.system_settings import SystemSettingsPublic, SystemSettingsRead
from app.services import system_settings as settings_svc
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "theme": "newyear",
    "start": None,
    "end": None,
    "scope": "page",
    "motion": "full",
    "roles": ["student", "supervisor", "admin"],
    "student_extended": True,
    "user_opt_out": True,
}


def _settings(extra: dict[str, Any] | None) -> SystemSettings:
    s = SystemSettings()
    s.extra = extra  # type: ignore[assignment]  # buzuq/bo'sh qiymat ham sinaladi
    return s


def _freeze_utc(monkeypatch: pytest.MonkeyPatch, moment: datetime) -> None:
    """`clock.today_uzb()` ichidagi `datetime.now(UZB_TZ)` — berilgan UTC lahza bo'yicha."""

    class _Frozen(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:  # type: ignore[override]
            return moment.astimezone(tz) if tz else moment

    monkeypatch.setattr(clock, "datetime", _Frozen)


# 1. Kalit yo'q → o'chiq, barcha maydonlar standart
@pytest.mark.parametrize("extra", [None, {}, {"attendance_control": {"enabled": True}}])
def test_kalit_yoq_standartlar(extra: dict[str, Any] | None) -> None:
    s = _settings(extra)
    assert settings_svc.seasonal_decor(s) == DEFAULTS
    data = settings_svc._to_dict(s)
    assert data["seasonal_decor_active"] is False
    assert data["seasonal_decor_theme"] == "newyear"
    assert data["seasonal_decor_roles"] == ["student", "supervisor", "admin"]
    public = settings_svc.seasonal_decor_public(data)
    assert public["active"] is False


# 2. Buzuq qiymatlar → har maydon alohida standartga qaytadi, xato yo'q
@pytest.mark.parametrize(
    "raw",
    [
        "buzuq",
        ["ro'yxat"],
        {
            "enabled": "ha",
            "theme": "xyz",
            "start": "abc",
            "end": 20261231,
            "scope": "hammasi",
            "motion": 3,
            "roles": "student",
            "student_extended": "yo'q",
            "user_opt_out": None,
        },
    ],
)
def test_buzuq_qiymatlar_standartga_qaytadi(raw: Any) -> None:
    assert settings_svc.seasonal_decor(_settings({"seasonal_decor": raw})) == DEFAULTS


def test_rollar_royxati_tozalanadi() -> None:
    cfg = settings_svc.seasonal_decor(
        _settings({"seasonal_decor": {"roles": ["admin", "x", "student", "admin", {"a": 1}]}})
    )
    assert cfg["roles"] == ["student", "admin"]
    empty = settings_svc.seasonal_decor(_settings({"seasonal_decor": {"roles": []}}))
    assert empty["roles"] == []


# 3. Sana oynasi — ikki chegarasi bilan (inclusive), faqat start yoki faqat end
@pytest.mark.parametrize(
    ("start", "end", "today", "expected"),
    [
        (date(2026, 12, 20), date(2027, 1, 10), date(2026, 12, 25), True),
        (date(2026, 12, 20), date(2027, 1, 10), date(2026, 12, 20), True),
        (date(2026, 12, 20), date(2027, 1, 10), date(2027, 1, 10), True),
        (date(2026, 12, 20), date(2027, 1, 10), date(2026, 12, 19), False),
        (date(2026, 12, 20), date(2027, 1, 10), date(2027, 1, 11), False),
        (date(2026, 12, 20), None, date(2026, 12, 19), False),
        (date(2026, 12, 20), None, date(2027, 6, 1), True),
        (None, date(2027, 1, 10), date(2026, 1, 1), True),
        (None, date(2027, 1, 10), date(2027, 1, 11), False),
        (None, None, date(2026, 12, 24), True),
    ],
)
def test_sana_oynasi(start: date | None, end: date | None, today: date, expected: bool) -> None:
    cfg = {**DEFAULTS, "enabled": True, "start": start, "end": end}
    assert settings_svc.seasonal_decor_active(cfg, today) is expected


# 4. Toshkent chegarasi (UTC+5): 18:30 UTC — hali 19-dekabr, 19:30 va 20:30 UTC — 20-dekabr
@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        (datetime(2026, 12, 19, 18, 30, tzinfo=UTC), False),
        (datetime(2026, 12, 19, 19, 30, tzinfo=UTC), True),
        (datetime(2026, 12, 19, 20, 30, tzinfo=UTC), True),
    ],
)
def test_toshkent_chegarasi(
    monkeypatch: pytest.MonkeyPatch, moment: datetime, expected: bool
) -> None:
    _freeze_utc(monkeypatch, moment)
    s = _settings({"seasonal_decor": {"enabled": True, "start": "2026-12-20"}})
    assert settings_svc._to_dict(s)["seasonal_decor_active"] is expected


def test_toshkent_chegarasi_tugash_kuni(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _settings({"seasonal_decor": {"enabled": True, "end": "2027-01-10"}})
    _freeze_utc(monkeypatch, datetime(2027, 1, 10, 18, 30, tzinfo=UTC))  # 23:30 Toshkent
    assert settings_svc._to_dict(s)["seasonal_decor_active"] is True
    _freeze_utc(monkeypatch, datetime(2027, 1, 10, 19, 30, tzinfo=UTC))  # 11-yanvar 00:30
    assert settings_svc._to_dict(s)["seasonal_decor_active"] is False


# 5. enabled=false — sanalar mos bo'lsa ham nofaol
def test_ochiq_emas_bolsa_nofaol() -> None:
    cfg = {**DEFAULTS, "enabled": False, "start": date(2026, 1, 1), "end": date(2027, 12, 31)}
    assert settings_svc.seasonal_decor_active(cfg, date(2026, 12, 24)) is False


async def test_public_obyekt_maydonlari(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _settings(
        {
            "seasonal_decor": {
                "enabled": True,
                "theme": "frost",
                "end": "2099-01-10",
                "scope": "banner",
                "motion": "light",
                "roles": ["student"],
                "student_extended": False,
                "user_opt_out": False,
            }
        }
    )

    async def fake_get_settings(_db: Any) -> dict[str, Any]:
        base = {"site_name": "CHDPU", "maintenance_mode": False, "max_file_size_mb": 10}
        return settings_svc._to_dict(s) | base

    monkeypatch.setattr(settings_svc, "get_settings", fake_get_settings)
    session: Any = None
    result = await settings_api.get_public(session)
    assert result.seasonal_decor.model_dump() == {
        "active": True,
        "theme": "frost",
        "scope": "banner",
        "motion": "light",
        "roles": ["student"],
        "student_extended": False,
        "user_opt_out": False,
        "end": date(2099, 1, 10),
    }


# 10. Eski mijoz va eski ma'lumot: `seasonal_decor` siz ham ishlaydi
def test_public_sxema_standart() -> None:
    public = SystemSettingsPublic(
        site_name="CHDPU", site_description=None, maintenance_mode=False, maintenance_message=None
    )
    assert public.seasonal_decor.active is False
    assert public.seasonal_decor.theme == "newyear"
    assert public.seasonal_decor.roles == []


# --- DB: PATCH orqali yozish (6–9) -------------------------------------------------------

URL = os.getenv("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL berilmagan")


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    assert URL
    engine = create_async_engine(URL)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        yield session
    await engine.dispose()


@pytest.fixture
async def restore_settings(db: AsyncSession) -> AsyncIterator[None]:
    s = await settings_svc.ensure_settings(db)
    saved = dict(s.extra or {})
    yield
    s = await settings_svc.ensure_settings(db)
    s.extra = saved
    await db.commit()
    await settings_svc.invalidate_cache()


async def _user(db: AsyncSession, role: UserRole) -> User:
    user = User(
        username=f"sd{uuid4().hex[:12]}",
        password_hash="x",
        role=role,
        first_name="Test",
        last_name="Bezak",
        is_active=True,
    )
    db.add(user)
    await db.commit()
    return user


def _client(db: AsyncSession, user: User) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(settings_api.router, prefix="/api/v1")
    # 422 — loyihaning standart formati ({detail, code, field_errors})
    app.add_exception_handler(
        RequestValidationError, main_app.exception_handlers[RequestValidationError]
    )

    async def override_db() -> AsyncIterator[AsyncSession]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: user
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def _stored_extra(db: AsyncSession) -> dict[str, Any]:
    s = await settings_svc.ensure_settings(db)
    await db.refresh(s)
    return dict(s.extra or {})


@needs_db
async def test_patch_boshqa_kalitlar_saqlanadi(db: AsyncSession, restore_settings: None) -> None:
    s = await settings_svc.ensure_settings(db)
    s.extra = {
        "attendance_control": {"enabled": True, "threshold": 55},
        "final_report_window": {"enabled": False, "grace_days": 3},
    }
    await db.commit()
    super_admin = await _user(db, UserRole.SUPER_ADMIN)
    async with _client(db, super_admin) as client:
        r = await client.patch(
            "/api/v1/system-settings",
            json={
                "seasonal_decor_enabled": True,
                "seasonal_decor_theme": "night",
                "seasonal_decor_start": "2026-12-20",
                "seasonal_decor_end": "2027-01-10",
                "seasonal_decor_scope": "banner",
                "seasonal_decor_motion": "light",
                "seasonal_decor_roles": ["admin", "student", "admin"],
                "seasonal_decor_student_extended": False,
                "seasonal_decor_user_opt_out": False,
            },
        )
        assert r.status_code == 200, r.text
        body = SystemSettingsRead.model_validate(r.json())
        assert body.seasonal_decor_theme == "night"
        assert body.seasonal_decor_roles == ["student", "admin"]
        assert body.attendance_control_enabled is True and body.attendance_threshold == 55

    extra = await _stored_extra(db)
    assert extra["attendance_control"] == {"enabled": True, "threshold": 55}
    assert extra["final_report_window"] == {"enabled": False, "grace_days": 3}
    assert extra["seasonal_decor"] == {
        "enabled": True,
        "theme": "night",
        "start": "2026-12-20",
        "end": "2027-01-10",
        "scope": "banner",
        "motion": "light",
        "roles": ["student", "admin"],
        "student_extended": False,
        "user_opt_out": False,
    }


@needs_db
async def test_patch_null_sanani_ochiradi(db: AsyncSession, restore_settings: None) -> None:
    super_admin = await _user(db, UserRole.SUPER_ADMIN)
    async with _client(db, super_admin) as client:
        r = await client.patch(
            "/api/v1/system-settings",
            json={"seasonal_decor_start": "2026-12-20", "seasonal_decor_end": "2027-01-10"},
        )
        assert r.status_code == 200, r.text

        # Yuborilmagan maydon saqlanadi
        r = await client.patch("/api/v1/system-settings", json={"seasonal_decor_theme": "rain"})
        assert r.json()["seasonal_decor_start"] == "2026-12-20"
        assert r.json()["seasonal_decor_end"] == "2027-01-10"

        # Aniq null — o'chiriladi, ikkinchisi qoladi
        r = await client.patch("/api/v1/system-settings", json={"seasonal_decor_end": None})
        assert r.status_code == 200, r.text
        assert r.json()["seasonal_decor_end"] is None
        assert r.json()["seasonal_decor_start"] == "2026-12-20"
        assert r.json()["seasonal_decor_theme"] == "rain"

        # Boshqa maydondagi null — o'zgarmaydi (bool/tanlov uchun "yuborilmagan" bilan teng)
        r = await client.patch("/api/v1/system-settings", json={"seasonal_decor_theme": None})
        assert r.json()["seasonal_decor_theme"] == "rain"
    assert (await _stored_extra(db))["seasonal_decor"]["end"] is None


@needs_db
async def test_patch_validatsiya_422(db: AsyncSession, restore_settings: None) -> None:
    super_admin = await _user(db, UserRole.SUPER_ADMIN)
    async with _client(db, super_admin) as client:
        r = await client.patch(
            "/api/v1/system-settings",
            json={"seasonal_decor_start": "2027-01-10", "seasonal_decor_end": "2026-12-20"},
        )
        assert r.status_code == 422
        assert r.json()["code"] == "validation_error"
        assert "seasonal_decor_end" in r.json()["field_errors"]

        # Saqlangan sana bilan birlashtirilganda ham tekshiriladi
        ok = await client.patch(
            "/api/v1/system-settings", json={"seasonal_decor_end": "2027-01-10"}
        )
        assert ok.status_code == 200, ok.text
        r = await client.patch(
            "/api/v1/system-settings",
            json={"seasonal_decor_start": "2027-02-01", "seasonal_decor_enabled": True},
        )
        assert r.status_code == 422
        assert "seasonal_decor_start" in r.json()["field_errors"]

        for body in (
            {"seasonal_decor_theme": "xyz"},
            {"seasonal_decor_theme": "plain"},
            {"seasonal_decor_scope": "everywhere"},
            {"seasonal_decor_motion": "fast"},
            {"seasonal_decor_roles": ["teacher"]},
            {"seasonal_decor_roles": "student"},
            {"seasonal_decor_start": "abc"},
        ):
            r = await client.patch("/api/v1/system-settings", json=body)
            assert r.status_code == 422, body
            field = next(iter(body))
            assert any(k.startswith(field) for k in r.json()["field_errors"]), r.json()

    cfg = (await _stored_extra(db)).get("seasonal_decor") or {}
    # 422 lardan keyin hech narsa yozilmagan: faqat muvaffaqiyatli end qoldi
    assert cfg.get("start") is None
    assert cfg.get("enabled") is not True


@needs_db
async def test_faqat_super_admin_va_audit(db: AsyncSession, restore_settings: None) -> None:
    admin = await _user(db, UserRole.ADMIN)
    async with _client(db, admin) as client:
        r = await client.patch("/api/v1/system-settings", json={"seasonal_decor_enabled": True})
        assert r.status_code == 403
    assert (await _stored_extra(db)).get("seasonal_decor", {}).get("enabled") is not True

    super_admin = await _user(db, UserRole.SUPER_ADMIN)
    async with _client(db, super_admin) as client:
        r = await client.patch(
            "/api/v1/system-settings",
            json={"seasonal_decor_enabled": True, "seasonal_decor_theme": "cloudy"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["seasonal_decor_active"] is True

    row = (
        await db.execute(
            select(AuditLog)
            .where(
                AuditLog.entity_type == "system_settings",
                AuditLog.actor_user_id == super_admin.id,
            )
            .order_by(AuditLog.created_at.desc())
            .limit(1)
        )
    ).scalar_one()
    changes = {c["field"]: c for c in (row.metadata_json or {})["changes"]}
    assert changes["seasonal_decor_enabled"]["before"] is False
    assert changes["seasonal_decor_enabled"]["after"] is True
    assert changes["seasonal_decor_theme"]["after"] == "cloudy"
