"""Topshiriqlarga umumiy deadline — DB'siz qism (2026-11-27).

To'liq qoidalar haqiqiy PostgreSQL'da: tests/test_task_common_deadline_db.py.
"""

from datetime import date

import pytest
from app.schemas.task import TaskRead, TaskTemplateCreate, TaskTemplateRead, TaskTemplateUpdate
from app.services import task as task_svc
from sqlalchemy.dialects import postgresql


def _sql(stmt: object) -> str:
    return str(stmt.compile(dialect=postgresql.dialect()))  # type: ignore[attr-defined]


def test_tanlov_individualni_ustun_qoyadi() -> None:
    sql = _sql(task_svc._base_task_select())
    # coalesce(tasks.due_date, CASE ... task_templates.due_date ...) — individual birinchi
    assert "coalesce(tasks.due_date, CASE" in sql
    assert "task_templates.due_date >= academic_years.start_date" in sql
    assert "task_templates.due_date <= academic_years.end_date" in sql
    assert "practice_assignments.status !=" in sql
    assert "practice_assignments.is_archived IS false" in sql
    assert "JOIN academic_years ON" in sql
    assert "AS due_date_source" in sql


def test_sxemalar() -> None:
    assert "due_date" in TaskTemplateRead.model_fields
    assert TaskTemplateCreate.model_fields["due_date"].default is None
    # Tahrirda null yuborish — tozalash (exclude_unset bilan "yuborilgan" hisoblanadi)
    upd = TaskTemplateUpdate(due_date=None)
    assert upd.model_dump(exclude_unset=True) == {"due_date": None}
    assert TaskTemplateUpdate().model_dump(exclude_unset=True) == {}
    assert TaskRead.model_fields["due_date_source"].default is None


@pytest.mark.parametrize(
    ("due", "status", "expected"),
    [
        (date(2000, 1, 1), "not_started", True),
        (date(2000, 1, 1), "rejected", True),
        (date(2000, 1, 1), "submitted", False),
        (date(2000, 1, 1), "approved", False),
        (date(2999, 1, 1), "not_started", False),
        (None, "not_started", False),
    ],
)
def test_muddati_otgan_belgisi(due: date | None, status: str, expected: bool) -> None:
    from app.models.enums import TaskStatus

    d = task_svc._task_row_to_dict({"due_date": due, "status": TaskStatus(status)})
    assert d["is_overdue"] is expected
