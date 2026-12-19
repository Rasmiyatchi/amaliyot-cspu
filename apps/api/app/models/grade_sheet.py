"""GradeSheet — amaliyot rahbari yuklab olgan baholash qaydnomasining QR tekshiruv yozuvi.

TZ 2026-12-17 (B bosqichi): har PDF yuklab olishda qog'ozdagi mazmunning xeshi hisoblanadi;
shu rahbarda shu xeshli yozuv bo'lsa — o'sha raqam va token qayta ishlatiladi, bo'lmasa yangi
yozuv. Ommaviy tekshiruv sahifasi (`/verify/q/{token}`) faqat `snapshot` dagi ma'lumotni
ko'rsatadi — ichki ID, telefon, email va talabaning to'liq ismi u yerda saqlanmaydi.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, Sequence, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDMixin

#: Hujjat raqami `Q-{YYYY}-{NNNNNN}` dagi tartib raqami (migratsiya yaratadi)
GRADE_SHEET_NUMBER_SEQ = Sequence("grade_sheet_number_seq", metadata=Base.metadata)


class GradeSheet(UUIDMixin, Base):
    __tablename__ = "grade_sheets"
    __table_args__ = (
        Index("ix_grade_sheets_supervisor_id_content_hash", "supervisor_id", "content_hash"),
    )

    number: Mapped[str] = mapped_column(String(20), unique=True, comment="Q-{YYYY}-{NNNNNN}")
    token: Mapped[str] = mapped_column(String(64), unique=True, comment="Ommaviy tekshiruv")

    # Rahbar yoki foydalanuvchi o'chirilsa ham bosilgan hujjat tekshirilaveradi:
    # bog'lanish NULL bo'ladi, ism esa `snapshot` da qoladi
    supervisor_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("supervisors.id", ondelete="SET NULL"), nullable=True
    )
    created_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    content_hash: Mapped[str] = mapped_column(
        String(64), comment="Qog'ozdagi mazmun kanonik JSON'ining SHA-256 xeshi"
    )
    snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB, comment="Ommaviy tekshiruv sahifasidagi ma'lumot"
    )
    filters: Mapped[dict[str, Any]] = mapped_column(
        JSONB, comment="academic_year_id, semester, assignment_id"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
    )

    def __repr__(self) -> str:
        return f"<GradeSheet {self.number}>"
