"""Audit jurnal yozuvini UIda yashirish — audit_log_hidden (owner so'rovi / item 10)

Additive: yangi jadval. Audit jurnali o'zi append-only bo'lib qoladi (hech narsa
o'chmaydi); bu jadval faqat qaysi yozuvlar UIda yashiringanini belgilaydi.

Revision ID: e4f6a8b0c2d4
Revises: d3e5f7a9b1c3
Create Date: 2026-11-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e4f6a8b0c2d4"
down_revision: str | Sequence[str] | None = "d3e5f7a9b1c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_log_hidden",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("audit_log_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("hidden_by_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["hidden_by_id"],
            ["users.id"],
            ondelete="SET NULL",
            name=op.f("fk_audit_log_hidden_hidden_by_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_log_hidden")),
    )
    op.create_index(
        op.f("ix_audit_log_hidden_audit_log_id"),
        "audit_log_hidden",
        ["audit_log_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_audit_log_hidden_audit_log_id"), table_name="audit_log_hidden")
    op.drop_table("audit_log_hidden")
