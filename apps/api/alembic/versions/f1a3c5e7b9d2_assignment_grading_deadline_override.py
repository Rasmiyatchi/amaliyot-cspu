"""Rahbar baholash muddatini Super Admin uzaytirishi: practice_assignments.grading_deadline_override (2026-12-23)

Additive — faqat yangi nullable ustun, standart qiymatsiz; mavjud qatorlarga tegilmaydi.
Bo'sh bo'lsa muddat sozlamadan hisoblanadi (`services/grading_lock.py`).

Revision ID: f1a3c5e7b9d2
Revises: e8b0c2d4f6a1
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f1a3c5e7b9d2"
down_revision: str | Sequence[str] | None = "e8b0c2d4f6a1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "practice_assignments",
        sa.Column(
            "grading_deadline_override",
            sa.Date(),
            nullable=True,
            comment="Super Admin uzaytirgan baholash muddati (bo'sh — sozlamadan)",
        ),
    )


def downgrade() -> None:
    op.drop_column("practice_assignments", "grading_deadline_override")
