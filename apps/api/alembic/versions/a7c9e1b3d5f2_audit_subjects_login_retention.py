"""Audit jurnali: ta'sirlangan talabalar (Tarix) va kirish yozuvlarini 12 oy saqlash (2026-12-23)

- `audit_logs.subject_student_ids UUID[]` + GIN indeks — talaba «Tarix»i uchun;
- append-only trigger: faqat 12 oydan eski `login` / `login_failed` yozuvlarini o'chirishga
  ruxsat beradi (ilova har kuni tozalaydi); boshqa yozuvlar avvalgidek o'chirilmaydi va
  tahrirlanmaydi.

Revision ID: a7c9e1b3d5f2
Revises: f1a3c5e7b9d2
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a7c9e1b3d5f2"
down_revision: str | None = "f1a3c5e7b9d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_GUARD_TEMPLATE = """
CREATE OR REPLACE FUNCTION audit_logs_append_only() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
{delete_allow}        RAISE EXCEPTION 'audit_logs yozuvlari o''chirilmaydi (append-only)'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    -- Foydalanuvchi o'chirilganda FK ON DELETE SET NULL faqat actor_user_id ni tozalaydi
    IF NEW.actor_user_id IS NULL AND OLD.actor_user_id IS NOT NULL
       AND NEW.actor_role IS NOT DISTINCT FROM OLD.actor_role
       AND NEW.actor_name IS NOT DISTINCT FROM OLD.actor_name
       AND NEW.action = OLD.action
       AND NEW.entity_type = OLD.entity_type
       AND NEW.entity_id IS NOT DISTINCT FROM OLD.entity_id
       AND NEW.summary = OLD.summary
       AND NEW.metadata_json IS NOT DISTINCT FROM OLD.metadata_json
       AND NEW.ip IS NOT DISTINCT FROM OLD.ip
       AND NEW.user_agent IS NOT DISTINCT FROM OLD.user_agent
{update_extra}       AND NEW.created_at = OLD.created_at THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'audit_logs yozuvlari tahrirlanmaydi (append-only)'
        USING ERRCODE = 'insufficient_privilege';
END
$$ LANGUAGE plpgsql;
"""

# Kirish yozuvlari 12 oy saqlanadi — muddat shu yerda ham qat'iy (ilova sozlamasi bilan
# qisqartirib bo'lmaydi). services/audit_log.LOGIN_RETENTION_SQL bilan bir xil.
_DELETE_ALLOW = """\
        IF OLD.action IN ('login', 'login_failed')
           AND OLD.created_at < now() - interval '12 months' THEN
            RETURN OLD;
        END IF;
"""

NEW_GUARD = _GUARD_TEMPLATE.format(
    delete_allow=_DELETE_ALLOW,
    update_extra=(
        "       AND NEW.subject_student_ids IS NOT DISTINCT FROM OLD.subject_student_ids\n"
    ),
)
OLD_GUARD = _GUARD_TEMPLATE.format(delete_allow="", update_extra="")


def upgrade() -> None:
    op.add_column(
        "audit_logs",
        sa.Column(
            "subject_student_ids",
            postgresql.ARRAY(sa.Uuid()),
            nullable=True,
            comment="Ta'sirlangan talabalar (students.id)",
        ),
    )
    op.create_index(
        "ix_audit_logs_subject_student_ids",
        "audit_logs",
        ["subject_student_ids"],
        postgresql_using="gin",
    )
    op.execute(NEW_GUARD)


def downgrade() -> None:
    op.execute(OLD_GUARD)
    op.drop_index("ix_audit_logs_subject_student_ids", table_name="audit_logs")
    op.drop_column("audit_logs", "subject_student_ids")
