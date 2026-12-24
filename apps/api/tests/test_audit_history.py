"""Audit jurnali takomillashtirish (2026-12-23) — bazasiz yordamchi testlar."""

from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.api.v1 import practice_applications as apps_api
from app.models.enums import ApplicationStatus
from app.schemas.practice_application import ApplicationRead
from app.services import audit_log as audit


def test_topilmagan_login_niqoblanadi() -> None:
    assert audit.mask_login("MeningParolim7") == "Me•••(14 belgi)"
    assert audit.mask_login("  abc ") == "a•••(3 belgi)"
    assert audit.mask_login("   ") == ""
    assert "Parolim" not in audit.mask_login("MeningParolim7")


def test_uzun_matn_qisqartiriladi_lekin_ozgarish_korinadi() -> None:
    base = "x" * 500
    a, b = audit._clip(base + "A"), audit._clip(base + "B")
    assert isinstance(a, str) and a.startswith("x" * audit.CHANGE_TEXT_LIMIT)
    assert "(501 belgi" in a
    assert a != b  # kesilgan qismdagi farq xesh orqali saqlanadi
    assert audit._clip("qisqa") == "qisqa"
    assert audit._clip(42) == 42


def test_talabalar_royxati_takrorsiz_va_tartibli() -> None:
    a, b = uuid4(), uuid4()
    assert audit._unique_ids([a, str(a), None, "yaroqsiz", b, a]) == [a, b]
    assert audit._unique_ids([]) == []


async def test_obyektsiz_yozuvda_talaba_qidirilmaydi() -> None:
    db = AsyncMock()
    assert await audit.resolve_subjects(db, "student", None) == []
    assert await audit.resolve_subjects(db, "system_settings", uuid4()) == []
    assert await audit.students_of(db, "practice_assignment", []) == []
    db.execute.assert_not_awaited()


def _app(**over: Any) -> ApplicationRead:
    base: dict[str, Any] = {
        "id": uuid4(),
        "student_id": uuid4(),
        "student_name": "Karimov Ali",
        "status": ApplicationStatus.APPROVED,
        "organization_name": "48-maktab",
        "contract_number": "8490",
    }
    base.update(over)
    return ApplicationRead.model_construct(**base)


@pytest.mark.parametrize(
    ("action", "before", "deleted", "expected_status"),
    [
        ("approve", "submitted", False, "approved"),
        ("delete", "archived", True, None),
    ],
)
async def test_ariza_amallari_holat_ozgarishi_bilan(
    monkeypatch: pytest.MonkeyPatch,
    action: str,
    before: str,
    deleted: bool,
    expected_status: str | None,
) -> None:
    captured: dict[str, Any] = {}

    async def fake_log(_db: Any, **kw: Any) -> None:
        captured.update(kw)

    monkeypatch.setattr(audit, "log", fake_log)
    db = AsyncMock()
    read = _app()
    await apps_api._audit_app(
        db, AsyncMock(), None, action, read, before_status=before, deleted=deleted,
        extra={"reason": "sabab"},
    )
    assert captured["entity_type"] == "practice_application"
    assert captured["subjects"] == [read.student_id]
    assert captured["summary"].endswith("Karimov Ali — 48-maktab (№ 8490)")
    assert captured["metadata"]["reason"] == "sabab"
    assert captured["metadata"]["changes"] == [
        {"field": "status", "before": before, "after": expected_status}
    ]
    db.commit.assert_awaited_once()
