"""Baholash qaydnomasi QR tekshiruvi: grade_sheets jadvali (2026-12-17)

Additive — mavjud jadval va ma'lumotlarga tegmaydi:
- grade_sheet_number_seq — hujjat raqami `Q-{YYYY}-{NNNNNN}` dagi tartib raqami.
- grade_sheets — amaliyot rahbari yuklab olgan qaydnomaning raqami, ommaviy tekshiruv tokeni,
  qog'ozdagi mazmun xeshi, ommaviy nusxasi (snapshot) va filtrlari. Rahbar yoki foydalanuvchi
  o'chirilsa bog'lanish NULL bo'ladi — bosilgan hujjat tekshirilaveradi.

Revision ID: d6f8b0c2e4a9
Revises: c6e8a0b2d4f7
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d6f8b0c2e4a9"
down_revision: str | Sequence[str] | None = "c6e8a0b2d4f7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(sa.schema.CreateSequence(sa.Sequence("grade_sheet_number_seq")))
    op.create_table(
        "grade_sheets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.String(length=20), nullable=False, comment="Q-{YYYY}-{NNNNNN}"),
        sa.Column("token", sa.String(length=64), nullable=False, comment="Ommaviy tekshiruv"),
        sa.Column("supervisor_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "content_hash",
            sa.String(length=64),
            nullable=False,
            comment="Qog'ozdagi mazmun kanonik JSON'ining SHA-256 xeshi",
        ),
        sa.Column(
            "snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="Ommaviy tekshiruv sahifasidagi ma'lumot",
        ),
        sa.Column(
            "filters",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="academic_year_id, semester, assignment_id",
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["supervisor_id"],
            ["supervisors.id"],
            ondelete="SET NULL",
            name=op.f("fk_grade_sheets_supervisor_id_supervisors"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            ondelete="SET NULL",
            name=op.f("fk_grade_sheets_created_by_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_grade_sheets")),
        sa.UniqueConstraint("number", name=op.f("uq_grade_sheets_number")),
        sa.UniqueConstraint("token", name=op.f("uq_grade_sheets_token")),
    )
    op.create_index(
        "ix_grade_sheets_supervisor_id_content_hash",
        "grade_sheets",
        ["supervisor_id", "content_hash"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_grade_sheets_supervisor_id_content_hash", table_name="grade_sheets")
    op.drop_table("grade_sheets")
    op.execute(sa.schema.DropSequence(sa.Sequence("grade_sheet_number_seq")))
