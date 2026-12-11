"""Talabaga koordinata berilmasligi va geo-fence xabari — HAQIQIY PostgreSQL'da (2026-12-10).

Faqat `TEST_DATABASE_URL` berilganda ishlaydi (bo'sh, migratsiyalangan TEST bazasi):

    set TEST_DATABASE_URL=postgresql+asyncpg://t:t@127.0.0.1:55433/t
    pytest tests/test_geo_privacy_db.py
"""

import os
import re
from collections.abc import AsyncIterator
from datetime import timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from app.api.v1.practice_assignments import my_assignments
from app.models.academic import AcademicYear
from app.models.attendance import AttendanceEvent
from app.models.enums import AssignmentStatus, ObjectKind, OrganizationKind, Semester, UserRole
from app.models.organization import Organization
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.student import Student
from app.models.supervisor import Supervisor
from app.models.user import User
from app.schemas.attendance import CheckInRequest
from app.services import attendance as attendance_svc
from app.services import practice_assignment as pa_svc
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL berilmagan")

ORG_LAT, ORG_LNG = Decimal("41.469000"), Decimal("69.582000")
UA_ANDROID = (
    "Mozilla/5.0 (Linux; Android 14; SM-A546E) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0.0.0 Mobile Safari/537.36"
)
GEO_FIELDS = ("organization_geo_lat", "organization_geo_lng", "organization_geo_radius_m")


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    assert URL
    engine = create_async_engine(URL)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        yield session
    await engine.dispose()


def _user(role: UserRole) -> User:
    return User(
        username=f"g{uuid4().hex[:12]}",
        password_hash="x",
        role=role,
        first_name="Geo",
        last_name="Test",
        is_active=True,
    )


async def _setup(db: AsyncSession) -> dict[str, Any]:
    tag = uuid4().hex[:6]
    org = Organization(
        name=f"Maktab {tag}",
        kind=OrganizationKind.SCHOOL,
        director_full_name="Direktor",
        region="Toshkent",
        address_line="Chirchiq, Amir Temur ko'chasi 5",
        phone="+998901234567",
        geo_lat=ORG_LAT,
        geo_lng=ORG_LNG,
        geo_radius_m=120,
    )
    pt = PracticeType(
        code=f"G{tag}",
        name=f"Pedagogik {tag}",
        object_kind=ObjectKind.ANY,
        min_weeks=1,
        max_weeks=10,
    )
    today = attendance_svc.today_uzb()
    year = AcademicYear(
        name=f"Y{tag}", start_date=today - timedelta(days=90), end_date=today + timedelta(days=90)
    )
    st_user, sv_user = _user(UserRole.STUDENT), _user(UserRole.SUPERVISOR)
    db.add_all([org, pt, year, st_user, sv_user])
    await db.flush()
    student = Student(user_id=st_user.id, hemis_id=uuid4().hex[:12])
    supervisor = Supervisor(user_id=sv_user.id, position="O'qituvchi")
    db.add_all([student, supervisor])
    await db.flush()
    assignment = PracticeAssignment(
        student_id=student.id,
        practice_type_id=pt.id,
        academic_year_id=year.id,
        organization_id=org.id,
        supervisor_id=supervisor.id,
        start_date=today - timedelta(days=3),
        end_date=today + timedelta(days=30),
        semester=Semester.FALL,
        required_weekdays=[1, 2, 3, 4, 5, 6, 7],
        status=AssignmentStatus.ACTIVE,
    )
    db.add(assignment)
    await db.commit()
    return {"student": st_user, "supervisor": sv_user, "assignment": assignment}


async def test_talaba_javobida_koordinata_yoq_admin_va_supervizorda_bor(db: AsyncSession) -> None:
    ctx = await _setup(db)
    aid = ctx["assignment"].id

    mine = [a for a in await my_assignments(db, ctx["student"], "all", None) if a.id == aid]
    assert len(mine) == 1
    assert all(getattr(mine[0], f) is None for f in GEO_FIELDS)
    assert mine[0].organization_name and mine[0].organization_address  # nomi va manzili qoladi

    sup = [a for a in await my_assignments(db, ctx["supervisor"], "all", None) if a.id == aid]
    assert len(sup) == 1 and sup[0].organization_geo_radius_m == 120
    assert sup[0].organization_geo_lat == pytest.approx(float(ORG_LAT))

    admin_view = await pa_svc.get_assignment(db, aid)  # admin GET /practice-assignments/{id}
    assert float(admin_view["organization_geo_lng"]) == pytest.approx(float(ORG_LNG))
    assert admin_view["organization_geo_radius_m"] == 120


async def test_hududdan_tashqarida_checkin_400_masofa_bilan(db: AsyncSession) -> None:
    ctx = await _setup(db)
    assignment = ctx["assignment"]
    far = CheckInRequest(lat=41.4790, lng=69.5820, accuracy_m=15, device_id="dev-geo-test-1")

    with pytest.raises(HTTPException) as exc:
        await attendance_svc.student_check_in(
            db, assignment.id, ctx["student"].id, far, cookie=None, user_agent=UA_ANDROID
        )
    assert exc.value.status_code == 400
    # Masofa va radius talabaga aytiladi (taxminan 1,1 km shimolda, radius 120 m)
    assert re.fullmatch(
        r"Tashkilot hududidan tashqaridasiz: masofa \d+ m, ruxsat etilgan radius 120 m "
        r"\(GPS aniqligi ±15 m\)\. Binoga yaqinroq borib qayta urinib ko'ring\.",
        exc.value.detail,
    )
    # Rad etilgan urinish bazaga yozilmaydi
    events = (
        await db.execute(
            select(func.count(AttendanceEvent.id)).where(
                AttendanceEvent.assignment_id == assignment.id
            )
        )
    ).scalar_one()
    assert events == 0

    near = CheckInRequest(lat=41.4692, lng=69.5821, accuracy_m=15, device_id="dev-geo-test-1")
    day = await attendance_svc.student_check_in(
        db, assignment.id, ctx["student"].id, near, cookie=None, user_agent=UA_ANDROID
    )
    assert day["check_in_at"] is not None
