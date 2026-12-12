"""Soxta GPS kuzatuvi va "Shubhali davomatlar" — HAQIQIY PostgreSQL'da (2026-12-11).

Faqat `TEST_DATABASE_URL` berilganda ishlaydi (bo'sh, migratsiyalangan TEST bazasi):

    set TEST_DATABASE_URL=postgresql+asyncpg://t:t@127.0.0.1:55433/t
    pytest tests/test_geo_risk_db.py
"""

import os
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from app.api.v1.attendance import suspicious_days
from app.models.academic import AcademicYear, Direction, Faculty, Group
from app.models.attendance import AttendanceDay, AttendanceEvent
from app.models.enums import (
    AssignmentStatus,
    AttendanceDayStatus,
    AttendanceEventKind,
    ObjectKind,
    OrganizationKind,
    Semester,
    UserRole,
)
from app.models.organization import Organization
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.student import Student
from app.models.supervisor import Supervisor
from app.models.user import User
from app.schemas.attendance import AttendanceDayDetail, AttendanceRejectRequest, CheckInRequest
from app.services import attendance as attendance_svc
from app.services import attendance_suspicious as suspicious_svc
from app.services import geo_risk
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL berilmagan")

ORG_LAT, ORG_LNG = Decimal("41.469000"), Decimal("69.582000")
UA_ANDROID = (
    "Mozilla/5.0 (Linux; Android 14; SM-A546E) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0.0.0 Mobile Safari/537.36"
)
IN, OUT = AttendanceEventKind.CHECK_IN, AttendanceEventKind.CHECK_OUT


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    assert URL
    engine = create_async_engine(URL)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        yield session
    await engine.dispose()


def _user(role: UserRole, faculty_id: UUID | None = None) -> User:
    return User(
        username=f"r{uuid4().hex[:12]}",
        password_hash="x",
        role=role,
        first_name="Geo",
        last_name="Risk",
        is_active=True,
        faculty_id=faculty_id,
    )


async def _setup(db: AsyncSession) -> dict[str, Any]:
    tag = uuid4().hex[:6]
    today = attendance_svc.today_uzb()
    year = AcademicYear(
        name=f"R{tag}", start_date=today - timedelta(days=90), end_date=today + timedelta(days=90)
    )
    faculty, other_faculty = Faculty(name=f"Fakultet {tag}"), Faculty(name=f"Boshqa {tag}")
    org = Organization(
        name=f"Maktab {tag}",
        kind=OrganizationKind.SCHOOL,
        director_full_name="Direktor",
        region="Toshkent",
        address_line="Chirchiq",
        phone="+998901234567",
        geo_lat=ORG_LAT,
        geo_lng=ORG_LNG,
        geo_radius_m=120,
    )
    pt = PracticeType(
        code=f"R{tag}",
        name=f"Pedagogik {tag}",
        object_kind=ObjectKind.ANY,
        min_weeks=1,
        max_weeks=10,
    )
    db.add_all([year, faculty, other_faculty, org, pt])
    await db.flush()
    direction = Direction(faculty_id=faculty.id, code=tag[:8], name=f"Yo'nalish {tag}")
    db.add(direction)
    await db.flush()
    group = Group(direction_id=direction.id, academic_year_id=year.id, name=tag, course=3)
    st_user, sv_user = _user(UserRole.STUDENT), _user(UserRole.SUPERVISOR)
    super_admin = _user(UserRole.SUPER_ADMIN)
    admin_same = _user(UserRole.ADMIN, faculty.id)
    admin_other = _user(UserRole.ADMIN, other_faculty.id)
    db.add_all([group, st_user, sv_user, super_admin, admin_same, admin_other])
    await db.flush()
    hemis = uuid4().hex[:12]
    student = Student(user_id=st_user.id, hemis_id=hemis, group_id=group.id)
    supervisor = Supervisor(user_id=sv_user.id, position="O'qituvchi")
    db.add_all([student, supervisor])
    await db.flush()
    assignment = PracticeAssignment(
        student_id=student.id,
        practice_type_id=pt.id,
        academic_year_id=year.id,
        organization_id=org.id,
        supervisor_id=supervisor.id,
        start_date=today - timedelta(days=10),
        end_date=today + timedelta(days=30),
        semester=Semester.FALL,
        required_weekdays=[1, 2, 3, 4, 5, 6, 7],
        status=AssignmentStatus.ACTIVE,
    )
    db.add(assignment)
    await db.commit()
    return {
        "today": today,
        "hemis": hemis,
        "faculty": faculty,
        "student": st_user,
        "assignment": assignment,
        "super_admin": super_admin,
        "admin_same": admin_same,
        "admin_other": admin_other,
    }


Point = tuple[AttendanceEventKind, int, int, str, str, float, float]


async def _day(
    db: AsyncSession,
    assignment: PracticeAssignment,
    day: date,
    events: list[Point],
    status: AttendanceDayStatus = AttendanceDayStatus.GREEN,
) -> AttendanceDay:
    """events: (tur, soat, daqiqa, lat, lng, aniqlik_m, markazdan_masofa_m)."""
    attendance_day = AttendanceDay(assignment_id=assignment.id, date=day, status=status)
    db.add(attendance_day)
    await db.flush()
    for kind, hour, minute, lat, lng, acc, dist in events:
        db.add(
            AttendanceEvent(
                attendance_day_id=attendance_day.id,
                assignment_id=assignment.id,
                kind=kind,
                event_at=datetime.combine(day, time(hour, minute), tzinfo=UTC),
                lat=Decimal(lat),
                lng=Decimal(lng),
                accuracy_m=acc,
                distance_m=dist,
                is_within_fence=True,
            )
        )
    await db.commit()
    return attendance_day


async def _list(db: AsyncSession, ctx: dict[str, Any], **kw: Any) -> Any:
    kw.setdefault("state", "all")
    return await suspicious_svc.list_suspicious(db, 0, 50, search=ctx["hemis"], **kw)


async def test_checkin_seriya_belgisi_saqlanadi_talabaga_qaytmaydi(db: AsyncSession) -> None:
    ctx = await _setup(db)
    assignment = ctx["assignment"]
    t0 = 1_765_430_000_000.0
    # Fake GPS: 6 ta o'lchov aynan bir nuqtada (markazdan ~28 m), aniqlik doim 5 m
    samples = [{"lat": 41.46925, "lng": 69.582, "acc": 5.0, "t": t0 + i * 1000} for i in range(6)]
    payload = CheckInRequest(
        lat=41.46925,
        lng=69.582,
        accuracy_m=5.0,
        device_id="dev-risk-1",
        geo_samples=samples,
        client_time=t0 + 6500,
    )
    result = await attendance_svc.student_check_in(
        db, assignment.id, ctx["student"].id, payload, cookie=None, user_agent=UA_ANDROID
    )
    # Kuzatish rejimi: davomat odatdagidek qabul qilinadi
    detail = AttendanceDayDetail.model_validate(result)
    assert detail.status == AttendanceDayStatus.PENDING
    event_json = detail.model_dump()["events"][0]
    assert "risk_flags" not in event_json and "geo_meta" not in event_json

    event = (
        await db.execute(
            select(AttendanceEvent).where(AttendanceEvent.assignment_id == assignment.id)
        )
    ).scalar_one()
    assert event.risk_flags == [geo_risk.FLAG_FROZEN]
    assert event.geo_meta is not None and event.geo_meta["n"] == 6
    assert event.geo_meta["age_s"] == 1.5

    items, total, summary = await _list(db, ctx)
    assert total == 1 and summary["by_flag"][geo_risk.FLAG_FROZEN] == 1
    (item,) = items
    assert item["date"] == ctx["today"]
    assert item["flags"] == [geo_risk.FLAG_FROZEN]
    assert item["events"][0]["geo_meta"]["n"] == 6
    assert item["organization_geo_radius_m"] == 120


async def test_eski_kunlar_takror_markaz_va_nol_aniqlik(db: AsyncSession) -> None:
    ctx = await _setup(db)
    a, today = ctx["assignment"], ctx["today"]
    honest_out = (OUT, 13, 0, "41.4691207", "69.5823311", 14.2, 25.0)
    day1 = await _day(
        db,
        a,
        today - timedelta(days=3),
        [(IN, 8, 0, "41.4693101", "69.5821207", 6.5, 35.0), honest_out],
    )
    # Ertasi kuni aynan o'sha nuqta (≈1 sm) — haqiqiy GPS bunday bermaydi
    day2 = await _day(
        db, a, today - timedelta(days=2), [(IN, 8, 5, "41.4693101", "69.5821207", 6.5, 35.0)]
    )
    # Xarita belgisining aynan ustida + aniqlik 0 m
    day3 = await _day(
        db,
        a,
        today - timedelta(days=1),
        [
            (IN, 8, 1, "41.4690041", "69.5820032", 3.0, 0.6),
            (OUT, 13, 2, "41.4692718", "69.5819406", 0.0, 31.0),
        ],
    )
    # Halol kun: turli nuqtalar, oddiy aniqlik
    await _day(
        db,
        a,
        today - timedelta(days=4),
        [
            (IN, 8, 3, "41.4692277", "69.5822961", 12.0, 27.0),
            (OUT, 13, 4, "41.4689133", "69.5818420", 9.0, 19.0),
        ],
    )
    # Bir bosishda ikki marta yuborilgan so'rov (1 daqiqa farq) — takror hisoblanmaydi
    await _day(
        db,
        a,
        today - timedelta(days=5),
        [
            (IN, 8, 0, "41.4691555", "69.5822777", 10.0, 22.0),
            (IN, 8, 1, "41.4691555", "69.5822777", 10.0, 22.0),
        ],
    )

    items, total, summary = await _list(db, ctx, sort="recent")
    assert total == 3
    assert [i["id"] for i in items] == [day3.id, day2.id, day1.id]
    flags = {i["id"]: i["flags"] for i in items}
    assert flags[day1.id] == [geo_risk.FLAG_REPEATED]
    assert flags[day2.id] == [geo_risk.FLAG_REPEATED]
    assert flags[day3.id] == [geo_risk.FLAG_ZERO_ACC, geo_risk.FLAG_AT_CENTER]
    assert summary == {
        "days": 3,
        "students": 1,
        "by_flag": {
            geo_risk.FLAG_REPEATED: 2,
            geo_risk.FLAG_FROZEN: 0,
            geo_risk.FLAG_ZERO_ACC: 1,
            geo_risk.FLAG_AT_CENTER: 1,
            geo_risk.FLAG_CONST_ACC: 0,
        },
    }
    assert all(i["student_flagged_days"] == 3 for i in items)

    day1_events = next(i for i in items if i["id"] == day1.id)["events"]
    assert [(e["kind"], e["flags"], e["repeat_count"]) for e in day1_events] == [
        (IN, [geo_risk.FLAG_REPEATED], 1),
        (OUT, [], 0),
    ]

    only_center, total_center, summary_center = await _list(db, ctx, flag=geo_risk.FLAG_AT_CENTER)
    assert [i["id"] for i in only_center] == [day3.id] and total_center == 1
    # Belgilar bo'yicha sanoq belgi filtriga bog'liq emas (boshqa belgiga o'tish uchun)
    assert summary_center == summary

    outside_range, total_outside, _ = await _list(
        db, ctx, date_from=today - timedelta(days=2), date_to=today - timedelta(days=2)
    )
    # Oraliqda faqat 2-kun, lekin takror oraliqdan tashqaridagi 1-kun bilan ham topiladi
    assert [i["id"] for i in outside_range] == [day2.id] and total_outside == 1


async def test_holat_filtri_shubhasiz_va_qizil(db: AsyncSession) -> None:
    ctx = await _setup(db)
    a, today = ctx["assignment"], ctx["today"]
    point = ("41.4693999", "69.5821999", 5.0, 44.0)
    day1 = await _day(db, a, today - timedelta(days=2), [(IN, 8, 0, *point)])
    day2 = await _day(db, a, today - timedelta(days=1), [(IN, 8, 0, *point)])
    admin_id = ctx["super_admin"].id

    async def ids(state: str) -> list[UUID]:
        items, _, _ = await _list(db, ctx, state=state, sort="recent")
        return [i["id"] for i in items]

    assert await ids("open") == [day2.id, day1.id]

    await suspicious_svc.set_dismissed(db, day1.id, admin_id, dismissed=True)
    assert await ids("open") == [day2.id]
    dismissed, _, _ = await _list(db, ctx, state="dismissed")
    assert [i["id"] for i in dismissed] == [day1.id]
    assert dismissed[0]["geo_dismissed_at"] is not None
    assert dismissed[0]["geo_dismissed_by_name"] == "Risk Geo"

    await suspicious_svc.set_dismissed(db, day1.id, admin_id, dismissed=False)
    assert await ids("open") == [day2.id, day1.id]

    await attendance_svc.admin_reject(
        db, day2.id, admin_id, AttendanceRejectRequest(note="Soxta GPS: takror nuqta")
    )
    assert await ids("open") == [day1.id]
    assert await ids("red") == [day2.id]
    assert await ids("all") == [day2.id, day1.id]


async def test_fakultet_admini_faqat_oz_fakultetini_koradi(db: AsyncSession) -> None:
    ctx = await _setup(db)
    a, today = ctx["assignment"], ctx["today"]
    await _day(
        db, a, today - timedelta(days=1), [(IN, 8, 0, "41.4690010", "69.5820010", 4.0, 0.15)]
    )

    async def total_for(user: User, faculty_id: UUID | None = None) -> int:
        page = await suspicious_days(
            db, user, 1, 25, None, None, faculty_id, ctx["hemis"], None, "all", "student"
        )
        return page.total

    assert await total_for(ctx["super_admin"]) == 1
    assert await total_for(ctx["admin_same"]) == 1
    # Boshqa fakultet admini — faculty_id parametri bilan ham ko'rmaydi
    assert await total_for(ctx["admin_other"]) == 0
    assert await total_for(ctx["admin_other"], ctx["faculty"].id) == 0
