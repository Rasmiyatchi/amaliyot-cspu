"""Topshiriq deadline qulfi (2026-12-23) — PostgreSQL bilan, haqiqiy endpoint'lar orqali.

- amaldagi deadline (individual yoki umumiy) o'tgach talaba topshiriqni yubora, fayl qo'sha
  yoki o'chira olmaydi — rad etilgan va yuborilgan topshiriq ham;
- deadline kuni ochiq; deadline yo'q (o'tgan yil, arxiv) — cheklov yo'q;
- faqat Super Admin biriktirish bo'yicha sana qo'yib qayta ochadi, jurnalga yoziladi.

Faqat `TEST_DATABASE_URL` berilganda ishlaydi:

    set TEST_DATABASE_URL=postgresql+asyncpg://t:t@127.0.0.1:55437/t
    pytest tests/test_task_deadline_lock_db.py
"""

import os
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from app.api.deps import get_current_user
from app.api.v1 import practice_assignments as assignments_api
from app.api.v1 import tasks as tasks_api
from app.api.v1 import uploads as uploads_api
from app.db.session import get_db
from app.models.audit_log import AuditLog
from app.models.enums import TaskStatus, UserRole
from app.models.practice_assignment import PracticeAssignment
from app.models.student import Student
from app.models.task import Task
from app.models.user import User
from app.services import uploads
from app.services.task import TASK_DEADLINE_DETAIL
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from test_task_common_deadline_db import _setup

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


def _client(db: AsyncSession, current: dict[str, User]) -> httpx.AsyncClient:
    app = FastAPI()
    for r in (tasks_api.router, assignments_api.router, uploads_api.router):
        app.include_router(r, prefix="/api/v1")

    async def override_db() -> AsyncIterator[AsyncSession]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def _student_user(db: AsyncSession, asn: PracticeAssignment) -> User:
    student = await db.get(Student, asn.student_id)
    assert student is not None
    user = await db.get(User, student.user_id)
    assert user is not None
    return user


async def _staff(db: AsyncSession, role: UserRole) -> User:
    user = User(
        username=f"d{uuid4().hex[:12]}",
        password_hash="x",
        role=role,
        first_name="Xodim",
        last_name="Test",
        is_active=True,
    )
    db.add(user)
    await db.commit()
    return user


def _saved_pdfs(storage: Path) -> list[Path]:
    return list(storage.rglob("*.pdf"))


def _pdf() -> dict[str, Any]:
    return {"file": ("ish.pdf", b"%PDF-1.4 test", "application/pdf")}


async def _tasks_by_id(client: httpx.AsyncClient, asn: PracticeAssignment) -> dict[str, Any]:
    r = await client.get(f"/api/v1/assignments/{asn.id}/tasks")
    assert r.status_code == 200, r.text
    return {t["id"]: t for t in r.json()}


async def test_deadline_otgach_talaba_yuklay_olmaydi(db: AsyncSession, storage: Path) -> None:
    env = await _setup(db)
    plain, individual = env["plain"], env["individual"]
    common = env["tmpl"].due_date
    detail = TASK_DEADLINE_DETAIL.format(due=f"{common:%d.%m.%Y}")
    task_id = env["task_plain"]

    current = {"user": await _student_user(db, plain)}
    async with _client(db, current) as client:
        items = await _tasks_by_id(client, plain)
        item = items[str(task_id)]
        assert item["submission_locked"] is True
        assert item["submission_open_until"] == common.isoformat()
        assert item["deadline_extended"] is False

        r = await client.post(f"/api/v1/tasks/{task_id}/submit", json={"submission_md": "Ish"})
        assert r.status_code == 403
        assert r.json()["detail"] == detail
        r = await client.post(f"/api/v1/uploads/entity/task/{task_id}", files=_pdf())
        assert r.status_code == 403
        assert _saved_pdfs(storage) == []  # fayl diskka yozilmadi
        r = await client.delete(f"/api/v1/uploads/entity/task/{task_id}/{uuid4().hex}")
        assert r.status_code == 403

        # Rad etilgan va yuborilgan (baholanmagan) topshiriq ham yopiq
        for st in (TaskStatus.REJECTED, TaskStatus.SUBMITTED):
            task = await db.get(Task, task_id)
            assert task is not None
            task.status = st
            await db.commit()
            r = await client.post(
                f"/api/v1/tasks/{task_id}/submit", json={"submission_md": "Qayta"}
            )
            assert r.status_code == 403, st
            r = await client.post(f"/api/v1/uploads/entity/task/{task_id}", files=_pdf())
            assert r.status_code == 403, st

        # Tasdiqlangan — avvalgidek 409 (deadline'dan oldin tekshiriladi)
        task = await db.get(Task, task_id)
        assert task is not None
        task.status = TaskStatus.APPROVED
        await db.commit()
        r = await client.post(f"/api/v1/tasks/{task_id}/submit", json={"submission_md": "X"})
        assert r.status_code == 409

    # Individual deadline kelajakda — umumiy o'tgan bo'lsa ham ochiq
    current["user"] = await _student_user(db, individual)
    async with _client(db, current) as client:
        ind_id = env["task_individual"]
        item = (await _tasks_by_id(client, individual))[str(ind_id)]
        assert item["submission_locked"] is False
        r = await client.post(f"/api/v1/uploads/entity/task/{ind_id}", files=_pdf())
        assert r.status_code == 200, r.text
        r = await client.post(f"/api/v1/tasks/{ind_id}/submit", json={"submission_md": "Ish"})
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "submitted"


async def test_deadline_kuni_ochiq_deadline_yoqlar_cheklanmaydi(
    db: AsyncSession, storage: Path
) -> None:
    env = await _setup(db)
    env["tmpl"].due_date = env["today"]  # deadline — bugun (shu kun ham kiradi)
    await db.commit()

    current = {"user": await _student_user(db, env["plain"])}
    async with _client(db, current) as client:
        tid = env["task_plain"]
        r = await client.post(f"/api/v1/tasks/{tid}/submit", json={"submission_md": "Ish"})
        assert r.status_code == 200, r.text
        assert r.json()["submission_locked"] is False

    # O'tgan o'quv yili yoki arxivdagi biriktirish — umumiy deadline qo'llanmaydi
    env["tmpl"].due_date = env["today"] - timedelta(days=3)
    await db.commit()
    for key in ("old_year", "archived"):
        current["user"] = await _student_user(db, env[key])
        async with _client(db, current) as client:
            tid = env[f"task_{key}"]
            r = await client.post(f"/api/v1/tasks/{tid}/submit", json={"submission_md": "Ish"})
            assert r.status_code == 200, (key, r.text)


async def test_super_admin_talaba_boyicha_qayta_ochadi(db: AsyncSession, storage: Path) -> None:
    env = await _setup(db)
    plain, today = env["plain"], env["today"]
    tid = env["task_plain"]
    student_user = await _student_user(db, plain)
    root = await _staff(db, UserRole.SUPER_ADMIN)
    admin = await _staff(db, UserRole.ADMIN)
    current = {"user": admin}
    until = today + timedelta(days=5)

    async with _client(db, current) as client:
        # Fakultet admini va talaba ocha olmaydi
        for who in (admin, student_user):
            current["user"] = who
            r = await client.put(
                f"/api/v1/practice-assignments/{plain.id}/task-deadline",
                json={"until": until.isoformat()},
            )
            assert r.status_code == 403, who.role

        current["user"] = root
        r = await client.put(
            f"/api/v1/practice-assignments/{plain.id}/task-deadline",
            json={"until": (today - timedelta(days=1)).isoformat()},
        )
        assert r.status_code == 400  # o'tgan sana bilan ochib bo'lmaydi
        r = await client.put(
            f"/api/v1/practice-assignments/{plain.id}/task-deadline",
            json={"until": until.isoformat()},
        )
        assert r.status_code == 200, r.text
        assert r.json()["task_deadline_extension"] == until.isoformat()

        log = (
            await db.execute(
                select(AuditLog).where(
                    AuditLog.entity_id == plain.id,
                    AuditLog.summary.like("Topshiriqlarni yuklash muddati uzaytirildi%"),
                )
            )
        ).scalar_one()
        assert log.actor_user_id == root.id
        assert log.subject_student_ids == [plain.student_id]
        assert log.metadata_json is not None
        assert log.metadata_json["changes"] == [
            {"field": "task_deadline_extension", "before": None, "after": until.isoformat()}
        ]

        current["user"] = student_user
        item = (await _tasks_by_id(client, plain))[str(tid)]
        assert item["submission_locked"] is False
        assert item["deadline_extended"] is True
        assert item["submission_open_until"] == until.isoformat()
        r = await client.post(f"/api/v1/uploads/entity/task/{tid}", files=_pdf())
        assert r.status_code == 200, r.text
        r = await client.post(f"/api/v1/tasks/{tid}/submit", json={"submission_md": "Kech ish"})
        assert r.status_code == 200, r.text

        # Uzaytirish bekor qilinsa — yana yopiq (yuborilgan ishni ham o'zgartirib bo'lmaydi)
        current["user"] = root
        r = await client.put(
            f"/api/v1/practice-assignments/{plain.id}/task-deadline", json={"until": None}
        )
        assert r.status_code == 200, r.text
        assert r.json()["task_deadline_extension"] is None
        current["user"] = student_user
        r = await client.post(f"/api/v1/tasks/{tid}/submit", json={"submission_md": "Yana"})
        assert r.status_code == 403

    # Uzaytirilgan sana ham o'tib ketsa — yopiq
    asn = await db.get(PracticeAssignment, plain.id)
    assert asn is not None
    asn.task_deadline_extension = today - timedelta(days=1)
    await db.commit()
    async with _client(db, {"user": student_user}) as client:
        r = await client.post(f"/api/v1/tasks/{tid}/submit", json={"submission_md": "Yana"})
        assert r.status_code == 403

    # Bekor qilingan biriktirishga ochib bo'lmaydi
    async with _client(db, {"user": root}) as client:
        r = await client.put(
            f"/api/v1/practice-assignments/{env['cancelled'].id}/task-deadline",
            json={"until": until.isoformat()},
        )
        assert r.status_code == 409
