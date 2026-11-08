"""StudentDailyHours service — talaba uchun per-sana soat majburiyati (TZ item 5)."""

from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.student_daily_hours import StudentDailyHours


async def list_for_student(db: AsyncSession, student_id: UUID) -> list[StudentDailyHours]:
    rows = (
        (
            await db.execute(
                select(StudentDailyHours)
                .where(StudentDailyHours.student_id == student_id)
                .order_by(StudentDailyHours.date.desc())
            )
        )
        .scalars()
        .all()
    )
    return list(rows)


async def set_for_date(
    db: AsyncSession,
    student_id: UUID,
    day: date,
    required_minutes: int,
    note: str | None,
    created_by_id: UUID,
) -> StudentDailyHours:
    """Upsert — shu (talaba, sana) mavjud bo'lsa yangilaydi, aks holda yaratadi."""
    existing = (
        await db.execute(
            select(StudentDailyHours).where(
                StudentDailyHours.student_id == student_id,
                StudentDailyHours.date == day,
            )
        )
    ).scalar_one_or_none()
    if existing:
        existing.required_minutes = required_minutes
        existing.note = note
        row = existing
    else:
        row = StudentDailyHours(
            student_id=student_id,
            date=day,
            required_minutes=required_minutes,
            note=note,
            created_by_id=created_by_id,
        )
        db.add(row)
    # Commit endpoint tomonidan (audit bilan atomar) qilinadi.
    await db.flush()
    await db.refresh(row)
    return row


async def delete_for_date(db: AsyncSession, student_id: UUID, day: date) -> bool:
    existing = (
        await db.execute(
            select(StudentDailyHours).where(
                StudentDailyHours.student_id == student_id,
                StudentDailyHours.date == day,
            )
        )
    ).scalar_one_or_none()
    if not existing:
        return False
    await db.delete(existing)
    await db.flush()
    return True
