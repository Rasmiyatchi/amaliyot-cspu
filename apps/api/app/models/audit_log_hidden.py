"""AuditLogHidden — audit jurnali yozuvini UIda yashirish (TZ item 10/owner so'rovi).

Audit jurnali append-only (PG trigger UPDATE/DELETE'ni bloklaydi), shuning uchun yozuvni
o'chirib bo'lmaydi va o'zgartirib bo'lmaydi. Buning o'rniga bu alohida jadval qaysi
yozuvlar UIda yashiringanini saqlaydi: ma'lumot DBda to'liq qoladi, oddiy ko'rinishdan
chiqariladi, faqat ROOT "yashirilganlarni ko'rsatish" orqali ko'radi. Yashirish amalining
o'zi ham audit jurnaliga yoziladi.

`audit_log_id` — audit_logs.id ga ishora (qattiq FK yo'q: append-only jadvalga bog'lanmaymiz;
audit yozuvlari hech qachon o'chmaydi, shuning uchun osib qolish xavfi yo'q).
"""

from uuid import UUID

from sqlalchemy import ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDMixin


class AuditLogHidden(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "audit_log_hidden"

    audit_log_id: Mapped[UUID] = mapped_column(unique=True, index=True)
    hidden_by_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
