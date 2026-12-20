"""Monitoring — «Topshiriqlar ijrosi» (TZ «Monitoring kengaytirish» 3.1) — HAQIQIY PostgreSQL'da.

Faqat `TEST_DATABASE_URL` berilganda ishlaydi (bo'sh, migratsiyalangan TEST bazasi):

    set TEST_DATABASE_URL=postgresql+asyncpg://t:t@127.0.0.1:55437/t
    pytest tests/test_monitoring_tasks_db.py
"""

import io
import os
from collections import Counter
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from app.api.deps import get_current_user
from app.api.v1 import stats as stats_api
from app.api.v1.reports import XLSX_MIME
from app.core.clock import UZB_TZ, today_uzb
from app.db.session import get_db
from app.models.academic import AcademicYear, Direction, Faculty, Group
from app.models.enums import (
    AssignmentStatus,
    JournalStatus,
    Semester,
    TaskCategory,
    TaskStatus,
    TaskType,
    UserRole,
)
from app.models.practice_assignment import PracticeAssignment
from app.models.student import Student
from app.models.task import JournalEntry, LessonAnalysis, Task, TaskTemplate
from app.models.user import User
from app.services import monitoring_stats as mon
from app.services import stats as overview
from app.services.excel_reports import ResolvedFilters
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL berilmagan")

_order = iter(range(1000, 1_000_000))


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    assert URL
    engine = create_async_engine(URL)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        yield session
    await engine.dispose()


async def _ctx(db: AsyncSession) -> dict[str, Any]:
    """`_setup`: bitta yil/fakultet, 4 faol biriktirish, 7 ta topshiriq (6 qabul, 1 tekshiruvda)."""
    from test_baholash_qaydnomasi_db import _setup

    ctx = await _setup(db)
    ctx["faculty_id"] = (
        await db.execute(
            select(Direction.faculty_id)
            .join(Group, Group.direction_id == Direction.id)
            .where(Group.id == ctx["a42"].group_id)
        )
    ).scalar_one()
    return ctx


def _rf(year_id: UUID, **kw: Any) -> ResolvedFilters:
    return ResolvedFilters(
        year_id=year_id,
        semester=kw.get("semester"),
        faculty_id=kw.get("faculty_id"),
        course=None,
        practice_type_id=kw.get("practice_type_id"),
        summary="",
    )


async def _template(db: AsyncSession, a: PracticeAssignment) -> TaskTemplate:
    tpl = TaskTemplate(
        practice_type_id=a.practice_type_id,
        course=3,
        semester=Semester.FALL,
        category=TaskCategory.ACADEMIC,
        type=TaskType.ESSAY,
        title=f"Shablon {uuid4().hex[:8]}",
        points=10,
        display_order=next(_order),
    )
    db.add(tpl)
    await db.flush()
    return tpl


async def _task(
    db: AsyncSession,
    a: PracticeAssignment,
    status: TaskStatus,
    *,
    tpl: TaskTemplate | None = None,
    **kw: Any,
) -> Task:
    tpl = tpl or await _template(db, a)
    task = Task(assignment_id=a.id, template_id=tpl.id, status=status, **kw)
    db.add(task)
    await db.flush()
    return task


def _journal(a: PracticeAssignment, status: JournalStatus, **kw: Any) -> JournalEntry:
    return JournalEntry(assignment_id=a.id, date=datetime.now(UZB_TZ), status=status, **kw)


def _analysis(a: PracticeAssignment, status: JournalStatus, **kw: Any) -> LessonAnalysis:
    return LessonAnalysis(
        assignment_id=a.id,
        date=datetime.now(UZB_TZ),
        subject="Biologiya",
        teacher_name="O'qituvchi",
        quarter=2,
        status=status,
        **kw,
    )


async def _user(db: AsyncSession, role: UserRole, **kw: Any) -> User:
    from test_baholash_qaydnomasi_db import _user as make_user

    user = make_user(role)
    for k, v in kw.items():
        setattr(user, k, v)
    db.add(user)
    await db.commit()
    return user


def _client(db: AsyncSession, user: User) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(stats_api.router, prefix="/api/v1")

    async def override_db() -> AsyncIterator[AsyncSession]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: user
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _counts(data: dict[str, Any]) -> dict[str, int]:
    return {k: v["count"] for k, v in data["cards"].items()}


# ─── Bo'sh qamrov ─────────────────────────────────────────────────────────────


async def test_bosh_qamrov_hammasi_nol(db: AsyncSession) -> None:
    today = today_uzb()
    year = AcademicYear(
        name=f"Bo'sh {uuid4().hex[:6]}",
        start_date=today - timedelta(days=30),
        end_date=today + timedelta(days=30),
    )
    db.add(year)
    await db.commit()

    data = await mon.tasks_overview(db, _rf(year.id))
    assert set(_counts(data).values()) == {0}
    assert all(c["percent"] is None for c in data["cards"].values())
    assert data["other_pending"] == {"journals": 0, "analyses": 0}
    assert [f["count"] for f in data["funnel"]] == [0, 0, 0, 0]
    assert all(f["loss"] is None and f["percent"] is None for f in data["funnel"])
    assert [b["total"] for b in data["queue_age"]] == [0, 0, 0, 0]
    assert len(data["weekly"]) == mon.WEEKS
    assert all(w["submitted"] == 0 and w["reviewed"] == 0 for w in data["weekly"])
    assert data["weekly"][-1]["week_start"] == mon.week_start(today)
    assert data["templates"]["total"] == 0 and data["templates"]["lowest"] == []
    assert data["faculties"] == []


# ─── Kartalar, voronka, fakultetlar ───────────────────────────────────────────


async def test_kartalar_voronka_va_fakultetlar(db: AsyncSession) -> None:
    ctx = await _ctx(db)
    today = ctx["today"]
    a42, a_field, a_empty = ctx["a42"], ctx["a_field"], ctx["a_empty"]
    not_started = TaskStatus.NOT_STARTED
    await _task(db, a_field, not_started, due_date=today - timedelta(days=1))  # muddati o'tgan
    await _task(db, a_field, not_started, due_date=today)  # bugun — hali o'tmagan
    await _task(db, a_empty, not_started)  # muddatsiz
    await _task(db, a_empty, TaskStatus.REJECTED)
    db.add_all(
        [
            _journal(a42, JournalStatus.SUBMITTED),
            _journal(a42, JournalStatus.APPROVED),
            _journal(a_field, JournalStatus.DRAFT),
            _analysis(a_field, JournalStatus.SUBMITTED),
            _analysis(a42, JournalStatus.REJECTED),
        ]
    )
    await db.commit()

    data = await mon.tasks_overview(db, _rf(ctx["year"].id))
    assert _counts(data) == {
        "given": 11,
        "not_started": 3,
        "submitted": 1,
        "approved": 6,
        "rejected": 1,
        "overdue": 1,
    }
    cards = data["cards"]
    assert cards["given"]["percent"] == 100.0
    assert cards["approved"]["percent"] == 54.5
    assert cards["overdue"]["percent"] == 9.1
    assert cards["not_started"]["percent"] == 27.3
    # «Tekshiruvda» — faqat topshiriqlar; kundalik va tahlillar alohida
    assert data["other_pending"] == {"journals": 1, "analyses": 1}

    funnel = {f["key"]: f for f in data["funnel"]}
    assert [f["key"] for f in data["funnel"]] == ["given", "submitted", "reviewed", "accepted"]
    assert (funnel["given"]["count"], funnel["given"]["loss"]) == (11, None)
    assert (funnel["submitted"]["count"], funnel["submitted"]["loss"]) == (8, 27.3)
    assert (funnel["reviewed"]["count"], funnel["reviewed"]["loss"]) == (7, 12.5)
    assert (funnel["accepted"]["count"], funnel["accepted"]["loss"]) == (6, 14.3)
    assert funnel["submitted"]["percent"] == 72.7

    assert data["faculties"] == [
        {
            "faculty_id": ctx["faculty_id"],
            "faculty_name": data["faculties"][0]["faculty_name"],
            "given": 11,
            "submitted_percent": 72.7,
            "approved_percent": 54.5,
            "in_review": 1,
            "overdue": 1,
        }
    ]
    assert data["faculties"][0]["faculty_name"].startswith("Fakultet ")


async def test_bekor_qilingan_arxivlangan_va_qoralama_kirmaydi(db: AsyncSession) -> None:
    ctx = await _ctx(db)
    a42: PracticeAssignment = ctx["a42"]
    group = await db.get(Group, a42.group_id)
    assert group is not None
    extra: list[PracticeAssignment] = []
    for status, archived in (
        (AssignmentStatus.CANCELLED, False),
        (AssignmentStatus.ACTIVE, True),
        (AssignmentStatus.DRAFT, False),
    ):
        user = await _user(db, UserRole.STUDENT)
        student = Student(user_id=user.id, hemis_id=uuid4().hex[:12], group_id=group.id)
        db.add(student)
        await db.flush()
        a = PracticeAssignment(
            student_id=student.id,
            practice_type_id=a42.practice_type_id,
            academic_year_id=a42.academic_year_id,
            organization_id=a42.organization_id,
            supervisor_id=a42.supervisor_id,
            group_id=group.id,
            course=3,
            start_date=a42.start_date,
            end_date=a42.end_date,
            semester=Semester.FALL,
            required_weekdays=[1, 2, 3, 4, 5],
            status=status,
            is_archived=archived,
        )
        db.add(a)
        await db.flush()
        extra.append(a)
        await _task(db, a, TaskStatus.SUBMITTED, submitted_at=datetime.now(UZB_TZ))
        await _task(db, a, TaskStatus.NOT_STARTED, due_date=ctx["today"] - timedelta(days=3))
        db.add_all([_journal(a, JournalStatus.SUBMITTED), _analysis(a, JournalStatus.SUBMITTED)])
    await db.commit()

    data = await mon.tasks_overview(db, _rf(ctx["year"].id))
    assert _counts(data) == {
        "given": 7,
        "not_started": 0,
        "submitted": 1,
        "approved": 6,
        "rejected": 0,
        "overdue": 0,
    }
    assert data["other_pending"] == {"journals": 0, "analyses": 0}
    assert sum(b["total"] for b in data["queue_age"]) == 1


async def test_filtrlar_semestr_tur_va_fakultet(db: AsyncSession) -> None:
    ctx = await _ctx(db)
    year_id = ctx["year"].id
    # `_setup` biriktirishlari — kuzgi semestr
    assert _counts(await mon.tasks_overview(db, _rf(year_id, semester=Semester.FALL)))["given"] == 7
    assert (
        _counts(await mon.tasks_overview(db, _rf(year_id, semester=Semester.SPRING)))["given"] == 0
    )
    # Amaliyot turi: «4+2» — a42 (5 ta) + a_other (1 ta)
    by_type = await mon.tasks_overview(
        db, _rf(year_id, practice_type_id=ctx["a42"].practice_type_id)
    )
    assert _counts(by_type)["given"] == 6
    # Boshqa fakultet — bo'sh
    other = Faculty(name=f"Boshqa {uuid4().hex[:6]}")
    db.add(other)
    await db.commit()
    assert _counts(await mon.tasks_overview(db, _rf(year_id, faculty_id=other.id)))["given"] == 0
    assert (
        _counts(await mon.tasks_overview(db, _rf(year_id, faculty_id=ctx["faculty_id"])))["given"]
        == 7
    )


# ─── Navbat yoshi va haftalik dinamika ────────────────────────────────────────


async def test_navbat_yoshi_va_haftalik_dinamika(db: AsyncSession) -> None:
    ctx = await _ctx(db)
    a_field, a_empty = ctx["a_field"], ctx["a_empty"]
    now = datetime.now(UZB_TZ)
    submitted_times = [now - timedelta(days=d) for d in (5, 10, 20)]
    for ts in submitted_times:
        await _task(db, a_field, TaskStatus.SUBMITTED, submitted_at=ts)
    # Tekshirilgan: topshirilgani 2 kun oldin, bahosi bugun
    graded = now
    await _task(
        db, a_empty, TaskStatus.APPROVED, submitted_at=now - timedelta(days=2), graded_at=graded
    )
    # 12 haftadan eski — dinamikaga kirmaydi
    await _task(
        db,
        a_empty,
        TaskStatus.APPROVED,
        submitted_at=now - timedelta(days=100),
        graded_at=now - timedelta(days=95),
    )
    db.add(_journal(ctx["a42"], JournalStatus.SUBMITTED, updated_at=now - timedelta(days=16)))
    db.add(_analysis(ctx["a42"], JournalStatus.SUBMITTED, updated_at=now - timedelta(days=4)))
    await db.commit()

    data = await mon.tasks_overview(db, _rf(ctx["year"].id))
    queue = {b["key"]: b for b in data["queue_age"]}
    assert [b["key"] for b in data["queue_age"]] == ["0_3", "4_7", "8_14", "15_plus"]
    # `_setup` dagi tekshiruvdagi topshiriq (`submitted_at` bo'sh → `updated_at` = bugun)
    assert (queue["0_3"]["tasks"], queue["0_3"]["total"]) == (1, 1)
    assert (queue["4_7"]["tasks"], queue["4_7"]["analyses"], queue["4_7"]["total"]) == (1, 1, 2)
    assert (queue["8_14"]["tasks"], queue["8_14"]["total"]) == (1, 1)
    assert (queue["15_plus"]["tasks"], queue["15_plus"]["journals"]) == (1, 1)
    assert (queue["15_plus"]["min_days"], queue["15_plus"]["max_days"]) == (15, None)

    weekly = {w["week_start"]: w for w in data["weekly"]}
    first = mon.week_start(ctx["today"]) - timedelta(weeks=mon.WEEKS - 1)
    expected_sub = Counter(
        mon.week_start(ts.date())
        for ts in [*submitted_times, now - timedelta(days=2)]
        if mon.week_start(ts.date()) >= first
    )
    assert {w: v["submitted"] for w, v in weekly.items() if v["submitted"]} == dict(expected_sub)
    assert {w: v["reviewed"] for w, v in weekly.items() if v["reviewed"]} == {
        mon.week_start(graded.date()): 1
    }
    assert sorted(weekly) == list(weekly) and len(weekly) == mon.WEEKS


def test_bucket_chegaralari() -> None:
    assert [mon.bucket_of(d) for d in (0, 3, 4, 7, 8, 14, 15, 400)] == [
        "0_3",
        "0_3",
        "4_7",
        "4_7",
        "8_14",
        "8_14",
        "15_plus",
        "15_plus",
    ]
    assert mon.bucket_of(-1) == "0_3"


# ─── Sillabus topshiriqlari reytingi ──────────────────────────────────────────


async def test_shablonlar_reytingi(db: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = await _ctx(db)
    a42, a_field, a_empty = ctx["a42"], ctx["a_field"], ctx["a_empty"]
    low = await _template(db, a42)
    rej = await _template(db, a42)
    await _task(db, a42, TaskStatus.NOT_STARTED, tpl=low)
    await _task(db, a_field, TaskStatus.NOT_STARTED, tpl=low)
    await _task(db, a_empty, TaskStatus.SUBMITTED, tpl=low)
    await _task(db, a42, TaskStatus.REJECTED, tpl=rej)
    await _task(db, a_field, TaskStatus.APPROVED, tpl=rej)
    await db.commit()

    # Standart chegara (5 ta) — kichik namunalar reytingga kirmaydi
    data = await mon.tasks_overview(db, _rf(ctx["year"].id))
    assert data["templates"] == {"total": 0, "min_tasks": mon.MIN_TEMPLATE_TASKS, "lowest": []}

    monkeypatch.setattr(mon, "MIN_TEMPLATE_TASKS", 2)
    tpl = (await mon.tasks_overview(db, _rf(ctx["year"].id)))["templates"]
    assert (tpl["total"], tpl["min_tasks"]) == (2, 2)
    first, second = tpl["lowest"]
    assert first["template_id"] == low.id and second["template_id"] == rej.id
    assert (first["given"], first["submitted"], first["submitted_percent"]) == (3, 1, 33.3)
    assert first["rejected_percent"] == 0.0
    assert (second["given"], second["submitted_percent"], second["rejected_percent"]) == (
        2,
        100.0,
        50.0,
    )


# ─── HTTP: ruxsat, fakultet doirasi, Excel ────────────────────────────────────


async def test_fakultet_admini_boshqa_fakultetni_ko_rmaydi(db: AsyncSession) -> None:
    ctx = await _ctx(db)
    other = Faculty(name=f"Boshqa {uuid4().hex[:6]}")
    db.add(other)
    await db.commit()
    year_id = ctx["year"].id
    url = "/api/v1/stats/monitoring/tasks"
    perms = ["monitoring"]

    # Boshqa fakultet admini bizning fakultetni so'rasa ham — o'z fakulteti (bo'sh)
    admin_other = await _user(db, UserRole.ADMIN, faculty_id=other.id, permissions=perms)
    async with _client(db, admin_other) as c:
        r = await c.get(
            url, params={"academic_year_id": str(year_id), "faculty_id": str(ctx["faculty_id"])}
        )
    assert r.status_code == 200, r.text
    assert r.json()["cards"]["given"]["count"] == 0 and r.json()["faculties"] == []

    # O'z fakulteti admini boshqasini so'rasa ham — o'zinikini ko'radi
    admin_own = await _user(db, UserRole.ADMIN, faculty_id=ctx["faculty_id"], permissions=perms)
    async with _client(db, admin_own) as c:
        r = await c.get(url, params={"academic_year_id": str(year_id), "faculty_id": str(other.id)})
    assert r.status_code == 200 and r.json()["cards"]["given"]["count"] == 7

    # Super admin — tanlagan fakulteti
    sa = await _user(db, UserRole.SUPER_ADMIN)
    async with _client(db, sa) as c:
        r_all = await c.get(url, params={"academic_year_id": str(year_id)})
        r_other = await c.get(
            url, params={"academic_year_id": str(year_id), "faculty_id": str(other.id)}
        )
    assert r_all.json()["cards"]["given"]["count"] == 7
    assert r_other.json()["cards"]["given"]["count"] == 0


async def test_monitoring_huquqisiz_403(db: AsyncSession) -> None:
    url = "/api/v1/stats/monitoring/tasks"
    for role, perms in (
        (UserRole.ADMIN, ["students"]),
        (UserRole.SUPERVISOR, []),
        (UserRole.STUDENT, []),
    ):
        user = await _user(db, role, permissions=perms)
        async with _client(db, user) as c:
            assert (await c.get(url)).status_code == 403
            assert (await c.get(f"{url}/excel")).status_code == 403


async def test_excel_uch_varaq(db: AsyncSession) -> None:
    from openpyxl import load_workbook

    ctx = await _ctx(db)
    sa = await _user(db, UserRole.SUPER_ADMIN)
    async with _client(db, sa) as c:
        r = await c.get(
            "/api/v1/stats/monitoring/tasks/excel",
            params={"academic_year_id": str(ctx["year"].id)},
        )
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == XLSX_MIME
    assert "Topshiriqlar_ijrosi" in r.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Holat", "Fakultetlar", "Topshiriqlar reytingi"]
    values = [[c.value for c in row] for row in wb["Holat"].iter_rows()]
    # 1-ustun — «T/R», keyin ko'rsatkich, soni, foiz
    given_row = next(row for row in values if len(row) > 2 and row[1] == "Berilgan")
    assert given_row[2] == 7
    assert any(len(row) > 2 and row[1] == "Kundalik — tekshiruvda" for row in values)


# ─── Bosh sahifa javobi o'zgarmagan ───────────────────────────────────────────


async def test_admin_overview_javobi_ozgarmagan(db: AsyncSession) -> None:
    data = await overview.admin_overview(db)
    assert set(data) == {
        "students",
        "assignments",
        "practice_types",
        "contracts",
        "organizations",
        "supervisors",
        "attendance_30d",
        "tasks",
        "pending_reviews",
        "capacity_alerts",
    }
    assert set(data["pending_reviews"]) == {"tasks", "journals", "analyses", "total"}
    assert set(data["tasks"]) == {"total", "by_status"}
    assert set(data["attendance_30d"]) == {"total", "green", "red", "pending", "green_percent"}


# ─── Karta ortidagi ro'yxat ───────────────────────────────────────────────────


async def test_karta_ortidagi_royxat(db: AsyncSession) -> None:
    ctx = await _ctx(db)
    today = ctx["today"]
    a_field = ctx["a_field"]
    overdue = await _task(db, a_field, TaskStatus.NOT_STARTED, due_date=today - timedelta(days=2))
    await _task(db, a_field, TaskStatus.NOT_STARTED, due_date=today + timedelta(days=2))
    await db.commit()
    rf = _rf(ctx["year"].id)

    data = await mon.tasks_overview(db, rf)
    card_keys: tuple[mon.TaskItemKey, ...] = (
        "given",
        "not_started",
        "submitted",
        "approved",
        "rejected",
        "overdue",
    )
    for key in card_keys:
        listed = await mon.task_items(db, rf, key=key, page_size=100)
        assert listed["total"] == data["cards"][key]["count"], key
        assert len(listed["items"]) == listed["total"]
    stage_keys: dict[str, mon.TaskItemKey] = {
        "submitted": "submitted_any",
        "reviewed": "reviewed",
        "accepted": "approved",
    }
    for stage in data["funnel"][1:]:
        listed = await mon.task_items(db, rf, key=stage_keys[stage["key"]])
        assert listed["total"] == stage["count"]

    od = await mon.task_items(db, rf, key="overdue")
    (item,) = od["items"]
    assert item["task_id"] == overdue.id and item["overdue"] is True
    assert item["student_full_name"].startswith("Talaba1") and item["group_name"].startswith("G")
    assert item["supervisor_full_name"] and item["faculty_name"].startswith("Fakultet ")

    # Sahifalash: 9 ta → 4 + 4 + 1, takrorlanmaydi
    pages = [await mon.task_items(db, rf, key="given", page=p, page_size=4) for p in (1, 2, 3)]
    ids = [i["task_id"] for p in pages for i in p["items"]]
    assert [len(p["items"]) for p in pages] == [4, 4, 1] and len(set(ids)) == 9

    # Shablon bo'yicha
    by_tpl = await mon.task_items(db, rf, key="given", template_id=overdue.template_id)
    assert [i["task_id"] for i in by_tpl["items"]] == [overdue.id]

    # HTTP: `status` parametri; fakultet admini boshqa fakultetni ko'rmaydi
    other = Faculty(name=f"Boshqa {uuid4().hex[:6]}")
    db.add(other)
    await db.commit()
    url = "/api/v1/stats/monitoring/tasks/items"
    params = {"academic_year_id": str(ctx["year"].id), "status": "overdue"}
    sa = await _user(db, UserRole.SUPER_ADMIN)
    async with _client(db, sa) as c:
        r = await c.get(url, params=params)
        bad = await c.get(url, params={**params, "status": "nomalum"})
    assert r.status_code == 200 and r.json()["total"] == 1
    assert bad.status_code == 422
    admin = await _user(db, UserRole.ADMIN, faculty_id=other.id, permissions=["monitoring"])
    async with _client(db, admin) as c:
        r = await c.get(url, params={**params, "faculty_id": str(ctx["faculty_id"])})
    assert r.status_code == 200 and r.json()["total"] == 0


async def test_baholanmagan_ishlar_monitoring_qamrovi_bilan_bir_xil(db: AsyncSession) -> None:
    """`scope=active_completed` — monitoring kartasi bosilganda ochiladigan ro'yxat bilan teng."""
    from app.services import pending_reviews

    ctx = await _ctx(db)
    year_id = ctx["year"].id
    now = datetime.now(UZB_TZ)
    # Yakunlangan biriktirishdagi ish — monitoringda bor, standart («faol») ro'yxatda yo'q
    a_field: PracticeAssignment = ctx["a_field"]
    a_field.status = AssignmentStatus.COMPLETED
    await _task(db, a_field, TaskStatus.SUBMITTED, submitted_at=now - timedelta(days=9))
    db.add(_journal(a_field, JournalStatus.SUBMITTED, updated_at=now - timedelta(days=20)))
    await db.commit()

    data = await mon.tasks_overview(db, _rf(year_id))
    expected = {
        "tasks": data["cards"]["submitted"]["count"],
        "journals": data["other_pending"]["journals"],
        "analyses": data["other_pending"]["analyses"],
    }
    assert expected == {"tasks": 2, "journals": 1, "analyses": 0}
    for kind, count in expected.items():
        _, total = await pending_reviews.list_pending(
            db,
            kind=kind,  # type: ignore[arg-type]
            offset=0,
            limit=50,
            academic_year_id=year_id,
            scope="active_completed",
        )
        assert total == count, kind
    _, active_only = await pending_reviews.list_pending(
        db, kind="tasks", offset=0, limit=50, academic_year_id=year_id
    )
    assert active_only == 1  # standart qamrov o'zgarmagan

    # Navbat yoshi oralig'i (8–14 kun) — sana filtri bilan bir xil son
    bucket = next(b for b in data["queue_age"] if b["key"] == "8_14")
    today = ctx["today"]
    _, in_range = await pending_reviews.list_pending(
        db,
        kind="tasks",
        offset=0,
        limit=50,
        academic_year_id=year_id,
        scope="active_completed",
        submitted_from=today - timedelta(days=14),
        submitted_to=today - timedelta(days=8),
    )
    assert in_range == bucket["tasks"] == 1
