"""Yakuniy hisobot fayllari tarixi: final_reports.previous_files (2026-12-19)

Additive — faqat yangi nullable ustun, standart qiymatsiz; mavjud qatorlarga tegilmaydi.
Talaba qayta yuklaganda almashtirilgan eski fayl yozuvi shu ro'yxat oxiriga qo'shiladi
(diskdagi fayl o'chirilmaydi).

Revision ID: e8b0c2d4f6a1
Revises: d6f8b0c2e4a9
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e8b0c2d4f6a1"
down_revision: str | Sequence[str] | None = "d6f8b0c2e4a9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "final_reports",
        sa.Column(
            "previous_files",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Almashtirilgan oldingi fayllar tarixi (eski fayllar o'chirilmaydi)",
        ),
    )


def downgrade() -> None:
    op.drop_column("final_reports", "previous_files")
