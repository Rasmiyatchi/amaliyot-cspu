"""Soxta GPS kuzatuvi: o'lchovlar tavsifi, belgilar, "shubhasiz" belgisi (2026-12-11)

Additive va xavfsiz — mavjud ma'lumot o'zgarmaydi, hech narsa bloklanmaydi:
- attendance_events.geo_meta (NULL) — telefon yuborgan GPS o'lchovlari seriyasining qisqa
  tavsifi (soni, tarqalishi, aniqliklar xilma-xilligi ...).
- attendance_events.risk_flags (NULL) — seriyadan chiqqan belgilar ("frozen_series" ...).
- ix_attendance_events_assignment_point — bir xil nuqta takrorini tez topish uchun.
- attendance_days.geo_dismissed_at / geo_dismissed_by_id (NULL) — super admin shubhani
  olib tashlagani ("Shubhali davomatlar" sahifasi).

Revision ID: c6e8a0b2d4f7
Revises: b4d6f8a0c2e5
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c6e8a0b2d4f7"
down_revision: str | Sequence[str] | None = "b4d6f8a0c2e5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "attendance_events",
        sa.Column("geo_meta", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "attendance_events",
        sa.Column("risk_flags", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.create_index(
        "ix_attendance_events_assignment_point",
        "attendance_events",
        ["assignment_id", "lat", "lng"],
    )
    op.add_column(
        "attendance_days",
        sa.Column("geo_dismissed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "attendance_days",
        sa.Column("geo_dismissed_by_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_attendance_days_geo_dismissed_by_id_users",
        "attendance_days",
        "users",
        ["geo_dismissed_by_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_attendance_days_geo_dismissed_by_id_users", "attendance_days", type_="foreignkey"
    )
    op.drop_column("attendance_days", "geo_dismissed_by_id")
    op.drop_column("attendance_days", "geo_dismissed_at")
    op.drop_index("ix_attendance_events_assignment_point", table_name="attendance_events")
    op.drop_column("attendance_events", "risk_flags")
    op.drop_column("attendance_events", "geo_meta")
