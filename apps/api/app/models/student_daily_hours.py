"""StudentDailyHours — talaba uchun ma'lum sanaga individual soat majburiyati (TZ item 5).

Mavjud bo'lsa, o'sha kun uchun umumiy/individual sozlama o'rniga shu qiymat ishlatiladi
("ketish" / check-out gate). Boshqa kunlarning standart soati o'zgarmaydi; tarixiy
davomat yozuvlariga tegmaydi.
"""

from datetime import date
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, ForeignKey, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDMixin


class StudentDailyHours(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "student_daily_hours"
    __table_args__ = (
        UniqueConstraint("student_id", "date", name="uq_student_daily_hours_student_date"),
        CheckConstraint(
            "required_minutes BETWEEN 0 AND 720", name="required_minutes_range"
        ),
    )

    student_id: Mapped[UUID] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), index=True
    )
    date: Mapped[date] = mapped_column(Date, index=True)
    required_minutes: Mapped[int] = mapped_column(
        Integer, comment="Shu sana uchun majburiy amaliyot vaqti (daqiqa)"
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    def __repr__(self) -> str:
        return (
            f"<StudentDailyHours student={self.student_id} "
            f"date={self.date} min={self.required_minutes}>"
        )
