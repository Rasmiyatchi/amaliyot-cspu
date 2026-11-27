"""Topshiriq shabloniga umumiy deadline — task_templates.due_date (2026-11-27)

Additive va xavfsiz: bitta bo'sh (NULL) ustun qo'shiladi, mavjud ma'lumotlarga tegilmaydi.
Talabaga alohida qo'yilgan deadline (tasks.due_date) o'zgarmaydi va doim ustun turadi.

Revision ID: a7c9e1f3b5d7
Revises: f9e8d7c6b5a4
Create Date: 2026-11-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7c9e1f3b5d7"
down_revision: str | Sequence[str] | None = "f9e8d7c6b5a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "task_templates",
        sa.Column(
            "due_date",
            sa.Date(),
            nullable=True,
            comment="Umumiy deadline (individual Task.due_date ustun turadi)",
        ),
    )


def downgrade() -> None:
    op.drop_column("task_templates", "due_date")
