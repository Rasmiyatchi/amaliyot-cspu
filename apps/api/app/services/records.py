"""Qaydnomalar — talabalar amaliyot baholarining admin-keng agregatsiyasi.

Har bir biriktirish uchun: talaba, mutaxassislik, guruh, kurs, amaliyot nomi,
korxona, muddat, davomat %, korxona bahosi (topshiriq ballari), qaydnoma bahosi
(yakuniy ball). Davomat va topshiriq ballari attendance/task'lardan agregatlanadi.
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import UZB_TZ, today_uzb
from app.core.config import settings
from app.models.academic import AcademicYear, Direction, Group
from app.models.area import Area
from app.models.attendance import AttendanceDay
from app.models.enums import (
    AssignmentStatus,
    AttendanceDayStatus,
    DegreeType,
    EducationForm,
    Semester,
    StudentStatus,
)
from app.models.organization import Organization
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.student import Student
from app.models.supervisor import Supervisor
from app.models.task import Task, TaskTemplate
from app.models.user import User
from app.services import grading
from app.services.attendance_stats import compute_percent
from app.services.search_utils import like_pattern, normalized_col

_SEMESTER_LABEL = {"fall": "Kuzgi", "spring": "Bahorgi"}

#: Rahbar qaydnomasida maksimumi ko'rsatiladigan ustunlar (TZ 2026-12-17, 3.2)
QAYDNOMA_MAX_COLUMNS: tuple[str, ...] = (*grading.QAYDNOMA_COLUMNS, "total")
#: Ballar bir necha so'rovda hisoblanadi: IN (...) ro'yxati bo'lagi — asyncpg parametr
#: chegarasi (32767) dan ancha past (admin qaydnomasida minglab qator bo'lishi mumkin)
GRADES_CHUNK = 5000


def semester_label(semester: Semester | None) -> str | None:
    return _SEMESTER_LABEL.get(semester.value) if semester else None


async def list_records(
    db: AsyncSession,
    *,
    academic_year_id: UUID | None = None,
    direction_id: UUID | None = None,
    course: int | None = None,
    group_id: UUID | None = None,
    supervisor_id: UUID | None = None,
    education_form: EducationForm | None = None,
    degree_type: DegreeType | None = None,
    start_from: date | None = None,
    end_to: date | None = None,
    search: str | None = None,
    is_archived: bool = False,
    faculty_id: UUID | None = None,
    status: AssignmentStatus | None = None,
    supervisor_ids: list[UUID] | None = None,
    semester: Semester | None = None,
    assignment_id: UUID | None = None,
) -> list[dict[str, Any]]:
    """`supervisor_ids` / `semester` / `assignment_id` — amaliyot rahbarining o'z qaydnomasi
    uchun (2026-11-27). Berilmasa (standart) — avvalgidek, admin qaydnomasiga ta'sir yo'q."""
    sup_user = User.__table__.alias("sup_user")
    stmt = (
        select(
            PracticeAssignment.id,
            (User.last_name + " " + User.first_name).label("student_name"),
            Direction.name.label("direction_name"),
            Direction.code.label("direction_code"),
            Group.name.label("group_name"),
            PracticeAssignment.course,
            Student.education_form,
            Student.degree_type,
            PracticeType.name.label("practice_type_name"),
            Organization.name.label("organization_name"),
            Area.name.label("area_name"),
            PracticeAssignment.start_date,
            PracticeAssignment.end_date,
            PracticeAssignment.semester,
            PracticeAssignment.required_weekdays,
            PracticeAssignment.final_grade,
            PracticeAssignment.credit_earned,
            PracticeAssignment.status,
            PracticeAssignment.is_archived,
            (sup_user.c.last_name + " " + sup_user.c.first_name).label("supervisor_name"),
        )
        .join(Student, Student.id == PracticeAssignment.student_id)
        .join(User, User.id == Student.user_id)
        .join(PracticeType, PracticeType.id == PracticeAssignment.practice_type_id)
        .outerjoin(Group, Group.id == PracticeAssignment.group_id)
        .outerjoin(Direction, Direction.id == Group.direction_id)
        .outerjoin(Organization, Organization.id == PracticeAssignment.organization_id)
        .outerjoin(Area, Area.id == PracticeAssignment.area_id)
        .outerjoin(Supervisor, Supervisor.id == PracticeAssignment.supervisor_id)
        .outerjoin(sup_user, sup_user.c.id == Supervisor.user_id)
        .where(
            PracticeAssignment.is_archived == is_archived,
            PracticeAssignment.status != AssignmentStatus.CANCELLED,
            # Bitirgan / akademik ta'tildagi talabaning bahosi rasmiy qaydnomadan YO'QOLMASLIGI
            # kerak (bitiruvchilar qaydnomasi aynan shu payt chiqariladi). Haydalgan talaba
            # faqat baholanmagan bo'lsa chiqariladi — qo'yilgan rasmiy baho qaydnomada qoladi.
            # Hisob bloklangani bahoni o'chirmaydi.
            or_(
                Student.status != StudentStatus.EXPELLED,
                PracticeAssignment.final_grade.is_not(None),
            ),
        )
    )

    if faculty_id:
        stmt = stmt.where(Direction.faculty_id == faculty_id)
    if status:
        stmt = stmt.where(PracticeAssignment.status == status)
    if academic_year_id:
        stmt = stmt.where(PracticeAssignment.academic_year_id == academic_year_id)
    if direction_id:
        stmt = stmt.where(Group.direction_id == direction_id)
    if course is not None:
        stmt = stmt.where(PracticeAssignment.course == course)
    if group_id:
        stmt = stmt.where(PracticeAssignment.group_id == group_id)
    if supervisor_id:
        stmt = stmt.where(PracticeAssignment.supervisor_id == supervisor_id)
    if supervisor_ids is not None:
        stmt = stmt.where(PracticeAssignment.supervisor_id.in_(supervisor_ids))
    if semester:
        stmt = stmt.where(PracticeAssignment.semester == semester)
    if assignment_id:
        stmt = stmt.where(PracticeAssignment.id == assignment_id)
    if education_form:
        stmt = stmt.where(Student.education_form == education_form)
    if degree_type:
        stmt = stmt.where(Student.degree_type == degree_type)
    if start_from:
        stmt = stmt.where(PracticeAssignment.start_date >= start_from)
    if end_to:
        stmt = stmt.where(PracticeAssignment.end_date <= end_to)
    if search:
        # Apostroflar farqsiz, "Familiya Ism" tartibida ham
        pattern = like_pattern(search)
        stmt = stmt.where(
            normalized_col(User.last_name + " " + User.first_name).like(pattern, escape="\\")
            | normalized_col(User.first_name + " " + User.last_name).like(pattern, escape="\\")
        )

    stmt = stmt.order_by(Group.name, User.last_name, User.first_name)
    result = (await db.execute(stmt)).all()
    assignment_ids = [r.id for r in result]

    # Davomat agregatsiyasi
    att_map: dict[Any, dict[str, int]] = {}
    if assignment_ids:
        for aid, st, cnt in (
            await db.execute(
                select(
                    AttendanceDay.assignment_id,
                    AttendanceDay.status,
                    func.count(AttendanceDay.id),
                )
                .where(
                    AttendanceDay.assignment_id.in_(assignment_ids),
                    # oldindan yashil qilingan kelajak kunlar foizni oshirmasin
                    AttendanceDay.date <= today_uzb(),
                )
                .group_by(AttendanceDay.assignment_id, AttendanceDay.status)
            )
        ).all():
            entry = att_map.setdefault(aid, {"green": 0, "total": 0})
            entry["total"] += cnt
            if st == AttendanceDayStatus.GREEN:
                entry["green"] += cnt

    # Topshiriq (korxona) ballari
    pts_map: dict[Any, dict[str, int]] = {}
    if assignment_ids:
        for aid, earned, max_pts in (
            await db.execute(
                select(
                    Task.assignment_id,
                    func.coalesce(func.sum(Task.points_earned), 0),
                    func.coalesce(func.sum(TaskTemplate.points), 0),
                )
                .join(TaskTemplate, TaskTemplate.id == Task.template_id)
                .where(Task.assignment_id.in_(assignment_ids))
                .group_by(Task.assignment_id)
            )
        ).all():
            pts_map[aid] = {"earned": int(earned), "max": int(max_pts)}

    rows: list[dict[str, Any]] = []
    for r in result:
        att = att_map.get(r.id, {"green": 0, "total": 0})
        pts = pts_map.get(r.id)
        rows.append(
            {
                "assignment_id": r.id,
                "student_name": r.student_name,
                "direction_name": r.direction_name,
                "direction_code": r.direction_code,
                "group_name": r.group_name,
                "course": r.course,
                "education_form": r.education_form.value if r.education_form else None,
                "practice_type_name": r.practice_type_name,
                "object_name": r.organization_name or r.area_name,
                "supervisor_name": (r.supervisor_name or "").strip() or None,
                "start_date": r.start_date,
                "end_date": r.end_date,
                "semester": r.semester.value if r.semester else None,
                "semester_label": _SEMESTER_LABEL.get(r.semester.value) if r.semester else None,
                "attendance_pct": compute_percent(
                    green=att["green"],
                    record_total=att["total"],
                    start=r.start_date,
                    end=r.end_date,
                    weekdays=r.required_weekdays,
                ),
                "korxona_grade": pts["earned"] if pts else None,
                "korxona_grade_max": pts["max"] if pts else None,
                "qaydnoma_grade": r.final_grade,
                "credit_earned": r.credit_earned,
                "status": r.status.value if r.status else None,
                "is_archived": r.is_archived,
            }
        )
    return rows


async def supervisor_qaydnoma_rows(
    db: AsyncSession,
    user: User,
    *,
    academic_year_id: str | None = None,
    semester: Semester | None = None,
    assignment_id: UUID | None = None,
) -> list[dict[str, Any]]:
    """Amaliyot rahbarining qaydnomasi (2026-11-27): o'ziga biriktirilgan BARCHA talabalar —
    baholangan va baholanmagan (bahosi "—"). "Talabalarim" sahifasi bilan bir xil doira:
    o'quv yili berilmasa faol yil, `"all"` — barcha yillar; bekor qilingan va arxivlangan
    biriktirishlar kirmaydi (admin qaydnomasi qoidasi). `assignment_id` — bitta talaba.

    TZ 2026-12-17 (3.2–3.4): har qatorda davomat / topshiriqlar / hisobot ballari, umumiy ball
    va HEMIS bahosi — baholash sahifasidagi bilan aynan bir xil (`grading.compute_breakdowns`).
    """
    from fastapi import HTTPException, status

    supervisor_ids = list(
        (await db.execute(select(Supervisor.id).where(Supervisor.user_id == user.id)))
        .scalars()
        .all()
    )
    if not supervisor_ids:
        return []

    year_uuid: UUID | None = None
    if academic_year_id and academic_year_id.lower() != "all":
        try:
            year_uuid = UUID(academic_year_id)
        except ValueError as e:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, "academic_year_id noto'g'ri"
            ) from e
    elif not academic_year_id and assignment_id is None:
        # Bitta talaba so'ralganda yil filtri kerak emas (biriktirish o'zi aniq)
        year_uuid = (
            await db.execute(
                select(AcademicYear.id).where(AcademicYear.is_active.is_(True)).limit(1)
            )
        ).scalar_one_or_none()

    rows = await list_records(
        db,
        academic_year_id=year_uuid,
        supervisor_ids=supervisor_ids,
        semester=semester,
        assignment_id=assignment_id,
    )
    return await with_grades(db, rows)


async def with_grades(db: AsyncSession, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Qatorlarga qaydnoma ballari — `records.py` da qayta hisoblanmaydi, baholash mantig'idan
    olinadi (ommaviy hisob, N+1 so'rovsiz; ko'p qatorda — `GRADES_CHUNK` lik bo'laklarda)."""
    ids = [r["assignment_id"] for r in rows if r.get("assignment_id")]
    breakdowns: dict[Any, dict[str, Any]] = {}
    for start in range(0, len(ids), GRADES_CHUNK):
        breakdowns.update(await grading.compute_breakdowns(db, ids[start : start + GRADES_CHUNK]))
    out: list[dict[str, Any]] = []
    for r in rows:
        aid = r.get("assignment_id")
        breakdown = breakdowns.get(aid) if aid is not None else None
        scores = (
            grading.qaydnoma_scores(breakdown)
            if breakdown
            else dict(grading.EMPTY_QAYDNOMA_SCORES)
        )
        out.append({**r, **scores})
    return out


def qaydnoma_column_max(rows: list[dict[str, Any]]) -> dict[str, int | None]:
    """Har ustun maksimumi: barcha qatorlarda bir xil bo'lsa — shu son (sarlavha ostida
    "maks. N", katakda faqat ball); turli amaliyot turlari aralash bo'lsa — None (katakda
    "ball/maks")."""
    out: dict[str, int | None] = {}
    for col in QAYDNOMA_MAX_COLUMNS:
        values = {r.get(f"{col}_max") for r in rows}
        out[col] = values.pop() if len(values) == 1 else None
    return out


def single_value(rows: list[dict[str, Any]], key: str) -> Any:
    """Barcha qatorlarda bir xil (bo'sh bo'lmagan) qiymat bo'lsa — o'sha, aks holda None.
    Bo'sh qiymatli qatorlar e'tiborga olinmaydi (admin qaydnomasi imzosidagi avvalgi qoida)."""
    values = {r.get(key) for r in rows if r.get(key)}
    return next(iter(values)) if len(values) == 1 else None


async def admin_qaydnoma_context(
    db: AsyncSession, rows: list[dict[str, Any]], *, academic_year_id: UUID | None
) -> dict[str, Any]:
    """Admin «Qaydnomalar» bo'limining baholash qaydnomasi (PDF va Excel, 2026-12-20).

    Ko'rinish va ballar amaliyot rahbari qaydnomasi bilan bir xil (`with_grades`, 90/70/60
    shkala). Imzo qo'yadiganlar avvalgicha (foydalanuvchi qarori): talabalar amaliyoti bo'limi
    boshlig'i (sozlamadan) va amaliyot rahbari — qaydnomadagi barcha talabalar bitta rahbarda
    bo'lsagina ismi. Sarlavhada: shu rahbar, tanlangan o'quv yili va (hammasida bir xil
    bo'lsa) semestr. QR kod / hujjat raqami admin qaydnomasiga qo'yilmaydi.
    """
    graded = await with_grades(db, rows)
    supervisor = single_value(graded, "supervisor_name")
    year_name: str | None = None
    if academic_year_id is not None:
        year_name = (
            await db.execute(select(AcademicYear.name).where(AcademicYear.id == academic_year_id))
        ).scalar_one_or_none()
    semesters = {r.get("semester_label") for r in graded}
    semester = semesters.pop() if len(semesters) == 1 else None

    header_meta: list[tuple[str, str, bool]] = []
    if supervisor:
        header_meta.append(("Amaliyot rahbari", supervisor, True))
    if year_name:
        header_meta.append(("O'quv yili", year_name, False))
    if semester:
        header_meta.append(("Semestr", semester, False))
    return {
        "rows": graded,
        "col_max": qaydnoma_column_max(graded),
        "header_meta": header_meta,
        "head_of_practice_name": settings.PRACTICE_DEPT_HEAD_NAME,
        "supervisor_name": supervisor,
        "generated_at": datetime.now(UZB_TZ).strftime("%d.%m.%Y %H:%M"),
        "fail_grade": grading.FAIL_GRADE,
    }


async def qaydnoma_year_name(
    db: AsyncSession, *, academic_year_id: str | None, assignment_id: UUID | None
) -> str | None:
    """Qaydnoma sarlavhasidagi o'quv yili (TZ 3.5): berilgan yil; berilmasa — faol yil;
    `"all"` — yozilmaydi. Bitta talaba (`assignment_id`) so'ralganda yil filtri qo'llanmaydi —
    shu biriktirishning o'z o'quv yili yoziladi."""
    if (academic_year_id or "").lower() == "all":
        return None
    if academic_year_id:
        try:
            year_uuid = UUID(academic_year_id)
        except ValueError:
            return None
        stmt = select(AcademicYear.name).where(AcademicYear.id == year_uuid)
    elif assignment_id is not None:
        stmt = (
            select(AcademicYear.name)
            .join(PracticeAssignment, PracticeAssignment.academic_year_id == AcademicYear.id)
            .where(PracticeAssignment.id == assignment_id)
        )
    else:
        stmt = select(AcademicYear.name).where(AcademicYear.is_active.is_(True)).limit(1)
    name: str | None = (await db.execute(stmt)).scalar_one_or_none()
    return name


async def set_record_archive_status(
    db: AsyncSession, assignment_id: UUID, is_archived: bool
) -> None:
    from fastapi import HTTPException, status

    assignment = await db.get(PracticeAssignment, assignment_id)
    if not assignment:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Qaydnoma topilmadi: {assignment_id}")
    assignment.is_archived = is_archived
    await db.commit()


async def delete_record(db: AsyncSession, assignment_id: UUID) -> dict[str, Any]:
    """Qaydnoma = biriktirish. O'chirish butun amaliyot tarixini (davomat, topshiriqlar,
    yakuniy hisobot) ham o'chiradi — shuning uchun faqat QORALAMA yoki BEKOR qilingan
    biriktirish o'chiriladi. Faol/yakunlangan yozuvlar uchun arxivlash ishlatiladi.
    """
    from fastapi import HTTPException, status

    assignment = await db.get(PracticeAssignment, assignment_id)
    if not assignment:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Qaydnoma topilmadi: {assignment_id}")
    if assignment.status not in (AssignmentStatus.DRAFT, AssignmentStatus.CANCELLED):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Faol yoki yakunlangan amaliyot qaydnomasini o'chirib bo'lmaydi — "
            "u bilan birga davomat, topshiriqlar va baholar ham o'chib ketadi. Arxivlang.",
        )
    snapshot = {
        "student_id": str(assignment.student_id),
        "status": assignment.status.value,
        "start_date": str(assignment.start_date),
        "end_date": str(assignment.end_date),
    }
    await db.delete(assignment)
    await db.flush()
    return snapshot
