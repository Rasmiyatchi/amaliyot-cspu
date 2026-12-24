"""2-OTM: saytda amaliyot o'tmaydigan talabalar — students.practice_exempt (2026-12-24)

Talaba faol (status «O'qiyapti» o'zgarmaydi), faqat amaliyotga biriktirilmaydi va
«biriktirilmagan» statistikasiga kirmaydi. Shartnomani (ariza orqali) olishi mumkin.

Additive: yangi ustun standart `false`. Bir martalik ma'lumot yangilanishi — HEMIS importidagi
qoida bilan bir xil: guruh nomida «2-otm» bo'lgan talabalar belgilanadi (admin istalgan payt
olib tashlay oladi). Biriktirishlarga tegilmaydi — faol biriktirishi borlarni admin o'zi
ko'rib bekor qiladi.

Revision ID: c9e1f3a5b7d2
Revises: b8d0f2a4c6e1
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c9e1f3a5b7d2"
down_revision: str | Sequence[str] | None = "b8d0f2a4c6e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "students",
        sa.Column(
            "practice_exempt",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
            comment="2-OTM: saytda amaliyot o'tmaydi (biriktirilmaydi)",
        ),
    )
    op.create_index("ix_students_practice_exempt", "students", ["practice_exempt"])
    # «MaxP logo (2-otm)-24/1» kabi guruhlar (services/student_eligibility.py bilan bir xil qoida)
    op.execute(
        r"""
        UPDATE students SET practice_exempt = true
        WHERE group_id IN (SELECT id FROM groups WHERE name ~* '2\s*-\s*otm')
        """
    )


def downgrade() -> None:
    op.drop_index("ix_students_practice_exempt", table_name="students")
    op.drop_column("students", "practice_exempt")
