"""Adashib yakunlangan amaliyotni faolga qaytarish (2026-11-27, faqat super admin).

Qaror: yakuniy baho, kredit va rahbar qo'lda qo'ygan mezon ballari TOZALANADI; davomat
(yakunlangan paytda o'tib ketgan kunlar qizil bo'lib qoladi), topshiriqlar, fayllarga
TEGILMAYDI. PATCH orqali yakunlangan → faol endi yopiq (ilgari baho o'chmay qolardi).
"""

import asyncio
import inspect
from types import SimpleNamespace
from typing import Any, get_args
from uuid import uuid4

import pytest
from app.api import deps
from app.api.v1 import practice_assignments as pa_api
from app.models.enums import AssignmentStatus as S
from app.models.practice_assignment import PracticeAssignment
from app.schemas.practice_assignment import AssignmentReopenRequest
from app.services import practice_assignment as svc
from fastapi import HTTPException
from pydantic import ValidationError


def _asn(status: S, **kw: Any) -> PracticeAssignment:
    base: dict[str, Any] = {
        "id": uuid4(),
        "status": status,
        "final_grade": 86,
        "credit_earned": True,
        "criteria_scores": {"defense": 18, "events": 9},
        "is_archived": False,
        "notes": "eslatma",
    }
    base.update(kw)
    return PracticeAssignment(**base)


class _Db:
    """Faqat `get` va `commit` — boshqa jadvallarga (davomat, topshiriq) so'rov ketmasligi
    shu bilan ham tekshiriladi: `execute` chaqirilsa test yiqiladi."""

    def __init__(self, obj: Any) -> None:
        self.obj = obj
        self.commits = 0

    async def get(self, model: Any, id_: Any) -> Any:
        assert model is PracticeAssignment
        return self.obj

    async def commit(self) -> None:
        self.commits += 1

    async def execute(self, stmt: Any) -> Any:
        raise AssertionError(f"kutilmagan so'rov: {stmt}")


@pytest.fixture(autouse=True)
def _fake_read(monkeypatch: pytest.MonkeyPatch) -> None:
    async def get_assignment(db: Any, id_: Any) -> dict[str, Any]:
        return {"id": id_, "status": db.obj.status, "final_grade": db.obj.final_grade}

    monkeypatch.setattr(svc, "get_assignment", get_assignment)


class TestReopenService:
    def test_yakunlangan_faolga_baho_tozalanadi(self) -> None:
        asn = _asn(S.COMPLETED)
        db = _Db(asn)
        before, after = asyncio.run(svc.reopen_assignment(db, asn.id))  # type: ignore[arg-type]
        assert asn.status == S.ACTIVE
        assert asn.final_grade is None
        assert asn.credit_earned is False
        assert asn.criteria_scores == {}
        # Boshqa maydonlarga tegilmadi
        assert asn.notes == "eslatma" and asn.is_archived is False
        assert db.commits == 1
        assert before == {
            "status": "completed",
            "final_grade": 86,
            "credit_earned": True,
            "criteria_scores": {"defense": 18, "events": 9},
        }
        assert after["status"] == S.ACTIVE and after["final_grade"] is None

    @pytest.mark.parametrize("status", [S.DRAFT, S.ACTIVE, S.CANCELLED])
    def test_faqat_yakunlangan(self, status: S) -> None:
        asn = _asn(status)
        db = _Db(asn)
        with pytest.raises(HTTPException) as e:
            asyncio.run(svc.reopen_assignment(db, asn.id))  # type: ignore[arg-type]
        assert e.value.status_code == 409
        assert asn.status == status and asn.final_grade == 86 and db.commits == 0

    def test_arxivlangan_rad(self) -> None:
        asn = _asn(S.COMPLETED, is_archived=True)
        with pytest.raises(HTTPException) as e:
            asyncio.run(svc.reopen_assignment(_Db(asn), asn.id))  # type: ignore[arg-type]
        assert e.value.status_code == 409
        assert asn.status == S.COMPLETED and asn.final_grade == 86

    def test_topilmadi(self) -> None:
        with pytest.raises(HTTPException) as e:
            asyncio.run(svc.reopen_assignment(_Db(None), uuid4()))  # type: ignore[arg-type]
        assert e.value.status_code == 404


class TestPatchTransitionClosed:
    @pytest.mark.parametrize("target", [S.ACTIVE, S.DRAFT, S.CANCELLED])
    def test_yakunlangan_patch_bilan_ochilmaydi(self, target: S) -> None:
        with pytest.raises(HTTPException) as e:
            svc._check_status_transition(_asn(S.COMPLETED), {"status": target})
        assert e.value.status_code == 409
        assert "Faolga qaytarish" in str(e.value.detail)

    def test_qolgan_otishlar_ozgarmagan(self) -> None:
        svc._check_status_transition(_asn(S.DRAFT), {"status": S.ACTIVE})
        svc._check_status_transition(_asn(S.ACTIVE), {"status": S.DRAFT})
        svc._check_status_transition(_asn(S.ACTIVE), {"status": S.CANCELLED})
        svc._check_status_transition(_asn(S.CANCELLED), {"status": S.ACTIVE})
        svc._check_status_transition(_asn(S.ACTIVE, final_grade=70), {"status": S.COMPLETED})
        # Yakunlangan biriktirishning boshqa maydonlarini tahrirlash (status'siz) — ruxsat
        svc._check_status_transition(_asn(S.COMPLETED), {"notes": "x"})
        svc._check_status_transition(_asn(S.COMPLETED), {"status": S.COMPLETED})


class TestReopenEndpoint:
    def test_faqat_super_admin(self) -> None:
        ann = inspect.signature(pa_api.reopen_assignment).parameters["user"].annotation
        assert ann is deps.RequireSuperAdmin
        dep = get_args(ann)[1].dependency
        # require_role([...SUPER_ADMIN]) yopilmasi — ichidagi rollar
        roles = next(
            c.cell_contents for c in (dep.__closure__ or ()) if isinstance(c.cell_contents, list)
        )
        assert [r.value for r in roles] == ["super_admin"]

    def test_audit_va_javob(self, monkeypatch: pytest.MonkeyPatch) -> None:
        aid = uuid4()
        logged: list[dict[str, Any]] = []
        read = {
            "id": aid,
            "student_full_name": "Valiyev Ali",
            "practice_type_name": "Pedagogik",
        }

        async def reopen(db: Any, id_: Any) -> tuple[dict[str, Any], dict[str, Any]]:
            assert id_ == aid
            return {"final_grade": 86, "status": "completed"}, read

        async def log(db: Any, **kw: Any) -> None:
            logged.append(kw)

        class _Commit:
            commits = 0

            async def commit(self) -> None:
                self.commits += 1

        monkeypatch.setattr(svc, "reopen_assignment", reopen)
        monkeypatch.setattr(pa_api.audit, "log", log)
        monkeypatch.setattr(
            pa_api.PracticeAssignmentRead, "model_validate", classmethod(lambda cls, v: v)
        )
        db = _Commit()
        user = SimpleNamespace(id=uuid4())
        out = asyncio.run(
            pa_api.reopen_assignment(
                aid, AssignmentReopenRequest(reason="Adashib yakunlangan"), None, db, user  # type: ignore[arg-type]
            )
        )
        assert out is read
        assert db.commits == 1
        (entry,) = logged
        assert entry["action"] == "reopen" and entry["entity_id"] == aid
        assert entry["metadata"] == {
            "before": {"final_grade": 86, "status": "completed"},
            "reason": "Adashib yakunlangan",
        }
        assert "oldingi baho: 86" in entry["summary"] and "Adashib yakunlangan" in entry["summary"]

    def test_sabab_majburiy(self) -> None:
        with pytest.raises(ValidationError):
            AssignmentReopenRequest(reason="ab")
        with pytest.raises(ValidationError):
            AssignmentReopenRequest(reason="x" * 501)
