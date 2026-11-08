"""Asosiy administrator (ROOT) himoyasi + users.created_by_id (TZ item 10)

Additive: faqat yangi ustunlar qo'shadi, mavjud ma'lumotlarni o'chirmaydi.
Eng eski super_admin ROOT deb belgilanadi (asosiy administrator).

Revision ID: c2d4e6f8a0b2
Revises: b1c2d3e4f5a6
Create Date: 2026-11-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c2d4e6f8a0b2"
down_revision: str | Sequence[str] | None = "b1c2d3e4f5a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "is_root",
            sa.Boolean(),
            server_default="false",
            nullable=False,
            comment="Asosiy administrator — himoyalangan, boshqaruv interfeysidan o'chirilmaydi",
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "created_by_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="Ushbu foydalanuvchini yaratgan admin",
        ),
    )
    op.create_foreign_key(
        op.f("fk_users_created_by_id_users"),
        "users",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_users_is_root"), "users", ["is_root"])
    # Eng eski super_admin — asosiy administrator (ROOT). Mavjud bo'lmasa, hech narsa.
    op.execute(
        """
        UPDATE users SET is_root = true
        WHERE id = (
            SELECT id FROM users
            WHERE role = 'super_admin'
            ORDER BY created_at ASC
            LIMIT 1
        )
        """
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_users_is_root"), table_name="users")
    op.drop_constraint(op.f("fk_users_created_by_id_users"), "users", type_="foreignkey")
    op.drop_column("users", "created_by_id")
    op.drop_column("users", "is_root")
