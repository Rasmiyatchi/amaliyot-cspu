"""Qurilma bog'lash: HttpOnly cookie xeshi, kompyuter istisnosi, avto qayta bog'lash (2026-12-10)

Additive va xavfsiz — mavjud ma'lumot o'zgarmaydi:
- users.device_cookie_hash (NULL) + indeks — server bergan `dvc` cookie'ning SHA-256 xeshi;
  eski bog'langan talabalar keyingi login'da cookie oladi.
- students.allow_desktop_binding (false) — admin ruxsati bilan kompyuterga bog'lash.
- system_settings.device_auto_rebind_enabled / device_auto_rebind_ios (false) — xuddi shu
  telefon tanilsa avtomatik qayta bog'lash. Ikkalasi ham boshida o'chiq.

Revision ID: b4d6f8a0c2e5
Revises: a7c9e1f3b5d7
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b4d6f8a0c2e5"
down_revision: str | Sequence[str] | None = "a7c9e1f3b5d7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "device_cookie_hash",
            sa.String(length=64),
            nullable=True,
            comment="Server bergan qurilma cookie'si (dvc) SHA-256 xeshi",
        ),
    )
    op.create_index("ix_users_device_cookie_hash", "users", ["device_cookie_hash"])
    op.add_column(
        "students",
        sa.Column(
            "allow_desktop_binding",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
            comment="Admin ruxsati: profilni kompyuterga bog'lash mumkin",
        ),
    )
    op.add_column(
        "system_settings",
        sa.Column(
            "device_auto_rebind_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
            comment="Xuddi shu telefon tanilsa avtomatik qayta bog'lash",
        ),
    )
    op.add_column(
        "system_settings",
        sa.Column(
            "device_auto_rebind_ios",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
            comment="Avto qayta bog'lash iPhone (iOS) uchun ham",
        ),
    )


def downgrade() -> None:
    op.drop_column("system_settings", "device_auto_rebind_ios")
    op.drop_column("system_settings", "device_auto_rebind_enabled")
    op.drop_column("students", "allow_desktop_binding")
    op.drop_index("ix_users_device_cookie_hash", table_name="users")
    op.drop_column("users", "device_cookie_hash")
