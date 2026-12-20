"""Baholanmagan (tekshiruvni kutayotgan) ishlar ro'yxati — TZ 2026-10, 2-bo'lim.

Bosh sahifa va monitoringdagi "baholanmagan topshiriqlar" soni ustiga bosilganda aynan qaysi
talabaning qaysi ishi kutayotgani ko'rinadi: F.I.Sh., guruh, fakultet, ish nomi, mas'ul
amaliyot rahbari, yuborilgan vaqt. Fakultet admini faqat o'z fakultetini ko'radi.

2026-11-26: kengaytirilgan filtrlar (yo'nalish, kurs, tur, supervizor, o'quv yili, semestr,
sana oralig'i), qidiruv (ism ikkala tartibda, ish nomi, supervizor, guruh), saralash.
Standart holatda faqat FAOL (qoralama/jarayonda, arxivlanmagan) biriktirishlar ishlari
ko'rinadi — bekor qilingan biriktirish ishini hech kim baholamaydi va u ro'yxatda abadiy
qolib ketardi. Bosh sahifadagi son ham shu qoida bilan hisoblanadi (`pending_counts`).
"""

from datetime import date, datetime, time, timedelta
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.clock import UZB_TZ
from app.models.academic import Direction, Faculty, Group
from app.models.enums import AssignmentStatus, JournalStatus, Semester, TaskStatus
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.student import Student
from app.models.supervisor import Supervisor
from app.models.task import JournalEntry, LessonAnalysis, Task, TaskTemplate
from app.models.user import User
from app.services.search_utils import escape_like, like_pattern, normalized_col

PendingKind = Literal["tasks", "journals", "analyses"]
#: "active" — faqat faol biriktirishlar (standart); "active_completed" — faol va yakunlangan,
#: arxivlanmagan (monitoring qamrovi, 2026-12-20); "all" — bekor qilingan/arxivlanganlar ham
PendingScope = Literal["active", "active_completed", "all"]
PendingSort = Literal["oldest", "newest"]

#: Baholash kutilayotgan biriktirish holatlari (yakunlangan/bekor qilinganlar emas)
ACTIVE_ASSIGNMENT_STATUSES = (AssignmentStatus.DRAFT, AssignmentStatus.ACTIVE)
#: Monitoring qamrovi: faol yoki yakunlangan (qoralama va bekor qilingan emas)
ACTIVE_COMPLETED_STATUSES = (AssignmentStatus.ACTIVE, AssignmentStatus.COMPLETED)

_StudentUser = aliased(User)
_SupervisorUser = aliased(User)


def active_assignment_clause() -> ColumnElement[bool]:
    """Faol biriktirish: qoralama yoki jarayonda va arxivlanmagan."""
    return and_(
        PracticeAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
        PracticeAssignment.is_archived.is_(False),
    )


def _course_col() -> Any:
    """Biriktirish paytidagi kurs (snapshot), bo'lmasa guruh kursi."""
    return func.coalesce(PracticeAssignment.course, Group.course)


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
        _course_col().label("course"),
        Direction.name.label("direction_name"),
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


def _base(kind: PendingKind) -> tuple[Select[Any], Any, Any]:
    """Qaytaradi: (so'rov, ish nomi ustuni, yuborilgan vaqt ustuni) — filtr/saralash uchun."""
    if kind == "tasks":
        title_col: Any = TaskTemplate.title
        submitted_col: Any = Task.submitted_at
        stmt = (
            select(
                Task.id.label("id"),
                title_col.label("title"),
                submitted_col.label("submitted_at"),
                *_context_columns(),
            )
            .join(TaskTemplate, TaskTemplate.id == Task.template_id)
            .where(Task.status == TaskStatus.SUBMITTED)
        )
        return _add_context(stmt, Task.assignment_id), title_col, submitted_col
    if kind == "journals":
        title_col = func.to_char(JournalEntry.date, "YYYY-MM-DD")
        submitted_col = JournalEntry.updated_at
        stmt = select(
            JournalEntry.id.label("id"),
            title_col.label("title"),
            submitted_col.label("submitted_at"),
            *_context_columns(),
        ).where(JournalEntry.status == JournalStatus.SUBMITTED)
        return _add_context(stmt, JournalEntry.assignment_id), title_col, submitted_col
    title_col = LessonAnalysis.subject
    submitted_col = LessonAnalysis.updated_at
    stmt = select(
        LessonAnalysis.id.label("id"),
        title_col.label("title"),
        submitted_col.label("submitted_at"),
        *_context_columns(),
    ).where(LessonAnalysis.status == JournalStatus.SUBMITTED)
    return _add_context(stmt, LessonAnalysis.assignment_id), title_col, submitted_col


def _uzb_day_start(d: date) -> datetime:
    """Toshkent vaqti bo'yicha kun boshi (timezone-aware)."""
    return datetime.combine(d, time.min, tzinfo=UZB_TZ)


def search_clause(search: str, title_col: Any) -> ColumnElement[bool]:
    """Qidiruv: talaba F.I.Sh. (ikkala tartibda), HEMIS ID, ish nomi, supervizor, guruh.
    Apostroflar va katta-kichik harf farqsiz (search_utils)."""
    pattern = like_pattern(search)
    raw = f"%{escape_like(search.strip())}%"

    def norm_like(col: Any) -> Any:
        return normalized_col(col).like(pattern, escape="\\")

    return or_(
        norm_like(func.concat(_StudentUser.last_name, " ", _StudentUser.first_name)),
        norm_like(func.concat(_StudentUser.first_name, " ", _StudentUser.last_name)),
        Student.hemis_id.like(raw, escape="\\"),
        norm_like(title_col),
        norm_like(func.concat(_SupervisorUser.last_name, " ", _SupervisorUser.first_name)),
        norm_like(func.concat(_SupervisorUser.first_name, " ", _SupervisorUser.last_name)),
        norm_like(Group.name),
    )


def apply_filters(
    stmt: Select[Any],
    *,
    title_col: Any,
    submitted_col: Any,
    faculty_id: UUID | None = None,
    direction_id: UUID | None = None,
    group_id: UUID | None = None,
    course: int | None = None,
    practice_type_id: UUID | None = None,
    supervisor_id: UUID | None = None,
    academic_year_id: UUID | None = None,
    semester: Semester | None = None,
    submitted_from: date | None = None,
    submitted_to: date | None = None,
    scope: PendingScope = "active",
    search: str | None = None,
) -> Select[Any]:
    if scope == "active":
        stmt = stmt.where(active_assignment_clause())
    elif scope == "active_completed":
        stmt = stmt.where(
            PracticeAssignment.status.in_(ACTIVE_COMPLETED_STATUSES),
            PracticeAssignment.is_archived.is_(False),
        )
    if faculty_id:
        stmt = stmt.where(Direction.faculty_id == faculty_id)
    if direction_id:
        stmt = stmt.where(Group.direction_id == direction_id)
    if group_id:
        stmt = stmt.where(Group.id == group_id)
    if course is not None:
        stmt = stmt.where(_course_col() == course)
    if practice_type_id:
        stmt = stmt.where(PracticeAssignment.practice_type_id == practice_type_id)
    if supervisor_id:
        stmt = stmt.where(PracticeAssignment.supervisor_id == supervisor_id)
    if academic_year_id:
        stmt = stmt.where(PracticeAssignment.academic_year_id == academic_year_id)
    if semester is not None:
        stmt = stmt.where(PracticeAssignment.semester == semester)
    # Sana oralig'i — Toshkent kunlari bo'yicha, "gacha" kuni ham kiradi
    if submitted_from:
        stmt = stmt.where(submitted_col >= _uzb_day_start(submitted_from))
    if submitted_to:
        stmt = stmt.where(submitted_col < _uzb_day_start(submitted_to + timedelta(days=1)))
    if search and search.strip():
        stmt = stmt.where(search_clause(search, title_col))
    return stmt


async def list_pending(
    db: AsyncSession,
    *,
    kind: PendingKind,
    offset: int,
    limit: int,
    faculty_id: UUID | None = None,
    direction_id: UUID | None = None,
    group_id: UUID | None = None,
    course: int | None = None,
    practice_type_id: UUID | None = None,
    supervisor_id: UUID | None = None,
    academic_year_id: UUID | None = None,
    semester: Semester | None = None,
    submitted_from: date | None = None,
    submitted_to: date | None = None,
    scope: PendingScope = "active",
    sort: PendingSort = "oldest",
    search: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    stmt, title_col, submitted_col = _base(kind)
    stmt = apply_filters(
        stmt,
        title_col=title_col,
        submitted_col=submitted_col,
        faculty_id=faculty_id,
        direction_id=direction_id,
        group_id=group_id,
        course=course,
        practice_type_id=practice_type_id,
        supervisor_id=supervisor_id,
        academic_year_id=academic_year_id,
        semester=semester,
        submitted_from=submitted_from,
        submitted_to=submitted_to,
        scope=scope,
        search=search,
    )
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    # Eng uzoq kutayotgan ish birinchi (standart); vaqti yo'q yozuvlar oxirida
    order = submitted_col.asc() if sort == "oldest" else submitted_col.desc()
    rows = (
        (
            await db.execute(
                stmt.order_by(order.nulls_last(), _StudentUser.last_name)
                .offset(offset)
                .limit(limit)
            )
        )
        .mappings()
        .all()
    )
    return [{"kind": kind, **dict(r)} for r in rows], int(total)


async def pending_counts(db: AsyncSession) -> dict[str, int]:
    """Bosh sahifa uchun: faol biriktirishlardagi baholanmagan ishlar soni (ro'yxat bilan bir
    xil qoida — `scope="active"`)."""
    sources: tuple[tuple[str, Any, Any], ...] = (
        ("tasks", Task, TaskStatus.SUBMITTED),
        ("journals", JournalEntry, JournalStatus.SUBMITTED),
        ("analyses", LessonAnalysis, JournalStatus.SUBMITTED),
    )
    out: dict[str, int] = {}
    for key, model, submitted in sources:
        stmt = (
            select(func.count(model.id))
            .join(PracticeAssignment, PracticeAssignment.id == model.assignment_id)
            .where(model.status == submitted, active_assignment_clause())
        )
        out[key] = int((await db.execute(stmt)).scalar_one())
    return out
