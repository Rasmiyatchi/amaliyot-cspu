"""Topshiriqlarga umumiy deadline — HAQIQIY PostgreSQL'da (2026-11-27).

Faqat `TEST_DATABASE_URL` berilganda ishlaydi (bo'sh, migratsiyalangan TEST bazasi).

Qoidalar:
  * talabaga alohida qo'yilgan deadline (tasks.due_date) doim ustun va HECH QACHON o'zgarmaydi;
  * umumiy deadline (task_templates.due_date) faqat sana tushgan o'quv yilidagi, bekor
    qilinmagan va arxivlanmagan biriktirishlarga qo'llanadi.
"""

import os
from collections.abc import AsyncIterator
from datetime import date, timedelta
from typing import Any
from uuid import uuid4

import pytest
from app.core.clock import today_uzb
from app.models.academic import AcademicYear
from app.models.area import Area
from app.models.enums import (
    AssignmentStatus,
    ObjectKind,
    Semester,
    TaskCategory,
    TaskType,
    UserRole,
)
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.student import Student
from app.models.task import Task, TaskTemplate
from app.models.user import User
from app.schemas.task import TaskTemplateUpdate
from app.services import task as task_svc
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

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


async def _setup(db: AsyncSession) -> dict[str, Any]:
    tag = uuid4().hex[:8]
    today = today_uzb()
    pt = PracticeType(
        code=f"D{tag}",
        name=f"Pedagogik {tag}",
        object_kind=ObjectKind.ANY,
        min_weeks=1,
        max_weeks=10,
    )
    # Joriy o'quv yili (bugunni o'z ichiga oladi) va o'tgan yil
    cur = AcademicYear(
        name=f"C{tag}", start_date=today - timedelta(days=100), end_date=today + timedelta(days=200)
    )
    old = AcademicYear(
        name=f"O{tag}", start_date=today - timedelta(days=500), end_date=today - timedelta(days=150)
    )
    area = Area(name=f"H{tag}", region="Toshkent")
    db.add_all([pt, cur, old, area])
    await db.flush()
    tmpl = TaskTemplate(
        practice_type_id=pt.id,
        course=3,
        semester=Semester.FALL,
        category=TaskCategory.SPIRITUAL,
        type=TaskType.ESSAY,
        title=f"Insho {tag}",
        points=10,
        due_date=today - timedelta(days=3),  # joriy yil ichida, o'tib ketgan
    )
    db.add(tmpl)
    await db.flush()

    async def asn(year: AcademicYear, status: AssignmentStatus, archived: bool = False) -> Any:
        user = User(
            username=f"s{uuid4().hex[:12]}",
            password_hash="x",
            role=UserRole.STUDENT,
            first_name="Ali",
            last_name=f"V{tag}",
        )
        db.add(user)
        await db.flush()
        st = Student(user_id=user.id, hemis_id=uuid4().hex[:12])
        db.add(st)
        await db.flush()
        a = PracticeAssignment(
            student_id=st.id,
            practice_type_id=pt.id,
            academic_year_id=year.id,
            start_date=year.start_date,
            end_date=year.start_date + timedelta(days=60),
            semester=Semester.FALL,
            status=status,
            is_archived=archived,
            area_id=area.id,
        )
        db.add(a)
        await db.flush()
        return a

    env: dict[str, Any] = {"tmpl": tmpl, "today": today}
    env["plain"] = await asn(cur, AssignmentStatus.ACTIVE)
    env["individual"] = await asn(cur, AssignmentStatus.ACTIVE)
    env["old_year"] = await asn(old, AssignmentStatus.COMPLETED)
    env["cancelled"] = await asn(cur, AssignmentStatus.CANCELLED)
    env["archived"] = await asn(cur, AssignmentStatus.COMPLETED, archived=True)
    individual_due = today + timedelta(days=10)
    env["individual_due"] = individual_due
    for key in ("plain", "individual", "old_year", "cancelled", "archived"):
        t = Task(
            assignment_id=env[key].id,
            template_id=tmpl.id,
            due_date=individual_due if key == "individual" else None,
        )
        db.add(t)
        await db.flush()
        env[f"task_{key}"] = t.id
    await db.commit()
    return env


async def _task(db: AsyncSession, env: dict[str, Any], key: str) -> dict[str, Any]:
    (item,) = await task_svc.list_tasks_for_assignment(db, env[key].id)
    return item


async def test_amaldagi_deadline_qoidalari(db: AsyncSession) -> None:
    env = await _setup(db)
    common = env["tmpl"].due_date

    plain = await _task(db, env, "plain")
    assert plain["due_date"] == common and plain["due_date_source"] == "common"
    assert plain["is_overdue"] is True  # umumiy sana o'tgan, topshirilmagan

    ind = await _task(db, env, "individual")
    assert ind["due_date"] == env["individual_due"] and ind["due_date_source"] == "individual"
    assert ind["is_overdue"] is False

    # O'tgan yil, bekor qilingan, arxivlangan — umumiy deadline qo'llanmaydi
    for key in ("old_year", "cancelled", "archived"):
        item = await _task(db, env, key)
        assert item["due_date"] is None and item["due_date_source"] is None, key
        assert item["is_overdue"] is False, key

    single = await task_svc.get_task(db, env["task_plain"])
    assert single["due_date"] == common


async def test_muddati_otganlar_royxati(db: AsyncSession) -> None:
    env = await _setup(db)
    admin = User(
        username=f"a{uuid4().hex[:10]}",
        password_hash="x",
        role=UserRole.SUPER_ADMIN,
        first_name="A",
        last_name="B",
    )
    overdue = {r["task_id"]: r for r in await task_svc.list_overdue_tasks(db, admin)}
    assert env["task_plain"] in overdue
    assert overdue[env["task_plain"]]["days_overdue"] == 3
    for key in ("individual", "old_year", "cancelled", "archived"):
        assert env[f"task_{key}"] not in overdue, key


async def test_shablon_tahriri_individualga_tegmaydi(db: AsyncSession) -> None:
    env = await _setup(db)
    tmpl_id = env["tmpl"].id
    new_common = env["today"] + timedelta(days=30)
    out = await task_svc.update_template(db, tmpl_id, TaskTemplateUpdate(due_date=new_common))
    assert out["due_date"] == new_common

    raw = dict(
        (await db.execute(select(Task.id, Task.due_date).where(Task.template_id == tmpl_id))).all()
    )
    assert raw[env["task_individual"]] == env["individual_due"]  # o'zgarmadi
    assert raw[env["task_plain"]] is None  # umumiy — tasks jadvaliga yozilmaydi

    plain = await _task(db, env, "plain")
    assert plain["due_date"] == new_common and plain["is_overdue"] is False

    # null yuborilsa — umumiy deadline olib tashlanadi
    out = await task_svc.update_template(db, tmpl_id, TaskTemplateUpdate(due_date=None))
    assert out["due_date"] is None
    plain = await _task(db, env, "plain")
    assert plain["due_date"] is None and plain["due_date_source"] is None
    assert (await _task(db, env, "individual"))["due_date"] == env["individual_due"]


async def test_shablon_yaratishda(db: AsyncSession) -> None:
    from app.schemas.task import TaskTemplateCreate

    env = await _setup(db)
    d = date(2030, 1, 15)
    out = await task_svc.create_template(
        db,
        TaskTemplateCreate(
            practice_type_id=env["tmpl"].practice_type_id,
            course=4,
            semester=Semester.SPRING,
            category=TaskCategory.SPIRITUAL,
            type=TaskType.ESSAY,
            title="Yangi",
            points=5,
            due_date=d,
        ),
    )
    assert out["due_date"] == d
    listed = await task_svc.list_templates(db, practice_type_id=env["tmpl"].practice_type_id)
    assert {t["title"]: t["due_date"] for t in listed}["Yangi"] == d
