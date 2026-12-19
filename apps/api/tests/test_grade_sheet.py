"""Baholash qaydnomasi: hujjat raqami va ommaviy QR tekshiruvi (TZ 2026-12-17, B) — DB'siz.

Haqiqiy PostgreSQL bilan (yaratish, qayta ishlatish, ketma-ket raqamlar, auth'siz tekshiruv,
rahbar o'chirilganda ham tekshirilishi): tests/test_baholash_qaydnomasi_db.py.
"""

import asyncio
import json
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from app.core.maintenance import _path_allowed
from app.main import app as main_app
from app.schemas.grade_sheet import GradeSheetVerifyRead
from app.services import grade_sheet as gs
from fastapi import HTTPException
from starlette.routing import Match

HEADER: dict[str, Any] = {
    "supervisor_name": "Sirojiddinov Odiljon",
    "academic_year": "2026-2027",
    "semester": "Kuzgi",
}


def _row(**kw: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "assignment_id": uuid4(),
        "student_name": "Karimov Anvar",
        "direction_name": "Matematika",
        "direction_code": "60110100",
        "group_name": "M-21",
        "course": 3,
        "practice_type_name": "4+2 amaliyoti",
        "object_name": "12-maktab",
        "start_date": date(2026, 9, 1),
        "end_date": date(2027, 5, 31),
        "attendance_score": 9,
        "attendance_max": 10,
        "tasks_score": 70,
        "tasks_max": 80,
        "report_score": 8,
        "report_max": 10,
        "total": 87,
        "total_max": 100,
        "total_mismatch": False,
        "grade5": 4,
        # Qog'ozda chiqmaydigan maydonlar
        "attendance_pct": 93,
        "education_form": "daytime",
        "status": "active",
    }
    row.update(kw)
    return row


def _hash(rows: list[dict[str, Any]], **header: Any) -> str:
    return gs.content_hash(gs.printed_content(rows, **{**HEADER, **header}))


class TestShortName:
    @pytest.mark.parametrize(
        ("last", "first", "expected"),
        [
            ("Karimov", "Anvar", "Karimov A."),
            ("Karimov", "Shahzod", "Karimov Sh."),
            ("Karimova", "Charos", "Karimova Ch."),
            ("Toshmatov", "O'tkir", "Toshmatov O'."),
            ("Aliyev", "G‘ayrat", "Aliyev G‘."),
            ("Olimov", "Odil", "Olimov O."),
            ("Sobirova", "Saida", "Sobirova S."),
            ("KARIMOV", "SHAHZOD", "KARIMOV Sh."),
            ("Иванов", "Сергей", "Иванов С."),
            ("  Karimov ", " anvar", "Karimov A."),
            ("Karimov", "", "Karimov"),
            ("Karimov", None, "Karimov"),
            ("", "Anvar", "A."),
        ],
    )
    def test_familiya_va_bosh_harf(self, last: str, first: str | None, expected: str) -> None:
        assert gs.short_name(last, first) == expected


class TestContentHash:
    def test_kalitlar_tartibi_ahamiyatsiz(self) -> None:
        row = _row()
        reordered = dict(reversed(list(row.items())))
        assert _hash([row]) == _hash([reordered])
        assert len(_hash([row])) == 64

    def test_bitta_ball_ozgarsa_boshqa_xesh(self) -> None:
        row = _row()
        assert _hash([row]) != _hash([{**row, "report_score": 9}])
        assert _hash([row]) != _hash([{**row, "total_mismatch": True}])

    def test_qogozda_chiqmaydigan_maydon_xeshga_kirmaydi(self) -> None:
        row = _row()
        assert _hash([row]) == _hash([{**row, "attendance_pct": 50, "status": "completed"}])

    def test_sarlavha_ham_xeshga_kiradi(self) -> None:
        row = _row()
        assert _hash([row]) != _hash([row], semester="Bahorgi")
        assert _hash([row]) != _hash([row], academic_year=None)

    def test_qatorlar_tartibi_ahamiyatli(self) -> None:
        a, b = _row(), _row(student_name="Valiyev Ali")
        assert _hash([a, b]) != _hash([b, a])


class TestPublicSnapshot:
    def test_faqat_ochiq_maydonlar(self) -> None:
        r = _row()
        snap = gs.public_snapshot([r], {r["assignment_id"]: "Karimov A."}, **HEADER)
        assert set(snap) == {
            "supervisor_name",
            "academic_year",
            "semester",
            "students_count",
            "rows",
        }
        assert snap["students_count"] == 1
        row = snap["rows"][0]
        assert set(row) == {"student", "group", "practice", *gs.SCORE_FIELDS}
        assert (row["student"], row["group"], row["practice"]) == (
            "Karimov A.",
            "M-21",
            "4+2 amaliyoti",
        )
        text = json.dumps(snap, default=str, ensure_ascii=False)
        for hidden in ("Karimov Anvar", str(r["assignment_id"]), "60110100", "daytime"):
            assert hidden not in text, hidden

    def test_ism_bazadan_topilmasa_toliq_ismdan(self) -> None:
        snap = gs.public_snapshot([_row(student_name="Sobirova Shahnoza")], {}, **HEADER)
        assert snap["rows"][0]["student"] == "Sobirova Sh."

    def test_javob_sxemasiga_mos(self) -> None:
        r = _row()
        snap = gs.public_snapshot([r], {}, **HEADER)
        created = datetime(2026, 12, 17, 5, 0, tzinfo=UTC)
        read = GradeSheetVerifyRead.model_validate(
            {**snap, "number": "Q-2026-000001", "created_at": created}
        )
        assert read.rows[0].total == 87 and read.rows[0].grade5 == 4
        assert read.semester == "Kuzgi" and read.students_count == 1


class TestQrVaYollar:
    def test_qr_manzili(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(gs.settings, "WEB_URL", "https://amaliyot.example.uz/")
        assert gs.verify_url("abc") == "https://amaliyot.example.uz/verify/q/abc"

    def test_profilaktika_rejimida_ochiq(self) -> None:
        assert _path_allowed("/api/v1/verify/q/abc123")
        assert not _path_allowed("/api/v1/supervisors/me/qaydnoma.pdf")

    @pytest.mark.parametrize(
        ("path", "endpoint"),
        [
            ("/api/v1/verify/q/abc123", "verify_grade_sheet"),
            ("/api/v1/verify/q/pdf", "verify_grade_sheet"),
            ("/api/v1/verify/tok123", "verify_contract"),
            ("/api/v1/verify/tok123/pdf", "get_verified_contract_pdf"),
            ("/verify/tok123", "verify_contract"),
            ("/verify/tok123/pdf", "get_verified_contract_pdf"),
        ],
    )
    def test_yollar_toqnashmaydi(self, path: str, endpoint: str) -> None:
        """Mavjud shartnoma tekshiruvi yo'llari o'zgarmaydi; qaydnoma yo'li alohida."""
        scope = {"type": "http", "path": path, "method": "GET", "root_path": ""}
        for route in main_app.router.routes:
            match, _ = route.matches(scope)
            if match == Match.FULL:
                found = getattr(route, "endpoint", None)
                assert found is not None and found.__name__ == endpoint
                return
        pytest.fail(f"Yo'l topilmadi: {path}")


class TestDbsizHolatlar:
    def test_talabasiz_qaydnomaga_hujjat_yaratilmaydi(self) -> None:
        user = SimpleNamespace(id=uuid4())
        sheet = asyncio.run(
            gs.issue(
                None,  # type: ignore[arg-type]
                user=user,  # type: ignore[arg-type]
                rows=[],
                filters={},
                **HEADER,
            )
        )
        assert sheet is None

    @pytest.mark.parametrize("token", ["", "x" * 65])
    def test_yaroqsiz_token_bazaga_bormaydi(self, token: str) -> None:
        with pytest.raises(HTTPException) as e:
            asyncio.run(gs.get_public(None, token))  # type: ignore[arg-type]
        assert e.value.status_code == 404 and e.value.detail == "Hujjat topilmadi"
