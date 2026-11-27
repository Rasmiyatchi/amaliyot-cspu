"""Davomat dashboardi — fakultet / yo'nalish / guruh / kurs kesimida statistika (2026-11-26).

Har bir biriktirish (talaba-amaliyot) foizi davomat jadvali (`attendance.summary`) bilan AYNAN
bir xil formula: `compute_percent(..., upto=bugun)` — bugungacha bo'lishi kerak bo'lgan majburiy
kunlardan tasdiqlangan (yashil) kunlar ulushi.

Kesim foizi — biriktirishlar foizlarining ODDIY O'RTACHASI (foydalanuvchi qarori, "B" varianti):
har bir talaba-amaliyot teng ta'sir qiladi. Hali boshlanmagan (foizi hisoblab bo'lmaydigan)
biriktirishlar o'rtachaga kirmaydi, alohida sanaladi (`not_started`).
"""

from collections.abc import Callable, Iterable
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.clock import today_uzb
from app.models.academic import Direction, Faculty, Group
from app.models.attendance import AttendanceDay
from app.models.enums import AssignmentStatus, AttendanceDayStatus, Semester
from app.models.practice_assignment import PracticeAssignment
from app.models.student import Student
from app.services import system_settings as settings_svc
from app.services.attendance import sync_missed_attendance_days
from app.services.attendance_stats import compute_percent, expected_days

DashboardScope = Literal["active", "completed", "active_completed"]

#: Standart chegara (%) — haqiqiy qiymat Sozlamalar → Davomat nazoratidan olinadi
THRESHOLD = settings_svc.DEFAULT_ATTENDANCE_THRESHOLD

_SCOPE_STATUSES: dict[str, tuple[AssignmentStatus, ...]] = {
    "active": (AssignmentStatus.ACTIVE,),
    "completed": (AssignmentStatus.COMPLETED,),
    "active_completed": (AssignmentStatus.ACTIVE, AssignmentStatus.COMPLETED),
}


async def load_rows(
    db: AsyncSession,
    *,
    scope: DashboardScope = "active",
    academic_year_id: UUID | None = None,
    semester: Semester | None = None,
    practice_type_id: UUID | None = None,
    faculty_id: UUID | None = None,
) -> list[dict[str, Any]]:
    """Har bir biriktirish uchun bitta qator: akademik kontekst + bugungacha foiz."""
    # Davomat jadvali bilan bir xil: o'tgan qolib ketgan kunlar avval qizil qilinadi
    # (global sinxron vaqt oralig'i bilan cheklangan — har so'rovda og'ir ish bo'lmaydi)
    await sync_missed_attendance_days(db)
    today = today_uzb()

    agg = (
        select(
            AttendanceDay.assignment_id.label("aid"),
            func.count()
            .filter(AttendanceDay.status == AttendanceDayStatus.GREEN, AttendanceDay.date <= today)
            .label("green_to_date"),
            func.count().filter(AttendanceDay.date <= today).label("records_to_date"),
        )
        .group_by(AttendanceDay.assignment_id)
        .subquery()
    )
    grp = aliased(Group)
    direction = aliased(Direction)
    faculty = aliased(Faculty)

    stmt = (
        select(
            PracticeAssignment.id.label("assignment_id"),
            PracticeAssignment.student_id,
            PracticeAssignment.start_date,
            PracticeAssignment.end_date,
            PracticeAssignment.required_weekdays,
            func.coalesce(PracticeAssignment.course, grp.course).label("course"),
            grp.id.label("group_id"),
            grp.name.label("group_name"),
            direction.id.label("direction_id"),
            direction.code.label("direction_code"),
            direction.name.label("direction_name"),
            faculty.id.label("faculty_id"),
            faculty.name.label("faculty_name"),
            func.coalesce(agg.c.green_to_date, 0).label("green_to_date"),
            func.coalesce(agg.c.records_to_date, 0).label("records_to_date"),
        )
        .select_from(PracticeAssignment)
        .join(Student, Student.id == PracticeAssignment.student_id)
        # Biriktirish paytidagi guruh (snapshot), bo'lmasa talabaning hozirgi guruhi
        .outerjoin(grp, grp.id == func.coalesce(PracticeAssignment.group_id, Student.group_id))
        .outerjoin(direction, direction.id == grp.direction_id)
        .outerjoin(faculty, faculty.id == direction.faculty_id)
        .outerjoin(agg, agg.c.aid == PracticeAssignment.id)
        .where(
            PracticeAssignment.status.in_(_SCOPE_STATUSES[scope]),
            PracticeAssignment.is_archived.is_(False),
        )
    )
    if academic_year_id:
        stmt = stmt.where(PracticeAssignment.academic_year_id == academic_year_id)
    if semester is not None:
        stmt = stmt.where(PracticeAssignment.semester == semester)
    if practice_type_id:
        stmt = stmt.where(PracticeAssignment.practice_type_id == practice_type_id)
    if faculty_id:
        stmt = stmt.where(direction.faculty_id == faculty_id)

    rows = [dict(r) for r in (await db.execute(stmt)).mappings().all()]
    for r in rows:
        r["expected_days"] = expected_days(
            r["start_date"], r["end_date"], r["required_weekdays"], upto=today
        )
        r["percent"] = compute_percent(
            green=r["green_to_date"],
            record_total=r["records_to_date"],
            start=r["start_date"],
            end=r["end_date"],
            weekdays=r["required_weekdays"],
            upto=today,
        )
    return rows


def _bucket(rows: list[dict[str, Any]], threshold: int) -> dict[str, Any]:
    measured = [r["percent"] for r in rows if r["percent"] is not None]
    return {
        "assignments": len(rows),
        "students": len({r["student_id"] for r in rows}),
        "measured": len(measured),
        "not_started": len(rows) - len(measured),
        # B varianti: oddiy o'rtacha (har bir talaba-amaliyot teng)
        "percent": round(sum(measured) / len(measured)) if measured else None,
        "below_threshold": sum(1 for p in measured if p < threshold),
        "green_days": sum(int(r["green_to_date"]) for r in rows),
        "expected_days": sum(int(r["expected_days"] or 0) for r in rows),
    }


def _group_by(
    rows: Iterable[dict[str, Any]],
    key: Callable[[dict[str, Any]], Any],
    meta: Callable[[dict[str, Any]], dict[str, Any]],
    threshold: int,
) -> list[dict[str, Any]]:
    buckets: dict[Any, list[dict[str, Any]]] = {}
    for r in rows:
        buckets.setdefault(key(r), []).append(r)
    out = [{**meta(items[0]), **_bucket(items, threshold)} for items in buckets.values()]
    return sorted(out, key=lambda b: (b.get("name") or "", b.get("course") or 0))


def build_dashboard(rows: list[dict[str, Any]], threshold: int = THRESHOLD) -> dict[str, Any]:
    """Biriktirish qatorlaridan kesimlar (DB'siz — test qilinadi)."""
    return {
        "threshold": threshold,
        "overall": _bucket(rows, threshold),
        "faculties": _group_by(
            rows,
            lambda r: r["faculty_id"],
            lambda r: {"id": r["faculty_id"], "name": r["faculty_name"]},
            threshold,
        ),
        "directions": _group_by(
            rows,
            lambda r: r["direction_id"],
            lambda r: {
                "id": r["direction_id"],
                "name": r["direction_name"],
                "code": r["direction_code"],
                "faculty_name": r["faculty_name"],
            },
            threshold,
        ),
        "groups": _group_by(
            rows,
            lambda r: r["group_id"],
            lambda r: {
                "id": r["group_id"],
                "name": r["group_name"],
                "course": r["course"],
                "faculty_name": r["faculty_name"],
                "direction_name": r["direction_name"],
            },
            threshold,
        ),
        "courses": sorted(
            _group_by(
                rows,
                lambda r: r["course"],
                lambda r: {"id": None, "name": None, "course": r["course"]},
                threshold,
            ),
            key=lambda b: (b["course"] is None, b["course"] or 0),
        ),
    }


async def dashboard(db: AsyncSession, **filters: Any) -> dict[str, Any]:
    # Chegara — Sozlamalar → Davomat nazorati (ogohlantirishlar bilan bir xil qiymat)
    _, threshold = settings_svc.attendance_control(await settings_svc.ensure_settings(db))
    return build_dashboard(await load_rows(db, **filters), threshold)
