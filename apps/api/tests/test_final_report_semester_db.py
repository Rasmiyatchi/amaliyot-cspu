"""Kuzgi / bahorgi semestr hisobotlari — mavjud yakuniy hisobotni semestr bo'yicha ajratish
(TZ 2026-12-19, B, qayta ko'rib chiqilgan). Alohida jadval yo'q, yozuvlarga tegilmaydi.

Sof qoida testlari har doim ishlaydi; DB testlari faqat `TEST_DATABASE_URL` berilganda:

    set TEST_DATABASE_URL=postgresql+asyncpg://t:t@127.0.0.1:55437/t
    pytest tests/test_final_report_semester_db.py
"""

import os
from collections.abc import AsyncIterator
from datetime import date
from typing import Any

import httpx
import pytest
from app.api.deps import get_current_user
from app.api.v1 import final_reports as final_reports_api
from app.db.session import get_db
from app.models.enums import FinalReportStatus, Semester, UserRole
from app.models.final_report import FinalReport
from app.models.practice_assignment import PracticeAssignment
from app.models.student import Student
from app.models.user import User
from app.schemas.final_report import FinalReportRead
from app.schemas.practice_assignment import PracticeAssignmentRead
from app.services import final_report as fr_svc
from app.services import practice_assignment as pa_svc
from app.services.semester_period import effective_semester
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

URL = os.getenv("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL berilmagan")

FALL, SPRING = Semester.FALL, Semester.SPRING


# --- Sof qoida -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("semester", "start", "end", "expected"),
    [
        # Ustun to'ldirilgan bo'lsa — sanaga qaralmaydi
        (FALL, date(2027, 2, 1), date(2027, 5, 30), FALL),
        ("spring", date(2026, 9, 14), date(2026, 12, 28), SPRING),
        # Bazadagi 4+2 kuzgi biriktirish (semestri bo'sh 21 tasi shunday)
        (None, date(2026, 9, 14), date(2026, 12, 28), FALL),
        (None, date(2026, 12, 20), date(2027, 1, 31), FALL),
        (None, date(2026, 8, 1), date(2026, 8, 20), FALL),
        # Bahorgi
        (None, date(2027, 2, 1), date(2027, 5, 30), SPRING),
        (None, date(2027, 1, 10), date(2027, 8, 31), SPRING),
        # Yillik (kuz → bahor) va boshqa noaniq oraliqlar — semestrsiz
        (None, date(2026, 9, 15), date(2027, 4, 12), None),
        (None, date(2026, 12, 20), date(2027, 2, 1), None),
        (None, date(2027, 6, 1), date(2027, 9, 10), None),
        (None, None, None, None),
    ],
)
def test_effective_semester(
    semester: Semester | str | None, start: date | None, end: date | None, expected: Any
) -> None:
    assert effective_semester(semester, start, end) == expected


def test_yangi_maydonlar_ixtiyoriy() -> None:
    """Eski frontend buzilmasin: yangi maydonlar ixtiyoriy, eskilari joyida."""
    assert FinalReportRead.model_fields["assignment_semester"].is_required() is False
    assert "effective_semester" in PracticeAssignmentRead.model_computed_fields


# --- PostgreSQL ------------------------------------------------------------------------------


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    assert URL
    engine = create_async_engine(URL)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        yield session
    await engine.dispose()


async def _three_reports(db: AsyncSession) -> dict[str, Any]:
    """Uchta biriktirish va har biriga hisobot:
    a42 — semestr ustuni «fall»; a_field — ustun bo'sh, bahorgi sanalar;
    a_empty — ustun bo'sh, yillik sanalar (semestrsiz)."""
    from test_baholash_qaydnomasi_db import _setup

    ctx = await _setup(db)
    a42: PracticeAssignment = ctx["a42"]
    a_field: PracticeAssignment = ctx["a_field"]
    a_empty: PracticeAssignment = ctx["a_empty"]
    a_field.semester = None
    a_field.start_date, a_field.end_date = date(2027, 2, 1), date(2027, 5, 30)
    a_empty.semester = None
    a_empty.start_date, a_empty.end_date = date(2026, 9, 15), date(2027, 4, 12)
    for a in (a42, a_field, a_empty):
        db.add(
            FinalReport(
                assignment_id=a.id,
                title="Hisobot",
                file_attachment={"path": "uploads/u/x/h.pdf", "name": "h.pdf", "size": 1},
                status=FinalReportStatus.SUBMITTED,
            )
        )
    await db.commit()
    return ctx


@needs_db
async def test_royxat_semestr_boyicha(db: AsyncSession) -> None:
    ctx = await _three_reports(db)
    year_id = ctx["year"].id

    async def ids(semester: Semester | None) -> dict[Any, Any]:
        items = await fr_svc.list_reports(db, academic_year_id=year_id, semester=semester)
        return {i["assignment_id"]: i["assignment_semester"] for i in items}

    assert await ids(FALL) == {ctx["a42"].id: FALL}
    assert await ids(SPRING) == {ctx["a_field"].id: SPRING}
    # Filtrsiz — avvalgidek hammasi (semestrsiz yillik ham yo'qolmaydi)
    assert await ids(None) == {
        ctx["a42"].id: FALL,
        ctx["a_field"].id: SPRING,
        ctx["a_empty"].id: None,
    }
    # Bitta hisobot javobi ham semestrni beradi; mavjud yozuvlar o'zgarmagan
    fr = (
        await db.execute(select(FinalReport).where(FinalReport.assignment_id == ctx["a42"].id))
    ).scalar_one()
    one = await fr_svc.get_report_for_assignment(db, ctx["a42"].id)
    assert one is not None and one["assignment_semester"] == FALL
    assert fr.status == FinalReportStatus.SUBMITTED


@needs_db
async def test_http_filtr_va_eski_javob(db: AsyncSession) -> None:
    ctx = await _three_reports(db)
    app = FastAPI()
    app.include_router(final_reports_api.router, prefix="/api/v1")

    async def override_db() -> AsyncIterator[AsyncSession]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: ctx["sv_user"]
    transport = httpx.ASGITransport(app=app)
    year = str(ctx["year"].id)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        fall = await c.get(
            "/api/v1/final-reports", params={"academic_year_id": year, "semester": "fall"}
        )
        spring = await c.get(
            "/api/v1/final-reports", params={"academic_year_id": year, "semester": "spring"}
        )
        old = await c.get("/api/v1/final-reports", params={"academic_year_id": year})
        bad = await c.get("/api/v1/final-reports", params={"semester": "winter"})

    assert fall.status_code == 200
    assert [r["assignment_id"] for r in fall.json()] == [str(ctx["a42"].id)]
    assert [r["assignment_id"] for r in spring.json()] == [str(ctx["a_field"].id)]
    assert old.status_code == 200 and len(old.json()) == 3
    assert bad.status_code == 422
    # Eski maydonlar joyida, yangisi qo'shimcha
    row = fall.json()[0]
    for key in ("id", "status", "title", "file_attachment", "final_grade", "assignment_status"):
        assert key in row
    assert row["assignment_semester"] == "fall"


@needs_db
async def test_talaba_biriktirishida_semestr(db: AsyncSession) -> None:
    ctx = await _three_reports(db)
    result: dict[Any, Any] = {}
    for key in ("a42", "a_field", "a_empty"):
        asn: PracticeAssignment = ctx[key]
        student = await db.get(Student, asn.student_id)
        assert student is not None
        user = await db.get(User, student.user_id)
        assert user is not None and user.role == UserRole.STUDENT
        items = await pa_svc.list_my_assignments(db, user)
        reads = [PracticeAssignmentRead.model_validate(i) for i in items]
        mine = next(r for r in reads if r.id == asn.id)
        result[key] = (mine.semester, mine.effective_semester)
        assert mine.model_dump()["effective_semester"] == mine.effective_semester

    assert result == {
        "a42": (FALL, FALL),
        "a_field": (None, SPRING),
        "a_empty": (None, None),
    }


@needs_db
async def test_csv_semestr_filtri(db: AsyncSession) -> None:
    from app.services import exports as export_svc

    ctx = await _three_reports(db)
    hemis = {}
    for key in ("a42", "a_field", "a_empty"):
        student = await db.get(Student, ctx[key].student_id)
        assert student is not None
        hemis[key] = student.hemis_id

    year_id = ctx["year"].id
    fall = (
        await export_svc.export_final_reports(db, academic_year_id=year_id, semester=FALL)
    ).decode("utf-8-sig")
    every = (await export_svc.export_final_reports(db, academic_year_id=year_id)).decode(
        "utf-8-sig"
    )
    assert hemis["a42"] in fall
    assert hemis["a_field"] not in fall and hemis["a_empty"] not in fall
    assert all(h in every for h in hemis.values())
