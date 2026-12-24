"""Audit jurnali takomillashtirish (2026-12-23) — PostgreSQL bilan, haqiqiy endpoint'lar orqali.

- yozilmay kelgan amallar endi jurnalda: topshiriq shabloni (umumiy deadline), akademik
  tuzilma, rahbarning birinchi bahosi, kundalik tasdig'i, parol o'zgarishi, CSV eksport;
- talaba «Tarix»i: yangi yozuvlar `subject_student_ids` bo'yicha, eskilari obyekt bo'yicha;
- topilmagan login niqoblanadi, mavjud login talaba tarixiga tushadi;
- kirish yozuvlari 12 oydan keyin tozalanadi, boshqa yozuvlarga tegilmaydi.

Faqat `TEST_DATABASE_URL` berilganda ishlaydi:

    set TEST_DATABASE_URL=postgresql+asyncpg://t:t@127.0.0.1:55437/t
    pytest tests/test_audit_history_db.py
"""

import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from app.api.deps import get_current_user
from app.api.v1 import academic as academic_api
from app.api.v1 import audit_logs as audit_logs_api
from app.api.v1 import auth as auth_api
from app.api.v1 import exports as exports_api
from app.api.v1 import tasks as tasks_api
from app.core.security import hash_password_async
from app.db.session import get_db
from app.models.audit_log import AuditLog
from app.models.audit_log_hidden import AuditLogHidden
from app.models.enums import JournalStatus, TaskStatus, UserRole
from app.models.practice_assignment import PracticeAssignment
from app.models.student import Student
from app.models.task import JournalEntry, Task
from app.models.user import User
from app.services import audit_log as audit
from fastapi import FastAPI
from sqlalchemy import func, select, text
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


def _client(db: AsyncSession, current: dict[str, User]) -> httpx.AsyncClient:
    app = FastAPI()
    for r in (
        tasks_api.router,
        academic_api.router,
        audit_logs_api.router,
        auth_api.router,
        exports_api.router,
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


async def _entries(db: AsyncSession, **where: Any) -> list[AuditLog]:
    stmt = select(AuditLog).where(
        *(getattr(AuditLog, k) == v for k, v in where.items())
    ).order_by(AuditLog.created_at)
    return list((await db.execute(stmt)).scalars().all())


async def _student_of(db: AsyncSession, asn: PracticeAssignment) -> Student:
    student = await db.get(Student, asn.student_id)
    assert student is not None
    return student


async def test_shablon_deadline_va_akademik_tuzilma_jurnalga(db: AsyncSession) -> None:
    ctx = await _setup(db)
    admin = await _super_admin(db)
    current = {"user": admin}
    tpl_id = (
        await db.execute(
            select(Task.template_id).where(Task.assignment_id == ctx["a42"].id).limit(1)
        )
    ).scalar_one()
    async with _client(db, current) as client:
        r = await client.patch(
            f"/api/v1/task-templates/{tpl_id}", json={"due_date": "2026-12-28"}
        )
        assert r.status_code == 200, r.text
        # O'zgarishsiz tahrir yozilmaydi
        r = await client.patch(
            f"/api/v1/task-templates/{tpl_id}", json={"due_date": "2026-12-28"}
        )
        assert r.status_code == 200

        tag = uuid4().hex[:6]
        r = await client.post("/api/v1/academic/faculties", json={"name": f"Audit {tag}"})
        assert r.status_code == 201, r.text
        fac_id = r.json()["id"]
        r = await client.patch(
            f"/api/v1/academic/faculties/{fac_id}", json={"name": f"Audit2 {tag}"}
        )
        assert r.status_code == 200
        r = await client.delete(f"/api/v1/academic/faculties/{fac_id}")
        assert r.status_code == 204

    tpl_logs = await _entries(db, entity_type="task_template", entity_id=tpl_id)
    assert len(tpl_logs) == 1
    entry = tpl_logs[0]
    assert entry.action == "update"
    assert entry.actor_user_id == admin.id
    assert entry.summary.startswith("Topshiriq shabloni tahrirlandi:")
    assert entry.metadata_json == {
        "changes": [{"field": "due_date", "before": None, "after": "2026-12-28"}]
    }

    fac_logs = await _entries(db, entity_type="faculty", entity_id=UUID(fac_id))
    assert [e.action for e in fac_logs] == ["create", "update", "delete"]
    assert fac_logs[0].summary == f"Fakultet yaratildi: Audit {tag}"
    assert {"field": "name", "before": None, "after": f"Audit {tag}"} in (
        fac_logs[0].metadata_json or {}
    )["changes"]
    assert (fac_logs[1].metadata_json or {})["changes"] == [
        {"field": "name", "before": f"Audit {tag}", "after": f"Audit2 {tag}"}
    ]
    assert fac_logs[2].summary == f"Fakultet o'chirildi: Audit2 {tag}"


async def test_rahbar_bahosi_va_tarix(db: AsyncSession) -> None:
    ctx = await _setup(db)
    a42, a_field = ctx["a42"], ctx["a_field"]
    student = await _student_of(db, a42)
    other = await _student_of(db, a_field)
    task = (
        await db.execute(
            select(Task).where(Task.assignment_id == a42.id, Task.status == TaskStatus.SUBMITTED)
        )
    ).scalar_one()
    entry = JournalEntry(
        assignment_id=a42.id,
        date=ctx["today"],
        content_md="Bugun dars o'tdim",
        status=JournalStatus.SUBMITTED,
    )
    db.add(entry)
    # Eski (ustun qo'shilishidan oldingi) yozuvlar — obyekt bo'yicha topilishi kerak
    student_user = await db.get(User, student.user_id)
    assert student_user is not None
    legacy_asn = AuditLog(
        action="update",
        entity_type="practice_assignment",
        entity_id=a42.id,
        summary="Eski: biriktirish tahrirlandi",
    )
    legacy_login = AuditLog(
        action="login_failed",
        entity_type="session",
        summary="Eski: kirish muvaffaqiyatsiz",
        metadata_json={"username": student_user.username.upper()},
    )
    legacy_other = AuditLog(
        action="update",
        entity_type="practice_assignment",
        entity_id=a_field.id,
        summary="Eski: boshqa talaba",
    )
    db.add_all([legacy_asn, legacy_login, legacy_other])
    await db.commit()

    current = {"user": ctx["sv_user"]}
    async with _client(db, current) as client:
        # Rahbarning BIRINCHI bahosi ham jurnalga tushadi
        r = await client.post(f"/api/v1/tasks/{task.id}/approve", json={"points_earned": 27})
        assert r.status_code == 200, r.text
        r = await client.post(f"/api/v1/journal/{entry.id}/approve")
        assert r.status_code == 200, r.text

        current["user"] = await _super_admin(db)
        r = await client.get(
            "/api/v1/audit-logs", params={"student_id": str(student.id), "page_size": 100}
        )
        assert r.status_code == 200, r.text
        summaries = [i["summary"] for i in r.json()["items"]]

    grade = (await _entries(db, entity_type="task", entity_id=task.id))[-1]
    assert grade.action == "grade"
    assert grade.actor_user_id == ctx["sv_user"].id
    assert grade.summary.endswith("— 27 ball")
    assert grade.subject_student_ids == [student.id]
    assert {"field": "status", "before": "submitted", "after": "approved"} in (
        grade.metadata_json or {}
    )["changes"]
    journal = (await _entries(db, entity_type="journal_entry", entity_id=entry.id))[-1]
    assert journal.action == "approve"
    assert journal.subject_student_ids == [student.id]

    assert grade.summary in summaries
    assert journal.summary in summaries
    assert "Eski: biriktirish tahrirlandi" in summaries
    assert "Eski: kirish muvaffaqiyatsiz" in summaries
    assert "Eski: boshqa talaba" not in summaries
    assert other.id != student.id


async def test_login_niqoblash_va_parol_ozgarishi(db: AsyncSession) -> None:
    ctx = await _setup(db)
    student = await _student_of(db, ctx["a42"])
    st_user = await db.get(User, student.user_id)
    assert st_user is not None
    st_user.password_hash = await hash_password_async("Eski-parol-123")
    await db.commit()
    secret = f"MeningParolim{uuid4().hex[:4]}"

    username, user_id, student_id = st_user.username, st_user.id, student.id
    current = {"user": st_user}
    async with _client(db, current) as client:
        # Login maydoniga adashib parol yozildi — jurnalga ochiq tushmasin
        r = await client.post("/api/v1/auth/login", json={"username": secret, "password": "xxxxx"})
        assert r.status_code == 401
        r = await client.post(
            "/api/v1/auth/login", json={"username": username, "password": "noto'g'ri"}
        )
        assert r.status_code == 401
        # Umumiy sessiya: muvaffaqiyatsiz kirish rollback qilgani uchun obyekt yangilanadi
        await db.refresh(st_user)
        r = await client.post(
            "/api/v1/auth/me/change-password",
            json={"current_password": "Eski-parol-123", "new_password": "Yangi-parol-456"},
        )
        assert r.status_code == 204, r.text

    failed = (
        (
            await db.execute(
                select(AuditLog)
                .where(AuditLog.action == "login_failed")
                .order_by(AuditLog.created_at.desc())
                .limit(2)
            )
        )
        .scalars()
        .all()
    )
    masked, known = failed[1], failed[0]
    assert secret not in masked.summary
    assert secret not in str(masked.metadata_json)
    assert (masked.metadata_json or {})["username"] == audit.mask_login(secret)
    assert masked.subject_student_ids is None
    assert (known.metadata_json or {})["username"] == username
    assert known.subject_student_ids == [student_id]

    changed = (await _entries(db, action="password_change", entity_id=user_id))[-1]
    assert changed.entity_type == "account"
    assert changed.actor_user_id == user_id
    assert changed.subject_student_ids == [student_id]
    assert "Yangi-parol" not in str(changed.metadata_json)


async def test_csv_eksport_jurnalga(db: AsyncSession) -> None:
    admin = await _super_admin(db)
    async with _client(db, {"user": admin}) as client:
        r = await client.get("/api/v1/exports/students.csv", params={"course": 3})
        assert r.status_code == 200, r.text
    entry = (await _entries(db, action="export", entity_type="student"))[-1]
    assert entry.actor_user_id == admin.id
    assert entry.summary == "Talabalar ro'yxati yuklab olindi (CSV)"
    assert (entry.metadata_json or {})["filters"] == {"course": 3}


async def test_kirish_yozuvlari_12_oydan_keyin_tozalanadi(db: AsyncSession) -> None:
    now = datetime.now(UTC)
    old_login = AuditLog(
        action="login",
        entity_type="session",
        summary="13 oy oldin",
        created_at=now - timedelta(days=400),
    )
    old_failed = AuditLog(
        action="login_failed",
        entity_type="session",
        summary="13 oy oldin (xato)",
        created_at=now - timedelta(days=400),
    )
    fresh_login = AuditLog(
        action="login",
        entity_type="session",
        summary="11 oy oldin",
        created_at=now - timedelta(days=330),
    )
    old_admin = AuditLog(
        action="update", entity_type="student", summary="Eski ma'muriy amal",
        created_at=now - timedelta(days=800),
    )
    db.add_all([old_login, old_failed, fresh_login, old_admin])
    await db.flush()
    db.add(AuditLogHidden(audit_log_id=old_login.id))
    await db.commit()
    ids = {e.id for e in (old_login, old_failed, fresh_login, old_admin)}

    deleted = await audit.purge_expired_logins(db)
    assert deleted >= 2
    left = set(
        (await db.execute(select(AuditLog.id).where(AuditLog.id.in_(ids)))).scalars().all()
    )
    assert left == {fresh_login.id, old_admin.id}
    hidden = (
        await db.execute(
            select(func.count()).where(AuditLogHidden.audit_log_id == old_login.id)
        )
    ).scalar_one()
    assert hidden == 0
    purge = (await _entries(db, action="purge", entity_type="audit_log"))[-1]
    assert purge.summary.startswith("12 oydan eski kirish yozuvlari tozalandi")

    # Trigger: yangi kirish va ma'muriy yozuvni to'g'ridan-to'g'ri o'chirib bo'lmaydi
    for victim in (fresh_login.id, old_admin.id):
        with pytest.raises(Exception, match="append-only"):
            await db.execute(text("DELETE FROM audit_logs WHERE id = :id"), {"id": victim})
        await db.rollback()


async def test_audit_xatosi_asosiy_amalni_buzmaydi(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Talabani aniqlash xato bersa — yozuv tushmaydi, lekin tranzaksiya buzilmaydi."""
    admin = await _super_admin(db)

    async def broken(*_a: Any, **_k: Any) -> list[UUID]:
        await db.execute(text("SELECT 1/0"))
        return []

    monkeypatch.setattr(audit, "resolve_subjects", broken)
    marker = f"Buzilgan {uuid4().hex[:6]}"
    await audit.log(
        db, actor=admin, action="update", entity_type="student", entity_id=uuid4(),
        summary=marker,
    )
    admin.first_name = "Yangi"
    await db.commit()  # asosiy o'zgarish saqlanadi
    assert (await db.get(User, admin.id, populate_existing=True)).first_name == "Yangi"  # type: ignore[union-attr]
    assert await _entries(db, summary=marker) == []


async def test_eski_tarixda_davomat_kuni_ham_topiladi(db: AsyncSession) -> None:
    ctx = await _setup(db)
    student = await _student_of(db, ctx["a42"])
    from app.models.attendance import AttendanceDay

    day_id = (
        await db.execute(
            select(AttendanceDay.id).where(AttendanceDay.assignment_id == ctx["a42"].id).limit(1)
        )
    ).scalar_one()
    db.add(
        AuditLog(
            action="override",
            entity_type="attendance_day",
            entity_id=day_id,
            summary="Eski: davomat o'zgartirildi",
        )
    )
    await db.commit()
    rows, total = await audit.list_logs(db, student_id=student.id, limit=100)
    assert "Eski: davomat o'zgartirildi" in [r.summary for r in rows]
    assert total == len(rows)
    # Noma'lum talaba — bo'sh
    rows, total = await audit.list_logs(db, student_id=uuid4(), limit=10)
    assert (rows, total) == ([], 0)
