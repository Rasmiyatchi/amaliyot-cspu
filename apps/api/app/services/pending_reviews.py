"""Baholanmagan (tekshiruvni kutayotgan) ishlar ro'yxati — TZ 2026-10, 2-bo'lim.

Bosh sahifa va monitoringdagi "baholanmagan topshiriqlar" soni ustiga bosilganda aynan qaysi
talabaning qaysi ishi kutayotgani ko'rinadi: F.I.Sh., guruh, fakultet, ish nomi, mas'ul
amaliyot rahbari, yuborilgan vaqt. Fakultet admini faqat o'z fakultetini ko'radi.
"""

from typing import Any, Literal
from uuid import UUID

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.academic import Direction, Faculty, Group
from app.models.enums import JournalStatus, TaskStatus
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.student import Student
from app.models.supervisor import Supervisor
from app.models.task import JournalEntry, LessonAnalysis, Task, TaskTemplate
from app.models.user import User
from app.services.search_utils import like_pattern, normalized_col

PendingKind = Literal["tasks", "journals", "analyses"]

_StudentUser = aliased(User)
_SupervisorUser = aliased(User)


def _context_columns() -> list[Any]:
    """Har ishga biriktiriladigan umumiy kontekst: talaba, guruh, fakultet, tur, rahbar."""
    return [
        PracticeAssignment.id.label("assignment_id"),
        Student.id.label("student_id"),
        Student.hemis_id.label("student_hemis_id"),
        func.concat(
            func.coalesce(_StudentUser.last_name, ""),
            " ",
            func.coalesce(_StudentUser.first_name, ""),
        ).label("student_full_name"),
        Group.name.label("group_name"),
        Faculty.name.label("faculty_name"),
        PracticeType.name.label("practice_type_name"),
        func.concat(
            func.coalesce(_SupervisorUser.last_name, ""),
            " ",
            func.coalesce(_SupervisorUser.first_name, ""),
        ).label("supervisor_full_name"),
    ]


def _add_context(stmt: Select[Any], assignment_col: Any) -> Select[Any]:
    """Ish → biriktirish → talaba/guruh/fakultet/tur/rahbar bog'lanishlari (barcha kind bir xil)."""
    return (
        stmt.join(PracticeAssignment, PracticeAssignment.id == assignment_col)
        .join(Student, Student.id == PracticeAssignment.student_id)
        .join(_StudentUser, _StudentUser.id == Student.user_id)
        .outerjoin(Group, Group.id == func.coalesce(PracticeAssignment.group_id, Student.group_id))
        .outerjoin(Direction, Direction.id == Group.direction_id)
        .outerjoin(Faculty, Faculty.id == Direction.faculty_id)
        .join(PracticeType, PracticeType.id == PracticeAssignment.practice_type_id)
        .outerjoin(Supervisor, Supervisor.id == PracticeAssignment.supervisor_id)
        .outerjoin(_SupervisorUser, _SupervisorUser.id == Supervisor.user_id)
    )


def _base(kind: PendingKind) -> Select[Any]:
    if kind == "tasks":
        stmt = (
            select(
                Task.id.label("id"),
                TaskTemplate.title.label("title"),
                Task.submitted_at.label("submitted_at"),
                *_context_columns(),
            )
            .join(TaskTemplate, TaskTemplate.id == Task.template_id)
            .where(Task.status == TaskStatus.SUBMITTED)
        )
        return _add_context(stmt, Task.assignment_id)
    if kind == "journals":
        stmt = select(
            JournalEntry.id.label("id"),
            func.to_char(JournalEntry.date, "YYYY-MM-DD").label("title"),
            JournalEntry.updated_at.label("submitted_at"),
            *_context_columns(),
        ).where(JournalEntry.status == JournalStatus.SUBMITTED)
        return _add_context(stmt, JournalEntry.assignment_id)
    stmt = select(
        LessonAnalysis.id.label("id"),
        LessonAnalysis.subject.label("title"),
        LessonAnalysis.updated_at.label("submitted_at"),
        *_context_columns(),
    ).where(LessonAnalysis.status == JournalStatus.SUBMITTED)
    return _add_context(stmt, LessonAnalysis.assignment_id)


async def list_pending(
    db: AsyncSession,
    *,
    kind: PendingKind,
    offset: int,
    limit: int,
    faculty_id: UUID | None = None,
    group_id: UUID | None = None,
    search: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    stmt = _base(kind)
    if faculty_id:
        stmt = stmt.where(Direction.faculty_id == faculty_id)
    if group_id:
        stmt = stmt.where(Group.id == group_id)
    if search and search.strip():
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                normalized_col(
                    func.concat(_StudentUser.last_name, " ", _StudentUser.first_name)
                ).like(pattern, escape="\\"),
                Student.hemis_id.like(f"%{search.strip()}%"),
            )
        )
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        (
            await db.execute(
                stmt.order_by(func.coalesce(stmt.selected_columns.submitted_at, func.now()).asc())
                .offset(offset)
                .limit(limit)
            )
        )
        .mappings()
        .all()
    )
    return [{"kind": kind, **dict(r)} for r in rows], int(total)
