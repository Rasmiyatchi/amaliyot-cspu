"""Excel hisobotlar — HAQIQIY PostgreSQL'da (2026-12-03).

Faqat `TEST_DATABASE_URL` berilganda ishlaydi (bo'sh, migratsiyalangan TEST bazasi).
Har test o'z fakultetini yaratadi va hisobotlar shu fakultet bilan filtrlanadi — bazadagi
boshqa ma'lumotlar natijaga ta'sir qilmaydi.
"""

import os
from collections.abc import AsyncIterator
from datetime import timedelta
from io import BytesIO
from typing import Any
from uuid import uuid4

import pytest
from app.core.clock import today_uzb
from app.models.academic import AcademicYear, Direction, Faculty, Group
from app.models.area import Area
from app.models.attendance import AttendanceDay
from app.models.enums import (
    AssignmentStatus,
    AttendanceDayStatus,
    ObjectKind,
    OrganizationKind,
    StudentStatus,
    UserRole,
)
from app.models.organization import Organization
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.student import Student
from app.models.supervisor import Supervisor
from app.models.user import User
from app.services import excel_reports as svc
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL berilmagan")
ALL_DAYS = [1, 2, 3, 4, 5, 6, 7]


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
    fac = Faculty(name=f"Fak {tag}")
    year = AcademicYear(
        name=f"C{tag}", start_date=today - timedelta(days=100), end_date=today + timedelta(days=200)
    )
    old = AcademicYear(
        name=f"O{tag}", start_date=today - timedelta(days=500), end_date=today - timedelta(days=150)
    )
    pt = PracticeType(
        code=f"X{tag}",
        name=f"Pedagogik {tag}",
        object_kind=ObjectKind.ANY,
        min_weeks=1,
        max_weeks=10,
    )
    org = Organization(
        name=f"Maktab {tag}",
        kind=OrganizationKind.SCHOOL,
        director_full_name="Direktorov Direktor",
        region="Toshkent",
        district="Chirchiq",
        address_line="Ko'cha 1",
        phone="1",
    )
    area = Area(name=f"Hudud {tag}", region="Toshkent", district="Bo'stonliq")
    db.add_all([fac, year, old, pt, org, area])
    await db.flush()
    direction = Direction(faculty_id=fac.id, code=tag[:8], name=f"Yo'nalish {tag}")
    db.add(direction)
    await db.flush()
    g3 = Group(direction_id=direction.id, academic_year_id=year.id, name=f"3{tag}", course=3)
    g2 = Group(direction_id=direction.id, academic_year_id=year.id, name=f"2{tag}", course=2)
    sup_user = User(
        username=f"r{tag}",
        password_hash="x",
        role=UserRole.SUPERVISOR,
        first_name="Rahbar",
        last_name="Rahbarov",
    )
    db.add_all([g3, g2, sup_user])
    await db.flush()
    sup = Supervisor(user_id=sup_user.id, position="dotsent", faculty_id=fac.id)
    db.add(sup)
    await db.flush()

    async def student(group: Group, status: StudentStatus = StudentStatus.STUDYING) -> Student:
        u = User(
            username=f"s{uuid4().hex[:12]}",
            password_hash="x",
            role=UserRole.STUDENT,
            first_name="Ali",
            last_name=f"T{uuid4().hex[:6]}",
        )
        db.add(u)
        await db.flush()
        s = Student(user_id=u.id, hemis_id=uuid4().hex[:12], group_id=group.id, status=status)
        db.add(s)
        await db.flush()
        return s

    async def asn(
        st: Student,
        status: AssignmentStatus,
        *,
        y: AcademicYear = year,
        on_org: bool = True,
        supervised: bool = True,
        start_offset: int = -9,
        archived: bool = False,
        green_days: int = 0,
    ) -> PracticeAssignment:
        start = today + timedelta(days=start_offset)
        a = PracticeAssignment(
            student_id=st.id,
            practice_type_id=pt.id,
            academic_year_id=y.id,
            organization_id=org.id if on_org else None,
            area_id=None if on_org else area.id,
            supervisor_id=sup.id if supervised else None,
            start_date=start,
            end_date=today + timedelta(days=20),
            required_weekdays=ALL_DAYS,
            status=status,
            is_archived=archived,
        )
        db.add(a)
        await db.flush()
        for i in range(green_days):
            db.add(
                AttendanceDay(
                    assignment_id=a.id,
                    date=start + timedelta(days=i),
                    status=AttendanceDayStatus.GREEN,
                )
            )
        await db.flush()
        return a

    s = [await student(g3) for _ in range(7)]
    s8 = await student(g2)
    await student(g3, StudentStatus.EXPELLED)  # o'qimaydi — "Jami"ga kirmaydi

    env: dict[str, Any] = {"tag": tag, "fac": fac, "year": year, "pt": pt, "org": org, "area": area}
    env["a1"] = await asn(s[0], AssignmentStatus.ACTIVE, green_days=8)  # 8/10 = 80%
    env["a2"] = await asn(s[1], AssignmentStatus.DRAFT, on_org=False, supervised=False)
    env["a3"] = await asn(s[2], AssignmentStatus.ACTIVE, start_offset=5)  # boshlanmagan
    env["a4"] = await asn(s[3], AssignmentStatus.CANCELLED)
    env["a5"] = await asn(s[4], AssignmentStatus.COMPLETED, archived=True)
    env["a6"] = await asn(s[5], AssignmentStatus.ACTIVE, y=old)
    # s[6] — biriktirilmagan
    env["a8"] = await asn(s8, AssignmentStatus.ACTIVE, green_days=5)  # 5/10 = 50%
    await db.commit()
    return env


def _rf(env: dict[str, Any], **kw: Any) -> svc.ResolvedFilters:
    base: dict[str, Any] = {
        "year_id": env["year"].id,
        "semester": None,
        "faculty_id": env["fac"].id,
        "course": None,
        "practice_type_id": None,
    }
    base.update(kw)
    return svc.ResolvedFilters(**base)


def _ws(sheet: svc.Sheet) -> Any:
    return load_workbook(BytesIO(svc.build_workbook(sheet))).active


async def test_rahbarlar_hisoboti(db: AsyncSession) -> None:
    env = await _setup(db)
    sheet = await svc.leaders_report(db, _rf(env))
    sup = "Rahbarov Rahbar"
    tag, pt = env["tag"], env["pt"].name
    fac = env["fac"].name
    assert sheet.rows == [
        [fac, f"2{tag}", 2, 1, sup, pt],
        [fac, f"3{tag}", 3, 2, sup, pt],  # a1 + a3 (bekor/arxiv/eski yil kirmaydi)
        [fac, f"3{tag}", 3, 1, svc.NO_SUPERVISOR, pt],  # a2 — qoralama, rahbarsiz
    ]
    ws = _ws(sheet)
    assert ws["B9"].value == "JAMI" and ws["E9"].value == "=SUM(E6:E8)"

    # Barcha yillar — eski yildagi a6 ham qo'shiladi
    rows_all = (await svc.leaders_report(db, _rf(env, year_id=None))).rows
    assert [r[3] for r in rows_all] == [1, 3, 1]


async def test_umumiy_hisobot(db: AsyncSession) -> None:
    env = await _setup(db)
    sheet = await svc.general_report(db, _rf(env))
    assert len(sheet.rows) == 4
    by_object = {r[5]: r for r in sheet.rows}
    hudud = by_object[env["area"].name]
    assert hudud[4] == svc.NO_SUPERVISOR
    assert hudud[6] == "Toshkent, Bo'stonliq" and hudud[7] == svc.DASH
    maktab = by_object[env["org"].name]
    assert maktab[6] == "Toshkent, Chirchiq, Ko'cha 1"
    assert maktab[7] == "Direktorov Direktor"
    assert maktab[2] == f"Yo'nalish {env['tag']}"
    assert sheet.totals_label == "Jami talabalar: 4"


async def test_davomat_hisoboti(db: AsyncSession) -> None:
    env = await _setup(db)
    sheet = await svc.attendance_report(db, _rf(env))
    # Faqat faol/yakunlangan: a1, a3, a8 (a2 — qoralama)
    got = sorted((r[4], r[5], r[6], r[7]) for r in sheet.rows)
    assert got == [(0, 0, 0, None), (10, 5, 5, 50), (10, 8, 2, 80)]
    assert sheet.totals == {7: 65.0}
    ws = _ws(sheet)
    fills = {
        ws.cell(row=r, column=9).value: ws.cell(row=r, column=9).fill.start_color.rgb
        for r in range(6, 9)
    }
    assert fills[0.8].endswith(svc.GREEN_FILL)
    assert fills[0.5].endswith(svc.RED_FILL)
    assert ws["B9"].value == "O'rtacha davomat" and ws["I9"].value == pytest.approx(0.65)


async def test_obyektlar_hisoboti(db: AsyncSession) -> None:
    env = await _setup(db)
    sheet = await svc.objects_report(db, _rf(env))
    assert [r[0] for r in sheet.rows] == [env["org"].name, env["area"].name]
    assert [r[3] for r in sheet.rows] == [3, 1]
    assert sheet.rows[0][4] == env["fac"].name
    assert sheet.rows[1][2] == svc.DASH


async def test_fakultet_statistikasi(db: AsyncSession) -> None:
    env = await _setup(db)
    sheet = await svc.faculty_stats_report(db, _rf(env))
    # Jami: 8 ta o'qiyotgan (haydalgan kirmaydi); biriktirilgan — rahbarli amaliyoti borlar
    # (a1, a3, a8); obyektlar — maktab + hudud; davomat — (80 + 50) / 2
    assert sheet.rows == [[env["fac"].name, 8, 3, 5, 0, 1, 2, 65.0]]
    ws = _ws(sheet)
    assert ws["E6"].fill.start_color.rgb.endswith(svc.YELLOW_FILL)
    assert ws["B7"].value == "JAMI" and ws["C7"].value == "=SUM(C6:C6)"

    course3 = await svc.faculty_stats_report(db, _rf(env, course=3))
    assert course3.rows == [[env["fac"].name, 7, 2, 5, 0, 1, 2, 80.0]]


async def test_filtrlar_sarlavhasi_va_faol_yil(db: AsyncSession) -> None:
    env = await _setup(db)
    rf = await svc.resolve_filters(
        db,
        svc.ReportFilters(
            academic_year_id=env["year"].id,
            faculty_id=env["fac"].id,
            course=3,
            practice_type_id=env["pt"].id,
        ),
    )
    assert rf.year_id == env["year"].id
    assert f"O'quv yili: C{env['tag']}" in rf.summary
    assert f"Fakultet: {env['fac'].name}" in rf.summary
    assert "Kurs: 3" in rf.summary and f"Amaliyot turi: {env['pt'].name}" in rf.summary

    everything = await svc.resolve_filters(db, svc.ReportFilters(academic_year_id="all"))
    assert everything.year_id is None and "O'quv yili: barchasi" in everything.summary

    # Berilmasa — faol yil (bir nechta bo'lsa ham xatosiz, eng kechi boshlangani)
    expected = (
        await db.execute(
            select(AcademicYear.id)
            .where(AcademicYear.is_active.is_(True))
            .order_by(AcademicYear.start_date.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    assert (await svc.resolve_filters(db, svc.ReportFilters())).year_id == expected
