"""Topshiriq deadline qulfi: Super Admin talabaga yuklashni qayta ochadi —
practice_assignments.task_deadline_extension (2026-12-23)

Additive — faqat yangi nullable ustun, standart qiymatsiz; mavjud qatorlarga tegilmaydi.
Bo'sh bo'lsa topshiriq deadline'i o'tgach talaba yuklay olmaydi (`services/task.py`).

Revision ID: b8d0f2a4c6e1
Revises: a7c9e1b3d5f2
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b8d0f2a4c6e1"
down_revision: str | Sequence[str] | None = "a7c9e1b3d5f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "practice_assignments",
        sa.Column(
            "task_deadline_extension",
            sa.Date(),
            nullable=True,
            comment="Super Admin: muddati o'tgan topshiriqlarni shu sanagacha yuklash mumkin",
        ),
    )


def downgrade() -> None:
    op.drop_column("practice_assignments", "task_deadline_extension")
