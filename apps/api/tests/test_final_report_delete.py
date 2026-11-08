"""TZ "oxirgisi" item 12: talaba o'z yakuniy hisobotini faqat "Kutilmoqda"
(submitted) holatida o'chira oladi. Tasdiqlangan/rad etilgan — o'chirilmaydi.
"""

from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from app.models.enums import FinalReportStatus, UserRole
from app.models.user import User
from app.services.final_report import delete_report
from fastapi import HTTPException


def _user(role: UserRole, uid: object) -> User:
    """Test uchun yengil User o'rnini bosuvchi (faqat role/id ishlatiladi)."""
    return cast(User, SimpleNamespace(role=role, id=uid))


def _mock_db(fr: object, asn: object, student: object) -> AsyncMock:
    db = AsyncMock()
    db.get = AsyncMock(side_effect=[fr, asn])
    result = MagicMock()
    result.scalar_one_or_none.return_value = student
    db.execute = AsyncMock(return_value=result)
    db.delete = AsyncMock()
    db.commit = AsyncMock()
    return db


class TestDeleteFinalReport:
    @pytest.mark.asyncio
    async def test_non_student_forbidden(self) -> None:
        admin = _user(UserRole.ADMIN, uuid4())
        db = AsyncMock()
        with pytest.raises(HTTPException) as exc:
            await delete_report(db, admin, uuid4())
        assert exc.value.status_code == 403
        db.get.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_submitted_owner_can_delete(self) -> None:
        sid = uuid4()
        student = SimpleNamespace(id=sid, user_id=uuid4())
        user = _user(UserRole.STUDENT, student.user_id)
        asn = SimpleNamespace(student_id=sid)
        fr = SimpleNamespace(
            id=uuid4(),
            assignment_id=uuid4(),
            status=FinalReportStatus.SUBMITTED,
            title="Hisobot",
            file_attachment=None,
        )
        db = _mock_db(fr, asn, student)
        snap = await delete_report(db, user, fr.id)
        db.delete.assert_awaited_once_with(fr)
        db.commit.assert_awaited_once()
        assert snap["status"] == "submitted"
        assert snap["title"] == "Hisobot"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("bad", [FinalReportStatus.APPROVED, FinalReportStatus.REJECTED])
    async def test_non_submitted_cannot_be_deleted(self, bad: FinalReportStatus) -> None:
        sid = uuid4()
        student = SimpleNamespace(id=sid, user_id=uuid4())
        user = _user(UserRole.STUDENT, student.user_id)
        asn = SimpleNamespace(student_id=sid)
        fr = SimpleNamespace(
            id=uuid4(), assignment_id=uuid4(), status=bad, title="x", file_attachment=None
        )
        db = _mock_db(fr, asn, student)
        with pytest.raises(HTTPException) as exc:
            await delete_report(db, user, fr.id)
        assert exc.value.status_code == 400
        db.delete.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_not_owner_forbidden(self) -> None:
        student = SimpleNamespace(id=uuid4(), user_id=uuid4())
        user = _user(UserRole.STUDENT, student.user_id)
        asn = SimpleNamespace(student_id=uuid4())  # boshqa talaba
        fr = SimpleNamespace(
            id=uuid4(),
            assignment_id=uuid4(),
            status=FinalReportStatus.SUBMITTED,
            title="x",
            file_attachment=None,
        )
        db = _mock_db(fr, asn, student)
        with pytest.raises(HTTPException) as exc:
            await delete_report(db, user, fr.id)
        assert exc.value.status_code == 403
        db.delete.assert_not_awaited()
