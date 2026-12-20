"""Monitoring — «Rahbarlar faolligi» (TZ «Monitoring kengaytirish» 3.2) — HAQIQIY PostgreSQL'da.

Faqat `TEST_DATABASE_URL` berilganda ishlaydi (bo'sh, migratsiyalangan TEST bazasi):

    set TEST_DATABASE_URL=postgresql+asyncpg://t:t@127.0.0.1:55437/t
    pytest tests/test_monitoring_supervisors_db.py
"""

import io
import os
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from app.api.v1.reports import XLSX_MIME
from app.core.clock import UZB_TZ
from app.models.academic import AcademicYear, Faculty, Group
from app.models.attendance import AttendanceDay
from app.models.audit_log import AuditLog
from app.models.enums import (
    AssignmentStatus,
    FinalReportStatus,
    JournalStatus,
    Semester,
    TaskStatus,
    UserRole,
)
from app.models.final_report import FinalReport
from app.models.notification import Notification
from app.models.practice_assignment import PracticeAssignment
from app.models.refresh_token import RefreshToken
from app.models.student import Student
from app.models.supervisor import Supervisor
from app.models.task import JournalEntry, LessonAnalysis, Task
from app.models.user import User
from app.services import monitoring_stats as mon
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from test_monitoring_tasks_db import _client, _ctx, _journal, _rf, _task, _user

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


def _now() -> datetime:
    return datetime.now(UZB_TZ)


async def _supervisor_of(db: AsyncSession, user: User) -> Supervisor:
    return (await db.execute(select(Supervisor).where(Supervisor.user_id == user.id))).scalar_one()


async def _extra_supervisor(
    db: AsyncSession,
    ctx: dict[str, Any],
    *,
    seen_days: int | None,
    review_days: int | None,
    pending_days: int | None,
    faculty_id: UUID | None = None,
) -> Supervisor:
    """Yangi rahbar + bitta talaba (o'sha yil/guruh/obyekt): kutayotgan ish va oxirgi tekshiruv."""
    a42: PracticeAssignment = ctx["a42"]
    sv_user = await _user(db, UserRole.SUPERVISOR)
    if seen_days is not None:
        sv_user.last_login_at = _now() - timedelta(days=seen_days)
    sup = Supervisor(user_id=sv_user.id, position="O'qituvchi", faculty_id=faculty_id)
    st_user = await _user(db, UserRole.STUDENT)
    db.add(sup)
    await db.flush()
    student = Student(user_id=st_user.id, hemis_id=uuid4().hex[:12], group_id=a42.group_id)
    db.add(student)
    await db.flush()
    a = PracticeAssignment(
        student_id=student.id,
        practice_type_id=a42.practice_type_id,
        academic_year_id=a42.academic_year_id,
        organization_id=a42.organization_id,
        supervisor_id=sup.id,
        group_id=a42.group_id,
        course=3,
        start_date=a42.start_date,
        end_date=a42.end_date,
        semester=Semester.FALL,
        required_weekdays=[1, 2, 3, 4, 5, 6, 7],
        status=AssignmentStatus.ACTIVE,
    )
    db.add(a)
    await db.flush()
    if pending_days is not None:
        await _task(db, a, TaskStatus.SUBMITTED, submitted_at=_now() - timedelta(days=pending_days))
    if review_days is not None:
        await _task(
            db,
            a,
            TaskStatus.APPROVED,
            submitted_at=_now() - timedelta(days=review_days + 1),
            graded_at=_now() - timedelta(days=review_days),
            graded_by_id=sv_user.id,
        )
    await db.commit()
    return sup


def _by_id(rows: list[dict[str, Any]], sup: Supervisor) -> dict[str, Any]:
    return next(r for r in rows if r["supervisor_id"] == sup.id)


# ─── Holat qoidasi: 7 / 14 chegaralari ────────────────────────────────────────


def test_holat_chegaralari() -> None:
    s = mon.supervisor_status
    assert (mon.ACTIVE_DAYS, mon.INACTIVE_DAYS) == (7, 14)
    # Navbat bo'sh — har doim Faol (hatto umuman kirmagan bo'lsa ham)
    assert s(pending=0, review_days=None, oldest_days=None, seen_days=None) == "active"
    # Oxirgi 7 kunda tekshirgan — Faol (uzoq sessiya: «kirish» eski bo'lsa ham)
    assert s(pending=3, review_days=7, oldest_days=30, seen_days=1) == "active"
    assert s(pending=3, review_days=3, oldest_days=30, seen_days=40) == "active"
    # 8–14 kun — Sust; 15+ — Nofaol
    assert s(pending=3, review_days=8, oldest_days=8, seen_days=1) == "slow"
    assert s(pending=3, review_days=14, oldest_days=20, seen_days=1) == "slow"
    assert s(pending=3, review_days=15, oldest_days=15, seen_days=1) == "inactive"
    # Hech tekshirmagan — ish qancha kutgani hisoblanadi
    assert s(pending=1, review_days=None, oldest_days=7, seen_days=1) == "active"
    assert s(pending=1, review_days=None, oldest_days=8, seen_days=1) == "slow"
    assert s(pending=1, review_days=None, oldest_days=15, seen_days=1) == "inactive"
    # Ish yangi kelgan — oldingi tanaffus rahbarga yozilmaydi
    assert s(pending=1, review_days=40, oldest_days=3, seen_days=2) == "active"
    # Ish bor va 14 kundan ortiq kirmagan / umuman kirmagan — Nofaol
    assert s(pending=1, review_days=None, oldest_days=1, seen_days=None) == "inactive"
    assert s(pending=1, review_days=10, oldest_days=1, seen_days=15) == "inactive"
    assert s(pending=1, review_days=10, oldest_days=10, seen_days=14) == "slow"


def test_yuklama_taqsimoti_chegaralari() -> None:
    assert [mon.load_bucket(n) for n in (0, 1, 5, 6, 10, 11, 15, 16, 20, 21, 90)] == [
        "0",
        "1_5",
        "1_5",
        "6_10",
        "6_10",
        "11_15",
        "11_15",
        "16_20",
        "16_20",
        "20_plus",
        "20_plus",
    ]


# ─── Bo'sh qamrov ─────────────────────────────────────────────────────────────


async def test_bosh_fakultet_nollar(db: AsyncSession) -> None:
    faculty = Faculty(name=f"Bo'sh {uuid4().hex[:6]}")
    today = _now().date()
    year = AcademicYear(
        name=f"Y{uuid4().hex[:6]}",
        start_date=today - timedelta(days=30),
        end_date=today + timedelta(days=30),
    )
    db.add_all([faculty, year])
    await db.commit()
    data = await mon.supervisors_overview(db, _rf(year.id, faculty_id=faculty.id))
    assert data["cards"] == {
        "supervisors": 0,
        "with_students": 0,
        "without_students": 0,
        "avg_load": None,
        "avg_review_hours": None,
        "reviewed_30d": 0,
    }
    assert data["statuses"] == {"inactive": 0, "slow": 0, "active": 0}
    assert [b["count"] for b in data["load_buckets"]] == [0] * len(mon.LOAD_BUCKETS)
    assert data["items"] == [] and data["total"] == 0


# ─── Ko'rsatkichlar ───────────────────────────────────────────────────────────


async def test_rahbar_korsatkichlari(db: AsyncSession) -> None:
    ctx = await _ctx(db)
    sv_user: User = ctx["sv_user"]
    sv = await _supervisor_of(db, sv_user)
    other = await _supervisor_of(db, ctx["other_sv_user"])
    a42, a_field, a_empty = ctx["a42"], ctx["a_field"], ctx["a_empty"]
    now = _now()
    sv_user.last_login_at = now - timedelta(days=20)
    # Sessiya yangilanishi (refresh) — «oxirgi kirish» shundan olinadi
    db.add(
        RefreshToken(
            user_id=sv_user.id,
            token_hash=uuid4().hex + uuid4().hex,
            expires_at=now + timedelta(days=7),
            last_used_at=now - timedelta(days=2),
        )
    )
    # Baholangan: 48 soatda (yuborilgan 3 kun oldin, bahosi 1 kun oldin)
    await _task(
        db,
        a_field,
        TaskStatus.APPROVED,
        submitted_at=now - timedelta(days=3),
        graded_at=now - timedelta(days=1),
        graded_by_id=sv_user.id,
    )
    # 30 kundan eski bahosi — o'rtacha vaqtga kirmaydi
    await _task(
        db,
        a_field,
        TaskStatus.APPROVED,
        submitted_at=now - timedelta(days=50),
        graded_at=now - timedelta(days=40),
        graded_by_id=sv_user.id,
    )
    db.add(_journal(a_field, JournalStatus.SUBMITTED, updated_at=now - timedelta(days=10)))
    db.add(
        FinalReport(
            assignment_id=a_empty.id,
            title="Yakuniy hisobot",
            file_attachment={"path": "x.pdf", "filename": "x.pdf"},
            status=FinalReportStatus.SUBMITTED,
            submitted_at=now - timedelta(days=4),
        )
    )
    await db.commit()

    rows = await mon._supervisor_rows(db, _rf(ctx["year"].id), ctx["today"])
    r = _by_id(rows, sv)
    assert (r["students"], r["pending"], r["pending_final_reports"]) == (3, 2, 1)
    assert (r["pending_tasks"], r["pending_journals"], r["pending_analyses"]) == (1, 1, 0)
    assert r["oldest_days"] == 10
    assert (r["review_days"], r["avg_review_hours"], r["reviewed_30d"]) == (1, 48.0, 1)
    assert r["seen_days"] == 2  # refresh parol bilan kirishdan keyin
    # Davomat: 11 majburiy kundan (boshlanishdan bugungacha) 10 tasi yashil → 91%
    assert r["attendance_percent"] == 91
    assert r["status"] == "active"
    assert r["full_name"].startswith("Rahbar")

    o = _by_id(rows, other)
    assert (o["students"], o["pending"], o["status"]) == (1, 0, "active")
    assert o["last_seen_at"] is None and o["oldest_days"] is None

    # Bekor qilingan biriktirish talabasi rahbar ko'rsatkichiga kirmaydi
    a42.status = AssignmentStatus.CANCELLED
    await db.commit()
    r = _by_id(await mon._supervisor_rows(db, _rf(ctx["year"].id), ctx["today"]), sv)
    assert (r["students"], r["pending_tasks"]) == (2, 0)


async def test_holatlar_va_jadval(db: AsyncSession) -> None:
    ctx = await _ctx(db)
    slow = await _extra_supervisor(db, ctx, seen_days=3, review_days=12, pending_days=10)
    gone = await _extra_supervisor(db, ctx, seen_days=20, review_days=None, pending_days=2)
    idle = await _extra_supervisor(db, ctx, seen_days=1, review_days=16, pending_days=16)
    fresh = await _extra_supervisor(db, ctx, seen_days=1, review_days=None, pending_days=7)
    rf = _rf(ctx["year"].id)

    rows = await mon._supervisor_rows(db, rf, ctx["today"])
    assert _by_id(rows, slow)["status"] == "slow"
    assert _by_id(rows, gone)["status"] == "inactive"
    assert _by_id(rows, idle)["status"] == "inactive"
    assert _by_id(rows, fresh)["status"] == "active"

    # Faqat shu yilning rahbarlari bo'lishi uchun — o'z rahbarlarimiz bo'yicha qidiramiz
    mine = {slow.id, gone.id, idle.id, fresh.id}
    data = await mon.supervisors_overview(db, rf, status="inactive", page_size=200)
    assert {i["supervisor_id"] for i in data["items"]} >= {gone.id, idle.id}
    assert all(i["status"] == "inactive" for i in data["items"])
    assert "_review_seconds" not in data["items"][0]

    # Saralash: kutayotgan ish bo'yicha kamayish; bo'sh qiymatlar oxirida
    by_oldest = mon.sort_supervisors(
        [r for r in rows if r["supervisor_id"] in mine], "oldest", True
    )
    assert [r["supervisor_id"] for r in by_oldest] == [idle.id, slow.id, fresh.id, gone.id]

    # Sahifalash
    page1 = await mon.supervisors_overview(db, rf, page=1, page_size=2)
    page2 = await mon.supervisors_overview(db, rf, page=2, page_size=2)
    assert len(page1["items"]) == 2 and page1["total"] == page2["total"] >= 6
    assert not {i["supervisor_id"] for i in page1["items"]} & {
        i["supervisor_id"] for i in page2["items"]
    }

    # Qidiruv: ism bo'yicha, apostrof va registr farqsiz
    sv_name = _by_id(rows, slow)["full_name"]
    found = await mon.supervisors_overview(db, rf, q=sv_name.upper(), page_size=200)
    assert slow.id in {i["supervisor_id"] for i in found["items"]}

    # Kartalar va yuklama
    cards = data["cards"]
    assert cards["supervisors"] == cards["with_students"] + cards["without_students"]
    assert sum(b["count"] for b in data["load_buckets"]) == cards["supervisors"]
    assert sum(data["statuses"].values()) == cards["supervisors"]


async def test_fakultet_tanlanganda_rahbarlar(db: AsyncSession) -> None:
    ctx = await _ctx(db)
    other = Faculty(name=f"Boshqa {uuid4().hex[:6]}")
    db.add(other)
    await db.commit()
    # Boshqa fakultet rahbari (talabasi yo'q) — faqat o'z fakulteti tanlanganda ko'rinadi
    stranger_user = await _user(db, UserRole.SUPERVISOR)
    stranger = Supervisor(user_id=stranger_user.id, position="O'qituvchi", faculty_id=other.id)
    db.add(stranger)
    await db.commit()
    sv = await _supervisor_of(db, ctx["sv_user"])

    ours = await mon._supervisor_rows(
        db, _rf(ctx["year"].id, faculty_id=ctx["faculty_id"]), ctx["today"]
    )
    ids = {r["supervisor_id"] for r in ours}
    assert sv.id in ids and stranger.id not in ids  # talabalari bizning fakultetda

    theirs = await mon._supervisor_rows(db, _rf(ctx["year"].id, faculty_id=other.id), ctx["today"])
    assert [r["supervisor_id"] for r in theirs] == [stranger.id]
    assert theirs[0]["students"] == 0 and theirs[0]["status"] == "active"


# ─── Eslatma yuborish ─────────────────────────────────────────────────────────


async def _table_counts(db: AsyncSession) -> dict[str, int]:
    out: dict[str, int] = {}
    for model in (
        Task,
        JournalEntry,
        LessonAnalysis,
        FinalReport,
        PracticeAssignment,
        Supervisor,
        User,
        Student,
        AttendanceDay,
        RefreshToken,
        Notification,
        AuditLog,
    ):
        out[model.__tablename__] = int(
            (await db.execute(select(func.count()).select_from(model))).scalar_one()
        )
    out["users_updated"] = hash((await db.execute(select(func.max(User.updated_at)))).scalar_one())
    return out


async def test_eslatma_kuniga_bir_marta_va_faqat_bildirishnoma(db: AsyncSession) -> None:
    ctx = await _ctx(db)
    sv_user: User = ctx["sv_user"]
    sv = await _supervisor_of(db, sv_user)
    other = await _supervisor_of(db, ctx["other_sv_user"])
    now = _now()
    db.add(_journal(ctx["a_field"], JournalStatus.SUBMITTED, updated_at=now - timedelta(days=9)))
    await db.commit()
    sa = await _user(db, UserRole.SUPER_ADMIN)
    url = "/api/v1/stats/monitoring/supervisors/remind"
    params = {"academic_year_id": str(ctx["year"].id)}
    missing = uuid4()

    before = await _table_counts(db)
    async with _client(db, sa) as c:
        r = await c.post(
            url,
            params=params,
            json={"supervisor_ids": [str(sv.id), str(other.id), str(missing), str(sv.id)]},
        )
    assert r.status_code == 200, r.text
    body = r.json()
    assert [(s["supervisor_id"], s["pending"], s["oldest_days"]) for s in body["sent"]] == [
        (str(sv.id), 2, 9)
    ]
    reasons = {s["supervisor_id"]: s["reason"] for s in body["skipped"]}
    assert reasons == {str(other.id): "no_pending", str(missing): "not_in_scope"}

    after = await _table_counts(db)
    changed = {k for k in before if before[k] != after[k]}
    assert changed == {"notifications", "audit_logs"}
    assert after["notifications"] - before["notifications"] == 1
    assert after["audit_logs"] - before["audit_logs"] == 1

    note = (
        await db.execute(
            select(Notification).where(
                Notification.user_id == sv_user.id,
                Notification.data["kind"].astext == mon.REMINDER_KIND,
            )
        )
    ).scalar_one()
    assert note.body == "Sizda 2 ta tekshirilmagan ish bor, eng eskisi 9 kun kutmoqda."
    assert note.title == mon.REMINDER_TITLE and note.read_at is None
    audit = (
        (
            await db.execute(
                select(AuditLog)
                .where(AuditLog.action == "supervisor_reminder")
                .order_by(AuditLog.created_at.desc())
            )
        )
        .scalars()
        .first()
    )
    assert audit is not None and audit.entity_id == sv.id and audit.actor_user_id == sa.id
    assert audit.metadata_json and audit.metadata_json["sent"] == [str(sv.id)]

    # Ikkinchi marta shu kuni — o'tkazib yuboriladi, hech narsa yozilmaydi
    async with _client(db, sa) as c:
        r2 = await c.post(url, params=params, json={"supervisor_ids": [str(sv.id)]})
    assert r2.status_code == 200
    assert r2.json() == {
        "sent": [],
        "skipped": [
            {
                "supervisor_id": str(sv.id),
                "full_name": body["sent"][0]["full_name"],
                "reason": "already_today",
            }
        ],
    }
    assert await _table_counts(db) == after


async def test_eslatma_huquqlari_va_fakultet(db: AsyncSession) -> None:
    ctx = await _ctx(db)
    sv = await _supervisor_of(db, ctx["sv_user"])
    url = "/api/v1/stats/monitoring/supervisors/remind"
    payload = {"supervisor_ids": [str(sv.id)]}
    params = {"academic_year_id": str(ctx["year"].id)}

    # «supervisors» huquqisiz admin (monitoring bor) va rahbar — 403
    for role, perms in ((UserRole.ADMIN, ["monitoring"]), (UserRole.SUPERVISOR, [])):
        user = await _user(db, role, permissions=perms)
        async with _client(db, user) as c:
            assert (await c.post(url, params=params, json=payload)).status_code == 403
    # Bo'sh ro'yxat — 422
    sa = await _user(db, UserRole.SUPER_ADMIN)
    async with _client(db, sa) as c:
        assert (await c.post(url, params=params, json={"supervisor_ids": []})).status_code == 422

    # Boshqa fakultet admini — rahbar qamrovida emas, eslatma ketmaydi
    other = Faculty(name=f"Boshqa {uuid4().hex[:6]}")
    db.add(other)
    await db.commit()
    admin = await _user(
        db, UserRole.ADMIN, faculty_id=other.id, permissions=["monitoring", "supervisors"]
    )
    async with _client(db, admin) as c:
        r = await c.post(url, params={**params, "faculty_id": str(ctx["faculty_id"])}, json=payload)
    assert r.status_code == 200
    assert r.json()["sent"] == [] and r.json()["skipped"][0]["reason"] == "not_in_scope"


# ─── HTTP: ro'yxat, ruxsat, Excel ─────────────────────────────────────────────


async def test_http_royxat_va_excel(db: AsyncSession) -> None:
    from openpyxl import load_workbook

    ctx = await _ctx(db)
    sv = await _supervisor_of(db, ctx["sv_user"])
    params = {"academic_year_id": str(ctx["year"].id)}
    url = "/api/v1/stats/monitoring/supervisors"

    no_perm = await _user(db, UserRole.ADMIN, permissions=["supervisors"])
    async with _client(db, no_perm) as c:
        assert (await c.get(url, params=params)).status_code == 403

    sa = await _user(db, UserRole.SUPER_ADMIN)
    async with _client(db, sa) as c:
        r = await c.get(url, params={**params, "sort": "pending", "dir": "desc", "page_size": 200})
        bad = await c.get(url, params={**params, "status": "nomalum"})
        x = await c.get(f"{url}/excel", params=params)
    assert r.status_code == 200, r.text
    assert bad.status_code == 422
    items = r.json()["items"]
    assert str(sv.id) in {i["supervisor_id"] for i in items}
    totals = [i["pending"] + i["pending_final_reports"] for i in items]
    assert totals == sorted(totals, reverse=True)

    assert x.status_code == 200 and x.headers["content-type"] == XLSX_MIME
    wb = load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["Holat", "Rahbarlar"]
    names = [row[1].value for row in wb["Rahbarlar"].iter_rows(min_row=1)]
    assert any(isinstance(n, str) and n.startswith("Rahbar") for n in names)


async def test_korish_hech_narsa_yozmaydi(db: AsyncSession) -> None:
    """GET so'rovi hech narsa yozmaydi (davomat yozuvlari ham yaratilmaydi)."""
    ctx = await _ctx(db)
    before = await _table_counts(db)
    await mon.supervisors_overview(db, _rf(ctx["year"].id), page_size=200)
    await mon.supervisors_excel_data(db, _rf(ctx["year"].id))
    assert await _table_counts(db) == before
    assert (await db.get(Group, ctx["a42"].group_id)) is not None


async def test_yuklama_filtri(db: AsyncSession) -> None:
    ctx = await _ctx(db)
    sv = await _supervisor_of(db, ctx["sv_user"])  # 3 talaba
    other = await _supervisor_of(db, ctx["other_sv_user"])  # 1 talaba
    rf = _rf(ctx["year"].id)
    with_students = await mon.supervisors_overview(db, rf, load="with", page_size=200)
    assert all(i["students"] > 0 for i in with_students["items"])
    assert {sv.id, other.id} <= {i["supervisor_id"] for i in with_students["items"]}
    zero = await mon.supervisors_overview(db, rf, load="0", page_size=200)
    assert all(i["students"] == 0 for i in zero["items"])
    small = await mon.supervisors_overview(db, rf, load="1_5", page_size=200)
    assert {sv.id, other.id} <= {i["supervisor_id"] for i in small["items"]}
    assert all(1 <= i["students"] <= 5 for i in small["items"])
    # Kartalar jadval filtriga bog'liq emas
    assert zero["cards"] == small["cards"]
