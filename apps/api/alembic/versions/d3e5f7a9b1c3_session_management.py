"""Sessiya boshqaruvi — refresh_tokens.session_id + last_used_at (TZ item 11)

Additive: yangi ustunlar qo'shadi. Mavjud tokenlar uchun session_id = id (har biri
o'z sessiyasi deb olinadi). Eski access tokenlarda `sid` yo'q — ular muddati
tugaguncha ishlaydi (deploy'da hech kim chiqib ketmaydi).

Revision ID: d3e5f7a9b1c3
Revises: c2d4e6f8a0b2
Create Date: 2026-11-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d3e5f7a9b1c3"
down_revision: str | Sequence[str] | None = "c2d4e6f8a0b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "refresh_tokens",
        sa.Column("session_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "refresh_tokens",
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        op.f("ix_refresh_tokens_session_id"), "refresh_tokens", ["session_id"]
    )
    # Mavjud tokenlar: har biri o'z sessiyasi
    op.execute("UPDATE refresh_tokens SET session_id = id WHERE session_id IS NULL")


def downgrade() -> None:
    op.drop_index(op.f("ix_refresh_tokens_session_id"), table_name="refresh_tokens")
    op.drop_column("refresh_tokens", "last_used_at")
    op.drop_column("refresh_tokens", "session_id")
