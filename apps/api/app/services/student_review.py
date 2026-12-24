"""Talaba statusi va 2-OTM: ko'rib chiqiladigan biriktirishlar, ommaviy belgilash (2026-12-24).

Status «O'qiyapti»dan boshqaga o'tsa yoki talaba 2-OTM deb belgilansa, uning hali tugamagan
(qoralama/faol) biriktirishlari AVTOMATIK bekor qilinmaydi: admin ro'yxatni ko'radi va kerakligini
sabab bilan bekor qiladi. Yakunlangan biriktirish va baholar tegilmaydi.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.academic import Direction, Group
from app.models.enums import AssignmentStatus
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.student import Student
from app.models.user import User
from app.services.scoping import is_faculty_scoped
from app.services.student_eligibility import OPEN_ASSIGNMENT_STATUSES, ineligible_expr

#: Bir so'rovda ko'pi bilan — xato bilan butun fakultetni bir bosishda o'zgartirib yubormaslik
MAX_STUDENTS = 2000


def _scoped(stmt: Any, user: User) -> Any:
    """Fakultet admini faqat o'z fakulteti talabalari (guruh → yo'nalish → fakultet)."""
    if is_faculty_scoped(user):
        stmt = stmt.where(
            Student.group_id.in_(
                select(Group.id)
                .join(Direction, Direction.id == Group.direction_id)
                .where(Direction.faculty_id == user.faculty_id)
            )
        )
    return stmt


async def list_stale(
    db: AsyncSession, user: User, student_ids: list[UUID] | None = None
) -> list[dict[str, Any]]:
    """O'qimayotgan yoki 2-OTM, lekin hali tugamagan biriktirishi bor talabalar."""
    stmt = (
        select(
            Student.id.label("student_id"),
            User.last_name,
            User.first_name,
            User.middle_name,
            Student.hemis_id,
            Student.status,
            Student.practice_exempt,
            Group.name.label("group_name"),
            PracticeAssignment.id.label("assignment_id"),
            PracticeAssignment.status.label("assignment_status"),
            PracticeAssignment.start_date,
            PracticeAssignment.end_date,
            PracticeType.name.label("practice_type_name"),
        )
        .join(User, User.id == Student.user_id)
        .outerjoin(Group, Group.id == Student.group_id)
        .join(PracticeAssignment, PracticeAssignment.student_id == Student.id)
        .join(PracticeType, PracticeType.id == PracticeAssignment.practice_type_id)
        .where(ineligible_expr(), PracticeAssignment.status.in_(OPEN_ASSIGNMENT_STATUSES))
        .order_by(Group.name, User.last_name, User.first_name, PracticeAssignment.start_date)
    )
    if student_ids:
        stmt = stmt.where(Student.id.in_(student_ids))
    stmt = _scoped(stmt, user)

    out: dict[UUID, dict[str, Any]] = {}
    for r in (await db.execute(stmt)).mappings():
        item = out.get(r["student_id"])
        if item is None:
            name = " ".join(p for p in (r["last_name"], r["first_name"], r["middle_name"]) if p)
            item = out[r["student_id"]] = {
                "student_id": r["student_id"],
                "full_name": name,
                "hemis_id": r["hemis_id"],
                "group_name": r["group_name"],
                "status": r["status"],
                "practice_exempt": r["practice_exempt"],
                "assignments": [],
            }
        item["assignments"].append(
            {
                "id": r["assignment_id"],
                "status": r["assignment_status"],
                "practice_type_name": r["practice_type_name"],
                "start_date": r["start_date"],
                "end_date": r["end_date"],
            }
        )
    return list(out.values())


async def cancel_stale(
    db: AsyncSession, user: User, student_ids: list[UUID], reason: str
) -> tuple[list[UUID], list[UUID]]:
    """Faqat o'qimayotgan / 2-OTM talabalarning qoralama va faol biriktirishlari bekor qilinadi.

    Qaytaradi: (bekor qilingan biriktirishlar, ularning talabalari). Commit chaqiruvchida.
    """
    stmt = (
        select(PracticeAssignment.id, PracticeAssignment.student_id)
        .join(Student, Student.id == PracticeAssignment.student_id)
        .where(
            Student.id.in_(student_ids),
            ineligible_expr(),
            PracticeAssignment.status.in_(OPEN_ASSIGNMENT_STATUSES),
        )
    )
    rows = (await db.execute(_scoped(stmt, user))).all()
    if not rows:
        return [], []
    ids = [r[0] for r in rows]
    await db.execute(
        update(PracticeAssignment)
        .where(PracticeAssignment.id.in_(ids))
        .values(
            status=AssignmentStatus.CANCELLED,
            cancelled_at=datetime.now(UTC),
            cancelled_reason=reason,
        )
        .execution_options(synchronize_session=False)
    )
    return ids, sorted({r[1] for r in rows}, key=str)


async def set_practice_exempt(
    db: AsyncSession,
    user: User,
    *,
    value: bool,
    student_ids: list[UUID] | None = None,
    group_ids: list[UUID] | None = None,
) -> list[UUID]:
    """2-OTM belgisini ommaviy qo'yish/olib tashlash. Haqiqatan o'zgarganlar qaytadi."""
    stmt = select(Student.id).where(Student.practice_exempt.is_not(value))
    if student_ids and group_ids:
        stmt = stmt.where(Student.id.in_(student_ids) | Student.group_id.in_(group_ids))
    elif student_ids:
        stmt = stmt.where(Student.id.in_(student_ids))
    elif group_ids:
        stmt = stmt.where(Student.group_id.in_(group_ids))
    else:
        return []
    ids = list((await db.execute(_scoped(stmt, user).limit(MAX_STUDENTS + 1))).scalars())
    if len(ids) > MAX_STUDENTS:
        raise ValueError(f"Bir so'rovda ko'pi bilan {MAX_STUDENTS} ta talaba — toraytiring")
    if ids:
        await db.execute(
            update(Student)
            .where(Student.id.in_(ids))
            .values(practice_exempt=value)
            .execution_options(synchronize_session=False)
        )
    return ids
