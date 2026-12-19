"""Yakuniy hisobot topshirish muddati (2026-12-20): amaliyot tugagach 7 hafta (sozlanadi).

Sof qoida va sozlama testlari har doim ishlaydi; DB testlari faqat `TEST_DATABASE_URL` bilan:

    set TEST_DATABASE_URL=postgresql+asyncpg://t:t@127.0.0.1:55437/t
    pytest tests/test_final_report_deadline_db.py
"""

import os
from collections.abc import AsyncIterator
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import httpx
import pytest
from app.api.deps import get_current_user
from app.api.v1 import final_reports as final_reports_api
from app.db.session import get_db
from app.models.enums import AssignmentStatus, FinalReportStatus
from app.models.final_report import FinalReport
from app.models.practice_assignment import PracticeAssignment
from app.models.student import Student
from app.models.user import User
from app.services import final_report as fr_svc
from app.services import system_settings as settings_svc
from app.services import uploads
from app.services.final_report import submission_window
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

URL = os.getenv("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL berilmagan")

END = date(2026, 12, 28)  # kuzgi 4+2 tugashi
ACTIVE, COMPLETED, CANCELLED = (
    AssignmentStatus.ACTIVE,
    AssignmentStatus.COMPLETED,
    AssignmentStatus.CANCELLED,
)


def _asn(status: AssignmentStatus = ACTIVE) -> Any:
    return SimpleNamespace(end_date=END, status=status)


def _fr(status: FinalReportStatus) -> Any:
    return SimpleNamespace(status=status)


def _win(asn: Any, fr: Any, today: date, *, enabled: bool = True, days: int = 49) -> dict:
    return submission_window(asn, fr, deadline_enabled=enabled, grace_days=days, today=today)


# --- Sof qoida -------------------------------------------------------------------------------


def test_muddat_ichida_va_oxirgi_kun() -> None:
    w = _win(_asn(), None, date(2026, 12, 20))
    assert w["can_submit"] is True
    assert w["deadline"] == date(2027, 2, 15)  # 28.12 + 7 hafta
    assert w["days_left"] == 57
    assert w["grace_days"] == 49
    # Oxirgi kun ham kiradi
    assert _win(_asn(), None, date(2027, 2, 15))["can_submit"] is True


def test_muddat_otgach_yangi_yuklash_yoq() -> None:
    w = _win(_asn(), None, date(2027, 2, 16))
    assert w["can_submit"] is False
    assert w["reason"] == "Hisobot topshirish muddati 15.02.2027 da tugagan"
    # Yuborilgan (kutilayotgan) hisobotni almashtirish ham yangi yuklash hisoblanadi
    assert _win(_asn(), _fr(FinalReportStatus.SUBMITTED), date(2027, 2, 16))["can_submit"] is False


def test_qaytarilgan_hisobot_har_doim_qayta_yuklanadi() -> None:
    rejected = _fr(FinalReportStatus.REJECTED)
    late = _win(_asn(), rejected, date(2027, 6, 1))
    assert late["can_submit"] is True and late["resubmit_only"] is True
    # Yakunlangan amaliyotda ham (Super Admin qaytargan bo'lsa)
    assert _win(_asn(COMPLETED), rejected, date(2027, 6, 1))["can_submit"] is True


def test_bekor_qilingan_va_yakunlangan() -> None:
    today = date(2026, 12, 20)
    cancelled = _win(_asn(CANCELLED), _fr(FinalReportStatus.REJECTED), today)
    assert cancelled["can_submit"] is False
    assert cancelled["reason"] == fr_svc.CANCELLED_MESSAGE
    completed = _win(_asn(COMPLETED), None, today)
    assert completed["can_submit"] is False
    assert completed["reason"] == fr_svc.COMPLETED_MESSAGE


def test_tasdiqlangan_ozgarmaydi_va_cheklov_ochiq() -> None:
    approved = _win(_asn(), _fr(FinalReportStatus.APPROVED), date(2026, 12, 20))
    assert approved["reason"] == fr_svc.APPROVED_MESSAGE
    off = _win(_asn(), None, date(2030, 1, 1), enabled=False)
    assert off["can_submit"] is True
    assert off["deadline"] is None and off["days_left"] is None and off["grace_days"] is None
    # 0 kun — oxirgi kun amaliyot tugash kunining o'zi
    assert _win(_asn(), None, END, days=0)["deadline"] == END
    assert _win(_asn(), None, END + timedelta(days=1), days=0)["can_submit"] is False


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        (None, (True, 49)),
        ({}, (True, 49)),
        ({"final_report_window": {"enabled": False}}, (False, 49)),
        ({"final_report_window": {"enabled": True, "grace_days": 14}}, (True, 14)),
        ({"final_report_window": {"grace_days": "abc"}}, (True, 49)),
        ({"final_report_window": {"grace_days": 9999}}, (True, 49)),
        ({"final_report_window": {"grace_days": True}}, (True, 49)),
        ({"final_report_window": "buzuq"}, (True, 49)),
    ],
)
def test_sozlama_standart_7_hafta(extra: Any, expected: tuple[bool, int]) -> None:
    assert settings_svc.final_report_window(SimpleNamespace(extra=extra)) == expected  # type: ignore[arg-type]


# --- PostgreSQL ------------------------------------------------------------------------------


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    assert URL
    engine = create_async_engine(URL)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        s = await settings_svc.ensure_settings(session)
        saved_extra = dict(s.extra or {})
        yield session
        # Sozlama boshqa testlarga ta'sir qilmasin
        s = await settings_svc.ensure_settings(session)
        s.extra = saved_extra
        await session.commit()
        await settings_svc.invalidate_cache()
    await engine.dispose()


@pytest.fixture
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "storage" / "uploads"
    root.mkdir(parents=True)
    monkeypatch.setattr(uploads, "STORAGE_ROOT", root)
    return root


def _put_file(storage: Path, owner: User, name: str) -> dict[str, Any]:
    folder = storage / "u" / str(owner.id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(b"%PDF-1.4 test")
    return {
        "id": uuid4().hex,
        "path": f"uploads/u/{owner.id}/{name}",
        "name": name,
        "size": 13,
        "uploaded_by_id": str(owner.id),
    }


async def _student_user(db: AsyncSession, asn: PracticeAssignment) -> User:
    student = await db.get(Student, asn.student_id)
    assert student is not None
    user = await db.get(User, student.user_id)
    assert user is not None
    return user


def _client(db: AsyncSession, user: User) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(final_reports_api.router, prefix="/api/v1")

    async def override_db() -> AsyncIterator[AsyncSession]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: user
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def _ended_long_ago(db: AsyncSession) -> tuple[PracticeAssignment, User]:
    """`_setup` dagi a42 — 60 kun oldin tugagan (7 haftalik muddat o'tgan)."""
    from test_baholash_qaydnomasi_db import _setup

    ctx = await _setup(db)
    a42: PracticeAssignment = ctx["a42"]
    a42.start_date = ctx["today"] - timedelta(days=150)
    a42.end_date = ctx["today"] - timedelta(days=60)
    await db.commit()
    return a42, await _student_user(db, a42)


@needs_db
async def test_muddat_otgan_yuklash_400_qaytarilgani_201(db: AsyncSession, storage: Path) -> None:
    a42, stu = await _ended_long_ago(db)
    url = f"/api/v1/final-reports/by-assignment/{a42.id}"
    async with _client(db, stu) as c:
        window = await c.get(f"/api/v1/final-reports/window/{a42.id}")
        late = await c.post(
            url, json={"title": "Kech", "file_attachment": _put_file(storage, stu, "a.pdf")}
        )
    assert window.status_code == 200
    body = window.json()
    assert body["can_submit"] is False and body["days_left"] == -11
    assert late.status_code == 400
    assert "muddati" in late.json()["detail"]

    # Rahbar qaytargan hisobot — muddat o'tgan bo'lsa ham qayta yuklanadi, tarix saqlanadi
    db.add(
        FinalReport(
            assignment_id=a42.id,
            title="Birinchi",
            file_attachment=_put_file(storage, stu, "birinchi.pdf"),
            status=FinalReportStatus.REJECTED,
            reviewer_note="Xulosa yo'q",
        )
    )
    await db.commit()
    async with _client(db, stu) as c:
        window = await c.get(f"/api/v1/final-reports/window/{a42.id}")
        again = await c.post(
            url, json={"title": "Tuzatildi", "file_attachment": _put_file(storage, stu, "b.pdf")}
        )
    assert window.json()["can_submit"] is True and window.json()["resubmit_only"] is True
    assert again.status_code == 201, again.text
    assert again.json()["status"] == "submitted"
    assert again.json()["previous_files_count"] == 1


@needs_db
async def test_sozlama_ochirilsa_cheklov_yoq(db: AsyncSession, storage: Path) -> None:
    a42, stu = await _ended_long_ago(db)
    s = await settings_svc.ensure_settings(db)
    s.extra = {**(s.extra or {}), "attendance_control": {"enabled": True, "threshold": 70}}
    await db.commit()

    out = await settings_svc.update_settings(
        db, settings_svc_update(final_report_deadline_enabled=False, final_report_grace_days=14)
    )
    assert out["final_report_deadline_enabled"] is False
    assert out["final_report_grace_days"] == 14
    # Boshqa `extra` sozlamalari saqlanadi
    assert out["attendance_control_enabled"] is True and out["attendance_threshold"] == 70

    async with _client(db, stu) as c:
        res = await c.post(
            f"/api/v1/final-reports/by-assignment/{a42.id}",
            json={"title": "Hisobot", "file_attachment": _put_file(storage, stu, "c.pdf")},
        )
    assert res.status_code == 201, res.text


@needs_db
async def test_bekor_qilingan_amaliyot(db: AsyncSession, storage: Path) -> None:
    from test_baholash_qaydnomasi_db import _setup

    ctx = await _setup(db)
    a42: PracticeAssignment = ctx["a42"]
    a42.status = AssignmentStatus.CANCELLED
    await db.commit()
    stu = await _student_user(db, a42)
    async with _client(db, stu) as c:
        res = await c.post(
            f"/api/v1/final-reports/by-assignment/{a42.id}",
            json={"title": "Hisobot", "file_attachment": _put_file(storage, stu, "d.pdf")},
        )
    assert res.status_code == 400
    assert res.json()["detail"] == fr_svc.CANCELLED_MESSAGE


def settings_svc_update(**fields: Any) -> Any:
    from app.schemas.system_settings import SystemSettingsUpdate

    return SystemSettingsUpdate(**fields)
