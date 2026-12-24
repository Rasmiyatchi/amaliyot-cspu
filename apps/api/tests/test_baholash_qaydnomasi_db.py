"""Baholash qaydnomasi (TZ 2026-12-17, A va B bosqichlari) — HAQIQIY PostgreSQL'da.

Faqat `TEST_DATABASE_URL` berilganda ishlaydi (bo'sh, migratsiyalangan TEST bazasi):

    set TEST_DATABASE_URL=postgresql+asyncpg://t:t@127.0.0.1:55437/t
    pytest tests/test_baholash_qaydnomasi_db.py
"""

import io
import os
import re
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from app.api.v1 import grade_sheets as grade_sheets_api
from app.api.v1 import records as records_api
from app.api.v1 import supervisors as sup_api
from app.core.clock import UZB_TZ
from app.core.config import settings
from app.db.seed_practice_types import GRADING_4_PLUS_2, GRADING_FIELD
from app.db.session import get_db
from app.models.academic import AcademicYear, Direction, Faculty, Group
from app.models.attendance import AttendanceDay
from app.models.audit_log import AuditLog
from app.models.enums import (
    AssignmentStatus,
    AttendanceDayStatus,
    ObjectKind,
    OrganizationKind,
    Semester,
    TaskCategory,
    TaskStatus,
    TaskType,
    UserRole,
)
from app.models.grade_sheet import GradeSheet
from app.models.organization import Organization
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.student import Student
from app.models.supervisor import Supervisor
from app.models.task import Task, TaskTemplate
from app.models.user import User
from app.services import grade_sheet, grading, qr, records
from fastapi import FastAPI, HTTPException
from openpyxl import load_workbook
from sqlalchemy import delete, func, select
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


def _user(role: UserRole, last: str = "Rahbar", first: str = "Test") -> User:
    return User(
        username=f"q{uuid4().hex[:12]}",
        password_hash="x",
        role=role,
        first_name=first,
        last_name=last,
        is_active=True,
    )


def _pt(tag: str, suffix: str, rules: dict[str, Any]) -> PracticeType:
    return PracticeType(
        code=f"Q{tag}{suffix}",
        name=f"Amaliyot {suffix} {tag}",
        object_kind=ObjectKind.ANY,
        min_weeks=1,
        max_weeks=30,
        grading_rules=rules,
    )


async def _setup(db: AsyncSession) -> dict[str, Any]:
    """Bir rahbarda uch talaba: «4+2», dala va mezonsiz tur; boshqa rahbarda bitta talaba."""
    tag = uuid4().hex[:6]
    today = grading.today_uzb()
    year = AcademicYear(
        name=f"Q{tag}", start_date=today - timedelta(days=90), end_date=today + timedelta(days=90)
    )
    faculty = Faculty(name=f"Fakultet {tag}")
    org = Organization(
        name=f"Maktab {tag}",
        kind=OrganizationKind.SCHOOL,
        director_full_name="Direktor",
        region="Toshkent",
        address_line="Chirchiq",
        phone="+998901234567",
    )
    pt42 = _pt(tag, "a", GRADING_4_PLUS_2)
    pt_field = _pt(tag, "b", GRADING_FIELD)
    pt_empty = _pt(tag, "c", {})
    db.add_all([year, faculty, org, pt42, pt_field, pt_empty])
    await db.flush()
    direction = Direction(faculty_id=faculty.id, code=tag, name=f"Yo'nalish {tag}")
    db.add(direction)
    await db.flush()
    group = Group(direction_id=direction.id, academic_year_id=year.id, name=f"G{tag}", course=3)
    sv_user, other_sv_user = _user(UserRole.SUPERVISOR), _user(UserRole.SUPERVISOR, "Boshqa")
    st_users = [_user(UserRole.STUDENT, f"Talaba{i}", "Ism") for i in range(4)]
    db.add_all([group, sv_user, other_sv_user, *st_users])
    await db.flush()
    supervisor = Supervisor(user_id=sv_user.id, position="O'qituvchi")
    other_supervisor = Supervisor(user_id=other_sv_user.id, position="O'qituvchi")
    students = [
        Student(user_id=u.id, hemis_id=uuid4().hex[:12], group_id=group.id) for u in st_users
    ]
    db.add_all([supervisor, other_supervisor, *students])
    await db.flush()

    def assignment(student: Student, pt: PracticeType, sup: Supervisor) -> PracticeAssignment:
        return PracticeAssignment(
            student_id=student.id,
            practice_type_id=pt.id,
            academic_year_id=year.id,
            organization_id=org.id,
            supervisor_id=sup.id,
            group_id=group.id,
            course=3,
            start_date=today - timedelta(days=10),
            end_date=today + timedelta(days=30),
            semester=Semester.FALL,
            required_weekdays=[1, 2, 3, 4, 5, 6, 7],
            status=AssignmentStatus.ACTIVE,
        )

    a42 = assignment(students[0], pt42, supervisor)
    a_field = assignment(students[1], pt_field, supervisor)
    a_empty = assignment(students[2], pt_empty, supervisor)
    a_other = assignment(students[3], pt42, other_supervisor)
    a42.criteria_scores = {"defense": 8}
    a_empty.criteria_scores = {"defense": 7}
    db.add_all([a42, a_field, a_empty, a_other])
    await db.flush()

    # Davomat: o'tgan 10 kun yashil; KELAJAKDAGI yashil kun hisobga kirmasligi kerak
    green = AttendanceDayStatus.GREEN
    for a in (a42, a_field, a_empty, a_other):
        for i in range(1, 11):
            db.add(AttendanceDay(assignment_id=a.id, date=today - timedelta(days=i), status=green))
    db.add(AttendanceDay(assignment_id=a42.id, date=today + timedelta(days=3), status=green))

    slot = iter(range(1, 100))

    async def task(
        a: PracticeAssignment,
        category: TaskCategory,
        points: int,
        status: TaskStatus,
        earned: int | None,
    ) -> None:
        # Bitta biriktirishda bitta shablondan bitta topshiriq (uq_tasks_assignment_template);
        # shablon "slot"i (tur, kurs, semestr, kategoriya, tartib) takrorlanmaydi
        tpl = TaskTemplate(
            practice_type_id=a.practice_type_id,
            course=3,
            semester=Semester.FALL,
            category=category,
            type=TaskType.ESSAY,
            title=f"{category.value} {uuid4().hex[:6]}",
            points=points,
            display_order=next(slot),
        )
        db.add(tpl)
        await db.flush()
        db.add(Task(assignment_id=a.id, template_id=tpl.id, status=status, points_earned=earned))

    acad, spir = TaskCategory.ACADEMIC, TaskCategory.SPIRITUAL
    approved, submitted = TaskStatus.APPROVED, TaskStatus.SUBMITTED
    # O'quv: 25 + 20 = 45 (tasdiqlanmagani hisobga kirmaydi)
    await task(a42, acad, 30, approved, 25)
    await task(a42, acad, 30, approved, 20)
    await task(a42, acad, 30, submitted, 30)
    # Ma'naviy: 8 + (ball qo'yilmagan — shablon bali) 10 = 18
    await task(a42, spir, 10, approved, 8)
    await task(a42, spir, 10, approved, None)
    # Dala: amaliy vazifalar 50
    await task(a_field, acad, 60, approved, 50)
    # Boshqa rahbar talabasi — ommaviy hisob biriktirishlarni aralashtirmasligini tekshirish uchun
    await task(a_other, acad, 30, approved, 5)
    await db.commit()
    return {
        "today": today,
        "year": year,
        "sv_user": sv_user,
        "other_sv_user": other_sv_user,
        "a42": a42,
        "a_field": a_field,
        "a_empty": a_empty,
        "a_other": a_other,
    }


def _scores(breakdown: dict[str, Any]) -> dict[str, Any]:
    return {c["key"]: c["score"] for c in breakdown["criteria"]}


async def test_ommaviy_hisob_yakka_hisob_bilan_bir_xil(db: AsyncSession) -> None:
    ctx = await _setup(db)
    ids: list[UUID] = [ctx[k].id for k in ("a42", "a_field", "a_empty", "a_other")]
    bulk = await grading.compute_breakdowns(db, ids)
    assert set(bulk) == set(ids)
    for aid in ids:
        assert bulk[aid] == await grading.compute_breakdown(db, aid)
        # Guruhlangan so'rovlar biriktirishlarni aralashtirmaydi
        assert bulk[aid] == (await grading.compute_breakdowns(db, [aid]))[aid]

    s42 = _scores(bulk[ctx["a42"].id])
    assert (s42["tasks"], s42["events"], s42["defense"]) == (45, 18, 8)
    assert _scores(bulk[ctx["a_other"].id])["tasks"] == 5
    assert await grading.compute_breakdowns(db, []) == {}
    assert await grading.compute_breakdowns(db, [uuid4()]) == {}


async def test_topilmagan_biriktirish_404(db: AsyncSession) -> None:
    with pytest.raises(HTTPException) as e:
        await grading.compute_breakdown(db, uuid4())
    assert e.value.status_code == 404 and "Biriktirish topilmadi" in str(e.value.detail)


async def test_qaydnoma_ballari_baholash_sahifasi_bilan_bir_xil(db: AsyncSession) -> None:
    ctx = await _setup(db)
    rows = await records.supervisor_qaydnoma_rows(
        db, ctx["sv_user"], academic_year_id=str(ctx["year"].id)
    )
    by_id = {r["assignment_id"]: r for r in rows}
    assert set(by_id) == {ctx["a42"].id, ctx["a_field"].id, ctx["a_empty"].id}  # boshqasi yo'q

    # «4+2»: davomat · tadbirlar + topshiriqlar · himoya
    b42 = await grading.compute_breakdown(db, ctx["a42"].id)
    s, r = _scores(b42), by_id[ctx["a42"].id]
    assert (r["attendance_score"], r["attendance_max"]) == (s["attendance"], 10)
    assert (r["tasks_score"], r["tasks_max"]) == (s["events"] + s["tasks"], 80)
    assert (r["report_score"], r["report_max"]) == (s["defense"], 10)
    assert r["total"] == b42["total"] == s["attendance"] + 18 + 45 + 8
    assert r["grade5"] == grading.grade5(b42["total"], 100)

    # Dala: davomat 20 · amaliy vazifalar 60 · hisobot 20 (baholanmagan → "—")
    bf = await grading.compute_breakdown(db, ctx["a_field"].id)
    s, r = _scores(bf), by_id[ctx["a_field"].id]
    assert (r["attendance_score"], r["attendance_max"]) == (s["attendance"], 20)
    assert (r["tasks_score"], r["tasks_max"]) == (50, 60)
    assert (r["report_score"], r["report_max"]) == (None, 20)
    assert r["total"] is None and r["grade5"] is None

    # Mezonsiz tur — standart 4+2 mezonlari (foydalanuvchi qarori)
    r = by_id[ctx["a_empty"].id]
    maxima = (r["attendance_max"], r["tasks_max"], r["report_max"], r["total_max"])
    assert maxima == (10, 80, 10, 100)
    assert r["report_score"] == 7 and r["total"] is not None

    assert records.qaydnoma_column_max(rows) == {
        "attendance": None,
        "tasks": None,
        "report": None,
        "total": 100,
    }
    assert (
        await records.qaydnoma_year_name(
            db, academic_year_id=str(ctx["year"].id), assignment_id=None
        )
        == ctx["year"].name
    )
    # Bitta talaba — yil filtrisiz, sarlavhada shu biriktirishning yili
    assert (
        await records.qaydnoma_year_name(db, academic_year_id=None, assignment_id=ctx["a42"].id)
        == ctx["year"].name
    )
    assert await records.qaydnoma_year_name(db, academic_year_id="all", assignment_id=None) is None


async def test_yakunlangandan_keyin_davomat_ozgarsa_yulduzcha(db: AsyncSession) -> None:
    ctx = await _setup(db)
    a42 = ctx["a42"]
    final = (await grading.finalize_grade(db, a42.id, ctx["sv_user"]))["final_grade"]
    # Yakunlangandan keyin 6 kun qizil bo'ldi — davomat bali tushadi
    days = (
        (
            await db.execute(
                select(AttendanceDay)
                .where(AttendanceDay.assignment_id == a42.id, AttendanceDay.date < ctx["today"])
                .limit(6)
            )
        )
        .scalars()
        .all()
    )
    for d in days:
        d.status = AttendanceDayStatus.RED
    await db.commit()

    rows = await records.supervisor_qaydnoma_rows(db, ctx["sv_user"], assignment_id=a42.id)
    assert len(rows) == 1
    r = rows[0]
    assert r["total"] == final and r["total_mismatch"] is True
    assert r["attendance_score"] < 10
    assert r["grade5"] == grading.grade5(final, 100)


async def test_boshqa_rahbar_talabasini_ololmaydi(db: AsyncSession) -> None:
    ctx = await _setup(db)
    a42: PracticeAssignment = ctx["a42"]
    other: User = ctx["other_sv_user"]
    assert await records.supervisor_qaydnoma_rows(db, other, assignment_id=a42.id) == []
    with pytest.raises(HTTPException) as e:
        await sup_api.my_qaydnoma_pdf(
            request=None,  # type: ignore[arg-type]
            db=db,
            user=other,
            academic_year_id=None,
            semester=None,
            assignment_id=a42.id,
        )
    assert e.value.status_code == 404
    # Begona talaba uchun hujjat raqami ham yaratilmaydi
    created = await db.scalar(
        select(func.count()).select_from(GradeSheet).where(GradeSheet.created_by == other.id)
    )
    assert created == 0


async def test_admin_qaydnomasi_natijasi_ozgarmagan(db: AsyncSession) -> None:
    """`list_records` (admin ekrandagi ro'yxati) qatorlarida qaydnoma ballari yo'q — faqat
    avvalgi maydonlar. Ballar faqat PDF/Excel uchun qo'shiladi (`admin_qaydnoma_context`)."""
    ctx = await _setup(db)
    rows = await records.list_records(db, academic_year_id=ctx["year"].id)
    assert rows and all("grade5" not in r and "attendance_score" not in r for r in rows)
    assert {"attendance_pct", "korxona_grade", "qaydnoma_grade"} <= set(rows[0])


async def test_admin_qaydnomasi_ballari_rahbarniki_bilan_bir_xil(db: AsyncSession) -> None:
    """Admin qaydnomasi (PDF va Excel, 2026-12-20): har talabaning ballari va bahosi rahbar
    qaydnomasidagi bilan aynan bir xil; sarlavhada tanlangan o'quv yili; ikki xil rahbar —
    imzoda rahbar ismi o'rnida bo'sh chiziq, bo'lim boshlig'i sozlamadan (avvalgicha)."""
    ctx = await _setup(db)
    year: AcademicYear = ctx["year"]
    rows = await records.list_records(db, academic_year_id=year.id)
    context = await records.admin_qaydnoma_context(db, rows, academic_year_id=year.id)
    admin_by_id = {r["assignment_id"]: r for r in context["rows"]}
    assert len(admin_by_id) == 4  # ikki rahbarning talabalari

    supervisor_rows = await records.supervisor_qaydnoma_rows(
        db, ctx["sv_user"], academic_year_id=str(year.id)
    )
    assert len(supervisor_rows) == 3
    for r in supervisor_rows:
        for key in grade_sheet.SCORE_FIELDS:
            assert admin_by_id[r["assignment_id"]][key] == r[key], key
    other = admin_by_id[ctx["a_other"].id]
    breakdown = await grading.compute_breakdown(db, ctx["a_other"].id)
    assert {k: other[k] for k in grade_sheet.SCORE_FIELDS} == grading.qaydnoma_scores(breakdown)

    assert ("O'quv yili", year.name, False) in context["header_meta"]
    assert context["supervisor_name"] is None
    assert context["head_of_practice_name"] == settings.PRACTICE_DEPT_HEAD_NAME
    assert context["fail_grade"] == grading.FAIL_GRADE == 0


async def test_admin_excel_endpoint_fakultet_doirasi(db: AsyncSession) -> None:
    """Excel endpoint haqiqiy bazada: super admin — barcha talabalar (ballar bilan), boshqa
    fakultet admini — hech kim (fakultet doirasi avvalgicha)."""
    ctx = await _setup(db)
    year: AcademicYear = ctx["year"]

    async def excel(role: UserRole, faculty_id: UUID | None) -> Any:
        user = SimpleNamespace(role=role, faculty_id=faculty_id)
        resp = await records_api.export_xlsx(
            request=None,  # type: ignore[arg-type]
            db=db,
            current_user=user,  # type: ignore[arg-type]
            academic_year_id=year.id,
            direction_id=None,
            course=None,
            group_id=None,
            supervisor_id=None,
            education_form=None,
            degree_type=None,
            start_from=None,
            end_to=None,
            search=None,
            is_archived=False,
            status=None,
        )
        return load_workbook(io.BytesIO(resp.body)).active

    ws = await excel(UserRole.SUPER_ADMIN, None)
    # Ikki xil rahbar — sarlavhada rahbar yo'q; barcha biriktirishlar kuzgi semestrda
    assert ws["A3"].value == f"O'quv yili: {year.name} · Semestr: Kuzgi"
    assert ws["A4"].value.startswith("Jami: 4 ta talaba")
    names = [ws.cell(row=r, column=2).value for r in range(7, 11)]
    assert sorted(names) == [f"Talaba{i} Ism" for i in range(4)]

    ws = await excel(UserRole.ADMIN, uuid4())
    assert ws["A4"].value.startswith("Jami: 0 ta talaba")


def test_bugun_yordamchisi() -> None:
    assert isinstance(grading.today_uzb(), date)


# ─── B bosqichi: hujjat raqami va ommaviy QR tekshiruvi ──────────────────────────


async def _issue(db: AsyncSession, ctx: dict[str, Any]) -> GradeSheet:
    user: User = ctx["sv_user"]
    year: AcademicYear = ctx["year"]
    rows = await records.supervisor_qaydnoma_rows(db, user, academic_year_id=str(year.id))
    sheet = await grade_sheet.issue(
        db,
        user=user,
        rows=rows,
        supervisor_name=f"{user.last_name} {user.first_name}",
        academic_year=year.name,
        semester=None,
        filters={"academic_year_id": str(year.id), "semester": None, "assignment_id": None},
    )
    assert sheet is not None
    return sheet


def _seq(number: str) -> int:
    return int(number.rsplit("-", 1)[1])


async def test_qayta_yuklash_osha_raqam_ball_ozgarsa_yangi(db: AsyncSession) -> None:
    ctx = await _setup(db)
    s1 = await _issue(db, ctx)
    assert re.fullmatch(rf"Q-{datetime.now(UZB_TZ).year}-\d{{6}}", s1.number)
    assert len(s1.token) >= 20

    # Mazmun o'zgarmadi — o'sha hujjat (yangi yozuv, raqam va audit yo'q)
    s2 = await _issue(db, ctx)
    assert (s2.id, s2.number, s2.token) == (s1.id, s1.number, s1.token)
    count = await db.scalar(
        select(func.count())
        .select_from(GradeSheet)
        .where(GradeSheet.supervisor_id == s1.supervisor_id)
    )
    assert count == 1
    logs = (await db.execute(select(AuditLog).where(AuditLog.entity_id == s1.id))).scalars().all()
    assert len(logs) == 1
    assert (logs[0].action, logs[0].entity_type) == ("grade_sheet_generated", "grade_sheet")
    assert logs[0].metadata_json == {"number": s1.number, "students": 3}

    # Bitta ball o'zgardi — yangi hujjat, raqam ketma-ket
    ctx["a42"].criteria_scores = {"defense": 9}
    await db.flush()
    s3 = await _issue(db, ctx)
    assert s3.id != s1.id and s3.token != s1.token
    assert _seq(s3.number) == _seq(s1.number) + 1


async def test_ommaviy_tekshiruv_auth_siz(db: AsyncSession) -> None:
    ctx = await _setup(db)
    sheet = await _issue(db, ctx)

    app = FastAPI()  # faqat ommaviy router — auth yo'q, DB'ga murojaat qiluvchi middleware yo'q
    app.include_router(grade_sheets_api.public_router, prefix="/api/v1")

    async def override_db() -> AsyncIterator[AsyncSession]:
        yield db

    app.dependency_overrides[get_db] = override_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(f"/api/v1/verify/q/{sheet.token}")
        missing = await client.get("/api/v1/verify/q/mavjud-bolmagan-token")

    assert resp.status_code == 200
    data = resp.json()
    assert data["number"] == sheet.number and data["students_count"] == 3
    assert data["supervisor_name"] == "Rahbar Test"
    assert data["academic_year"] == ctx["year"].name and data["semester"] is None
    assert sorted(r["student"] for r in data["rows"]) == ["Talaba0 I.", "Talaba1 I.", "Talaba2 I."]
    assert "Talaba0 Ism" not in resp.text  # to'liq ism chiqmaydi
    hidden = ("id", "assignment_id", "token", "supervisor_id", "created_by", "hemis_id", "phone")
    for key in hidden:
        assert key not in data and all(key not in r for r in data["rows"]), key
    r42 = next(r for r in data["rows"] if r["student"] == "Talaba0 I.")
    assert (r42["tasks_score"], r42["tasks_max"]) == (63, 80)  # topshiriq 45 + tadbir 18
    assert (r42["report_score"], r42["report_max"]) == (8, 10)

    assert missing.status_code == 404
    assert missing.json()["detail"] == "Hujjat topilmadi"


async def test_endpoint_qr_va_raqam(db: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    """Endpoint: PDF'ga QR (ochiq tekshiruv manzili) va raqam; qayta yuklab olish — o'sha
    raqam va o'sha «Shakllantirilgan» sanasi."""
    ctx = await _setup(db)
    captured: list[dict[str, Any]] = []

    def render(context: dict[str, Any]) -> bytes:
        captured.append(context)
        return b"%PDF-1.7"

    monkeypatch.setattr(sup_api.pdf_svc, "render_supervisor_qaydnoma_pdf", render)
    monkeypatch.setattr(db, "commit", db.flush)  # test ma'lumoti bazada qolmasin
    year_id = str(ctx["year"].id)
    for _ in range(2):
        await sup_api.my_qaydnoma_pdf(
            request=None,  # type: ignore[arg-type]
            db=db,
            user=ctx["sv_user"],
            academic_year_id=year_id,
            semester=None,
            assignment_id=None,
        )

    first, second = captured
    assert first["doc_number"] == second["doc_number"]
    assert first["generated_at"] == second["generated_at"]
    sheet = (
        await db.execute(select(GradeSheet).where(GradeSheet.number == first["doc_number"]))
    ).scalar_one()
    assert first["qr_data_uri"] == qr.qr_base64(grade_sheet.verify_url(sheet.token))
    assert sheet.created_by == ctx["sv_user"].id
    assert sheet.filters == {"academic_year_id": year_id, "semester": None, "assignment_id": None}
    assert sheet.snapshot["students_count"] == len(first["rows"]) == 3


async def test_rahbar_ochirilsa_hujjat_tekshirilaveradi(db: AsyncSession) -> None:
    """FK `SET NULL`: rahbar (va foydalanuvchi) o'chirilsa ham bosilgan qaydnoma tekshiriladi."""
    user = _user(UserRole.SUPERVISOR, "Ochiriladigan")
    db.add(user)
    await db.flush()
    db.add(Supervisor(user_id=user.id, position="O'qituvchi"))
    await db.flush()
    rows = [{"assignment_id": None, "student_name": "Valiyev Ali", "group_name": "G1", "total": 80}]
    sheet = await grade_sheet.issue(
        db,
        user=user,
        rows=rows,
        supervisor_name="Ochiriladigan Test",
        academic_year=None,
        semester=None,
        filters={},
    )
    assert sheet is not None

    await db.execute(delete(User).where(User.id == user.id))  # supervisors — CASCADE
    await db.flush()
    await db.refresh(sheet)
    assert sheet.supervisor_id is None and sheet.created_by is None

    public = await grade_sheet.get_public(db, sheet.token)
    assert public.number == sheet.number and public.supervisor_name == "Ochiriladigan Test"
    assert public.rows[0].student == "Valiyev A." and public.rows[0].total == 80
