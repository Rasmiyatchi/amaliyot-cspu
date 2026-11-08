"""Talaba uchun per-sana soat majburiyati — student_daily_hours (TZ item 5)

Additive: faqat yangi jadval qo'shadi, mavjud ma'lumotlarga tegmaydi.

Revision ID: b1c2d3e4f5a6
Revises: a1d3f5b7c9e1
Create Date: 2026-11-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b1c2d3e4f5a6"
down_revision: str | Sequence[str] | None = "a1d3f5b7c9e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "student_daily_hours",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column(
            "required_minutes",
            sa.Integer(),
            nullable=False,
            comment="Shu sana uchun majburiy amaliyot vaqti (daqiqa)",
        ),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["student_id"],
            ["students.id"],
            ondelete="CASCADE",
            name=op.f("fk_student_daily_hours_student_id_students"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            ondelete="SET NULL",
            name=op.f("fk_student_daily_hours_created_by_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_student_daily_hours")),
        sa.UniqueConstraint("student_id", "date", name="uq_student_daily_hours_student_date"),
        sa.CheckConstraint(
            "required_minutes BETWEEN 0 AND 720",
            name=op.f("ck_student_daily_hours_required_minutes_range"),
        ),
    )
    op.create_index(
        op.f("ix_student_daily_hours_student_id"), "student_daily_hours", ["student_id"]
    )
    op.create_index(op.f("ix_student_daily_hours_date"), "student_daily_hours", ["date"])


def downgrade() -> None:
    op.drop_index(op.f("ix_student_daily_hours_date"), table_name="student_daily_hours")
    op.drop_index(op.f("ix_student_daily_hours_student_id"), table_name="student_daily_hours")
    op.drop_table("student_daily_hours")
