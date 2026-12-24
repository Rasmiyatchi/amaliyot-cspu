"""Amaliyot rahbari baholash qulfi (2026-12-23) — PostgreSQL bilan, haqiqiy endpoint'lar orqali.

- kirishi «Kirish cheklangan» rejimida cheklangan talabani rahbar baholay olmaydi (admin — oladi);
- baholash muddati o'tgach rahbarga yopiq, baholanmagan mezon 0;
- Super Admin muddatni shu talaba uchun uzaytiradi;
- rahbar ro'yxatida muddat va cheklov belgisi; sozlamalar API; past davomat Excel'i.

Faqat `TEST_DATABASE_URL` berilganda ishlaydi:

    set TEST_DATABASE_URL=postgresql+asyncpg://t:t@127.0.0.1:55437/t
    pytest tests/test_grading_lock_db.py
"""

import io
import os
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from app.api.deps import get_current_user
from app.api.v1 import attendance_control as attendance_control_api
from app.api.v1 import final_reports as final_reports_api
from app.api.v1 import grading as grading_api
from app.api.v1 import practice_assignments as assignments_api
from app.api.v1 import system_settings as settings_api
from app.api.v1 import tasks as tasks_api
from app.api.v1 import uploads as uploads_api
from app.core.clock import today_uzb
from app.db.session import get_db
from app.models.access_restriction import AccessRestriction
from app.models.audit_log import AuditLog
from app.models.enums import (
    FinalReportStatus,
    RestrictionMode,
    RestrictionTarget,
    TaskStatus,
    UserRole,
)
from app.models.final_report import FinalReport
from app.models.practice_assignment import PracticeAssignment
from app.models.student import Student
from app.models.task import Task
from app.models.user import User
from app.services import attendance_control, grading_lock, uploads
from app.services import system_settings as settings_svc
from app.services.grading_lock import DeadlineConfig
from fastapi import FastAPI
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from test_baholash_qaydnomasi_db import _setup, _user

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL berilmagan")


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    assert URL
    engine = create_async_engine(URL)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        yield session
    await engine.dispose()


@pytest.fixture
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "storage" / "uploads"
    root.mkdir(parents=True)
    monkeypatch.setattr(uploads, "STORAGE_ROOT", root)
    return root


@pytest.fixture
def config(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, DeadlineConfig]]:
    """Muddat sozlamasi bazadagi singleton'ga yozilmaydi — boshqa testlarga ta'sir qilmasin."""
    holder = {"cfg": DeadlineConfig()}

    async def fake_load_config(_db: AsyncSession) -> DeadlineConfig:
        return holder["cfg"]

    monkeypatch.setattr(grading_lock, "load_config", fake_load_config)
    yield holder


def _client(db: AsyncSession, current: dict[str, User]) -> httpx.AsyncClient:
    app = FastAPI()
    for r in (
        tasks_api.router,
        grading_api.router,
        final_reports_api.router,
        assignments_api.router,
        uploads_api.router,
        settings_api.router,
        attendance_control_api.router,
    ):
        app.include_router(r, prefix="/api/v1")

    async def override_db() -> AsyncIterator[AsyncSession]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def _super_admin(db: AsyncSession) -> User:
    user = _user(UserRole.SUPER_ADMIN, "Super", "Admin")
    db.add(user)
    await db.commit()
    return user


async def _student(db: AsyncSession, asn: PracticeAssignment) -> Student:
    student = await db.get(Student, asn.student_id)
    assert student is not None
    return student


async def _restrict(
    db: AsyncSession,
    *,
    user_id: Any = None,
    group_id: Any = None,
    mode: RestrictionMode = RestrictionMode.RESTRICTED,
    ends_at: datetime | None = None,
) -> AccessRestriction:
    r = AccessRestriction(
        target_type=RestrictionTarget.USER if user_id else RestrictionTarget.GROUP,
        user_id=user_id,
        group_id=group_id,
        mode=mode,
        ends_at=ends_at,
        is_active=True,
    )
    db.add(r)
    await db.commit()
    return r


async def _submitted_task(db: AsyncSession, asn: PracticeAssignment) -> Task:
    return (
        await db.execute(
            select(Task).where(Task.assignment_id == asn.id, Task.status == TaskStatus.SUBMITTED)
        )
    ).scalar_one()


def _saved_pdfs(storage: Path) -> list[Path]:
    return list(storage.rglob("*.pdf"))


async def test_cheklangan_talabani_rahbar_baholay_olmaydi(
    db: AsyncSession, storage: Path, config: dict[str, DeadlineConfig]
) -> None:
    ctx = await _setup(db)
    a42, a_field = ctx["a42"], ctx["a_field"]
    student = await _student(db, a42)
    restriction = await _restrict(db, user_id=student.user_id)
    task = await _submitted_task(db, a42)
    report = FinalReport(
        assignment_id=a42.id,
        title="Hisobot",
        file_attachment=None,
        status=FinalReportStatus.SUBMITTED,
    )
    db.add(report)
    await db.commit()

    current = {"user": ctx["sv_user"]}
    async with _client(db, current) as client:
        r = await client.post(f"/api/v1/tasks/{task.id}/approve", json={"points_earned": 10})
        assert r.status_code == 403
        assert r.json()["detail"] == grading_lock.RESTRICTED_DETAIL
        r = await client.post(f"/api/v1/tasks/{task.id}/reject", json={"rejection_reason": "Qayta"})
        assert r.status_code == 403
        r = await client.post(
            f"/api/v1/grading/assignments/{a42.id}/criteria", json={"key": "defense", "score": 5}
        )
        assert r.status_code == 403
        r = await client.post(f"/api/v1/grading/assignments/{a42.id}/finalize")
        assert r.status_code == 403
        r = await client.post(f"/api/v1/final-reports/{report.id}/review", json={"approve": True})
        assert r.status_code == 403
        r = await client.post(
            f"/api/v1/final-reports/{report.id}/return", json={"reason": "Qayta ishlang"}
        )
        assert r.status_code == 403
        assert r.json()["detail"] == grading_lock.RESTRICTED_DETAIL
        r = await client.post(
            f"/api/v1/uploads/entity/task/{task.id}",
            files={"file": ("izoh.pdf", b"%PDF-1.4 test", "application/pdf")},
        )
        assert r.status_code == 403
        assert _saved_pdfs(storage) == []  # fayl diskka yozilmadi

        # Ko'rish ochiq
        r = await client.get(f"/api/v1/grading/assignments/{a42.id}")
        assert r.status_code == 200
        assert r.json()["student_restricted"] is True

        # Shu rahbarning boshqa talabasi — odatdagidek
        r = await client.post(
            f"/api/v1/grading/assignments/{a_field.id}/criteria",
            json={"key": "report", "score": 15},
        )
        assert r.status_code == 200

        # Super Admin baholay oladi
        current["user"] = await _super_admin(db)
        r = await client.post(
            f"/api/v1/grading/assignments/{a42.id}/criteria", json={"key": "defense", "score": 5}
        )
        assert r.status_code == 200

        # Cheklov bekor qilinsa — rahbarga yana ochiq
        restriction.is_active = False
        await db.commit()
        current["user"] = ctx["sv_user"]
        r = await client.post(f"/api/v1/tasks/{task.id}/approve", json={"points_earned": 10})
        assert r.status_code == 200, r.text

    await db.refresh(task)
    assert task.status == TaskStatus.APPROVED


async def test_texnik_ishlar_rejimi_va_guruh_cheklovi(
    db: AsyncSession, config: dict[str, DeadlineConfig]
) -> None:
    ctx = await _setup(db)
    a_field, a_empty = ctx["a_field"], ctx["a_empty"]
    field_student = await _student(db, a_field)
    group_r = await _restrict(db, group_id=field_student.group_id)

    current = {"user": ctx["sv_user"]}

    async def set_report(asn: PracticeAssignment, key: str) -> int:
        r = await client.post(
            f"/api/v1/grading/assignments/{asn.id}/criteria", json={"key": key, "score": 5}
        )
        return r.status_code

    async with _client(db, current) as client:
        assert await set_report(a_field, "report") == 403  # guruh cheklovi
        # Shaxsiy cheklov guruhnikidan ustun — «texnik ishlar» rejimi baholashni yopmaydi
        await _restrict(db, user_id=field_student.user_id, mode=RestrictionMode.MAINTENANCE)
        assert await set_report(a_field, "report") == 200

        group_r.is_active = False
        await db.commit()
        # Muddati tugagan cheklov — amal qilmaydi
        empty_student = await _student(db, a_empty)
        await _restrict(
            db, user_id=empty_student.user_id, ends_at=datetime.now(UTC) - timedelta(hours=1)
        )
        assert await set_report(a_empty, "defense") == 200


async def test_muddat_otgach_rahbarga_yopiq_adminga_ochiq_baholanmagan_0(
    db: AsyncSession, config: dict[str, DeadlineConfig]
) -> None:
    ctx = await _setup(db)
    today: date = ctx["today"]
    a42, a_field = ctx["a42"], ctx["a_field"]
    a_field.start_date = today - timedelta(days=20)
    a_field.end_date = today - timedelta(days=1)
    await db.commit()
    config["cfg"] = DeadlineConfig(enabled=True, days=0)

    current = {"user": ctx["sv_user"]}
    async with _client(db, current) as client:
        r = await client.get(f"/api/v1/grading/assignments/{a_field.id}")
        body = r.json()
        assert body["grading_deadline"] == (today - timedelta(days=1)).isoformat()
        assert body["grading_deadline_passed"] is True
        report = next(c for c in body["criteria"] if c["key"] == "report")
        assert report["score"] == 0
        assert report["auto_zero"] is True
        assert body["missing_criteria"] == []

        r = await client.post(
            f"/api/v1/grading/assignments/{a_field.id}/criteria",
            json={"key": "report", "score": 15},
        )
        assert r.status_code == 403
        assert f"{today - timedelta(days=1):%d.%m.%Y}" in r.json()["detail"]

        # Muddati o'tmagan talaba — ochiq
        r = await client.post(
            f"/api/v1/grading/assignments/{a42.id}/criteria", json={"key": "defense", "score": 9}
        )
        assert r.status_code == 200

        # Super Admin muddatdan keyin ham qo'yadi — 0 o'rniga haqiqiy ball
        current["user"] = await _super_admin(db)
        r = await client.post(
            f"/api/v1/grading/assignments/{a_field.id}/criteria",
            json={"key": "report", "score": 15},
        )
        assert r.status_code == 200
        report = next(c for c in r.json()["criteria"] if c["key"] == "report")
        assert (report["score"], report["auto_zero"]) == (15, False)


async def test_super_admin_muddatni_uzaytiradi(
    db: AsyncSession, config: dict[str, DeadlineConfig]
) -> None:
    ctx = await _setup(db)
    today: date = ctx["today"]
    a_field = ctx["a_field"]
    a_field.start_date = today - timedelta(days=20)
    a_field.end_date = today - timedelta(days=1)
    await db.commit()
    config["cfg"] = DeadlineConfig(enabled=True, days=0)
    new_deadline = today + timedelta(days=5)

    current = {"user": ctx["sv_user"]}

    async def grade() -> int:
        r = await client.post(
            f"/api/v1/grading/assignments/{a_field.id}/criteria",
            json={"key": "report", "score": 12},
        )
        return r.status_code

    async with _client(db, current) as client:
        assert await grade() == 403
        # Rahbar o'zi uzaytira olmaydi
        r = await client.put(
            f"/api/v1/practice-assignments/{a_field.id}/grading-deadline",
            json={"deadline": new_deadline.isoformat()},
        )
        assert r.status_code == 403

        super_admin = await _super_admin(db)
        current["user"] = super_admin
        r = await client.put(
            f"/api/v1/practice-assignments/{a_field.id}/grading-deadline",
            json={"deadline": new_deadline.isoformat()},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["grading_deadline"] == new_deadline.isoformat()
        assert body["grading_deadline_override"] == new_deadline.isoformat()
        assert body["grading_deadline_default"] == (today - timedelta(days=1)).isoformat()
        assert body["grading_deadline_passed"] is False

        log = (
            await db.execute(
                select(AuditLog).where(
                    AuditLog.entity_id == a_field.id, AuditLog.actor_user_id == super_admin.id
                )
            )
        ).scalar_one()
        assert "uzaytirildi" in log.summary

        current["user"] = ctx["sv_user"]
        assert await grade() == 200

        # Bekor qilish — sozlamadagi muddat qaytadi
        current["user"] = super_admin
        r = await client.put(
            f"/api/v1/practice-assignments/{a_field.id}/grading-deadline", json={"deadline": None}
        )
        assert r.status_code == 200
        assert r.json()["grading_deadline_override"] is None
        current["user"] = ctx["sv_user"]
        assert await grade() == 403


async def test_rahbar_royxatida_muddat_va_cheklov(
    db: AsyncSession, config: dict[str, DeadlineConfig]
) -> None:
    ctx = await _setup(db)
    today: date = ctx["today"]
    fall_date = today + timedelta(days=40)  # amaliyotlar today+30 da tugaydi
    config["cfg"] = DeadlineConfig(enabled=True, days=14, fall_date=fall_date)
    restricted = await _student(db, ctx["a_empty"])
    await _restrict(db, user_id=restricted.user_id)

    async with _client(db, {"user": ctx["sv_user"]}) as client:
        r = await client.get(
            "/api/v1/practice-assignments/my", params={"academic_year_id": str(ctx["year"].id)}
        )
    assert r.status_code == 200
    items = {i["id"]: i for i in r.json()}
    ids = {str(ctx[k].id) for k in ("a42", "a_field", "a_empty")}
    assert ids <= set(items)
    for aid in ids:
        assert items[aid]["grading_deadline"] == fall_date.isoformat()
        assert items[aid]["grading_deadline_passed"] is False
    assert items[str(ctx["a_empty"].id)]["student_restricted"] is True
    assert items[str(ctx["a42"].id)]["student_restricted"] is False


@pytest.fixture
async def restore_settings(db: AsyncSession) -> AsyncIterator[None]:
    s = await settings_svc.ensure_settings(db)
    saved = dict(s.extra or {})
    yield
    s = await settings_svc.ensure_settings(db)
    s.extra = saved
    await db.commit()
    await settings_svc.invalidate_cache()


async def test_sozlamalar_api(db: AsyncSession, restore_settings: None) -> None:
    super_admin = await _super_admin(db)
    async with _client(db, {"user": super_admin}) as client:
        r = await client.patch(
            "/api/v1/system-settings",
            json={
                "grading_deadline_enabled": True,
                "grading_deadline_days": 21,
                "grading_deadline_fall_date": "2027-01-30",
            },
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["grading_deadline_enabled"] is True
        assert body["grading_deadline_days"] == 21
        assert body["grading_deadline_fall_date"] == "2027-01-30"
        assert body["grading_deadline_spring_date"] is None
        assert body["grading_deadline_enabled_on"] == today_uzb().isoformat()

        cfg = await grading_lock.load_config(db)
        assert cfg.enabled and cfg.days == 21 and cfg.fall_date == date(2027, 1, 30)

        r = await client.patch("/api/v1/system-settings", json={"grading_deadline_fall_date": None})
        assert r.json()["grading_deadline_fall_date"] is None
        assert r.json()["grading_deadline_days"] == 21

        r = await client.patch("/api/v1/system-settings", json={"grading_deadline_days": 400})
        assert r.status_code == 422


async def test_past_davomat_excel_endpoint(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    data: dict[str, Any] = {
        "enabled": True,
        "threshold": 60,
        "items": [
            {
                "student_full_name": "Aliyeva Malika",
                "student_last_name": "Aliyeva",
                "student_first_name": "Malika",
                "student_middle_name": "Rustamovna",
                "faculty_name": "Tabiiy fanlar",
                "direction_name": "Biologiya",
                "course": 3,
                "group_name": "B-301",
                "practice_type_name": "4+2",
                "percent": 42,
                "green_days": 21,
                "expected_days": 50,
                "restricted": False,
            }
        ],
    }

    async def fake_list(_db: AsyncSession) -> dict[str, Any]:
        return data

    monkeypatch.setattr(attendance_control, "list_warnings", fake_list)
    super_admin = await _super_admin(db)
    current = {"user": super_admin}
    async with _client(db, current) as client:
        r = await client.get("/api/v1/attendance-control/warnings.xlsx")
        assert r.status_code == 200
        assert "past_davomat_60foiz_" in r.headers["content-disposition"]
        ws = load_workbook(io.BytesIO(r.content)).active
        assert ws is not None
        assert ws.cell(row=6, column=2).value == "Aliyeva Malika Rustamovna"
        log = (
            await db.execute(
                select(AuditLog).where(
                    AuditLog.actor_user_id == super_admin.id,
                    AuditLog.entity_type == "attendance_warnings",
                )
            )
        ).scalar_one()
        assert log.action == "export"

        # Faqat Super Admin
        current["user"] = _user(UserRole.ADMIN, "Admin", "Fakultet")
        r = await client.get("/api/v1/attendance-control/warnings.xlsx")
        assert r.status_code == 403

        current["user"] = super_admin
        data["enabled"] = False
        r = await client.get("/api/v1/attendance-control/warnings.xlsx")
        assert r.status_code == 409
