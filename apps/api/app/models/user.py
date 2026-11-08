"""User — auth identity model.

Talaba/supervizor/admin uchun umumiy — `role` maydoni farqni belgilaydi.
Profile detallari (Student, Supervisor) alohida jadvallarga ajratiladi keyingi bosqichlarda.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ARRAY, Boolean, DateTime, ForeignKey, String
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDMixin
from app.models.enums import UserRole


class User(UUIDMixin, TimestampMixin, Base):
    # Identity
    username: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        index=True,
        comment="Login uchun — HEMIS student_id yoki admin username",
    )
    email: Mapped[str | None] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=True,
    )
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255))

    # RBAC
    role: Mapped[UserRole] = mapped_column(
        SAEnum(UserRole, name="user_role", values_callable=lambda e: [m.value for m in e]),
        index=True,
    )

    # Status
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Asosiy administrator (ROOT) — yagona, maxsus himoyalangan (TZ item 10).
    # Oddiy super_admin ham ROOT'ni bloklay/o'chira/huquqini o'zgartira olmaydi.
    is_root: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
        index=True,
        comment="Asosiy administrator — himoyalangan, boshqaruv interfeysidan o'chirilmaydi",
    )
    # Ushbu hisobni kim yaratgani (admin yaratilganda). Eski yozuvlarda NULL —
    # noma'lum yaratuvchi uchun taxminiy qiymat kiritilmaydi.
    created_by_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="Ushbu foydalanuvchini yaratgan admin",
    )

    # Force change password on next login (avto-generatsiyalangan parol uchun)
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", index=True
    )

    # Qurilma bog'lash (asosan talaba uchun — bitta qurilmadan kirish)
    device_id: Mapped[str | None] = mapped_column(
        String(128), nullable=True, index=True, comment="Bog'langan qurilma fingerprint'i"
    )
    device_label: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="Qurilma tavsifi (user-agent)"
    )
    device_bound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    device_info: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Bog'langan qurilma tafsiloti: platforma, model, brauzer, ekran, vaqt zonasi, IP",
    )

    # Admin scoping & permissions
    faculty_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("faculties.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Fakultet bo'yicha cheklov",
    )
    permissions: Mapped[list[str]] = mapped_column(
        ARRAY(String(64)),
        default=list,
        server_default="{}",
        comment="Admin funksional ruxsatlari",
    )

    # Profile (umumiy maydonlar — rol-specific detallari Student/Supervisor da)
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    middle_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    @property
    def full_name(self) -> str:
        parts = [self.last_name, self.first_name]
        if self.middle_name:
            parts.append(self.middle_name)
        return " ".join(parts)

    def __repr__(self) -> str:
        return f"<User {self.username} ({self.role})>"
