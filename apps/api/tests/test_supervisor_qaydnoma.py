"""Amaliyot rahbari qaydnomasi (2026-11-27): "Talabalarim" → "Qaydnoma shakllantirish".

Qaydnomada rahbarning BARCHA talabalari (baholanmaganlar "—"). Admin ro'yxati (list_records
standart chaqiruvi) o'zgarmaydi. Rahbar qaydnomasining yangi ko'rinishi (TZ 2026-12-17: ballar,
baho, dekan imzosi) — tests/test_baholash_qaydnomasi.py; admin qaydnomasi 2026-12-20 dan shu
ko'rinishda (imzolar avvalgicha) — tests/test_admin_qaydnoma.py. DB talab qilinmaydi.
"""

import asyncio
import re
from datetime import date
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from app.api.v1 import supervisors as sup_api
from app.models.enums import Semester
from app.services import records as records_svc
from app.services.pdf import _env
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql


class _Result:
    def __init__(self, rows: list[Any] | None = None, value: Any = None) -> None:
        self._rows = rows or []
        self._value = value

    def all(self) -> list[Any]:
        return self._rows

    def scalars(self) -> "_Result":
        return self

    def scalar_one_or_none(self) -> Any:
        return self._value


class _Db:
    def __init__(self, results: list[_Result] | None = None) -> None:
        self.results = list(results or [])
        self.statements: list[Any] = []

    async def execute(self, stmt: Any) -> _Result:
        self.statements.append(stmt)
        return self.results.pop(0) if self.results else _Result()


def _sql(stmt: Any) -> str:
    return str(stmt.compile(dialect=postgresql.dialect()))


def _where(stmt: Any) -> str:
    return re.split(r"\sWHERE\s", _sql(stmt), maxsplit=1)[1]


class TestListRecordsFilters:
    def test_standart_chaqiruv_ozgarmagan(self) -> None:
        """Admin qaydnomasi: yangi filtrlar berilmasa SQL'da ular yo'q."""
        db = _Db()
        assert asyncio.run(records_svc.list_records(db)) == []  # type: ignore[arg-type]
        where = _where(db.statements[0])
        assert "supervisor_id IN" not in where
        assert "semester" not in where
        assert "practice_assignments.id =" not in where
        assert "practice_assignments.status !=" in where  # bekor qilinganlar chiqmaydi

    def test_rahbar_filtrlari(self) -> None:
        db = _Db()
        sids = [uuid4(), uuid4()]
        aid = uuid4()
        asyncio.run(
            records_svc.list_records(
                db,  # type: ignore[arg-type]
                supervisor_ids=sids,
                semester=Semester.FALL,
                assignment_id=aid,
            )
        )
        stmt = db.statements[0]
        where = _where(stmt)
        assert "practice_assignments.supervisor_id IN" in where
        assert "practice_assignments.semester =" in where
        assert "practice_assignments.id =" in where
        params = stmt.compile(dialect=postgresql.dialect()).params
        assert sorted(map(str, next(v for v in params.values() if isinstance(v, list)))) == sorted(
            map(str, sids)
        )
        assert aid in params.values()

    def test_bosh_rahbar_royxati_hech_narsa_qaytarmaydi(self) -> None:
        db = _Db()
        asyncio.run(records_svc.list_records(db, supervisor_ids=[]))  # type: ignore[arg-type]
        # Bo'sh IN — hech bir qator mos kelmaydi (hammasi chiqib ketmaydi)
        assert "supervisor_id IN" in _where(db.statements[0])


class TestSupervisorRows:
    @pytest.fixture
    def calls(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        rec: list[dict[str, Any]] = []

        async def fake_list(db: Any, **kw: Any) -> list[dict[str, Any]]:
            rec.append(kw)
            return [{"student_name": "A"}]

        monkeypatch.setattr(records_svc, "list_records", fake_list)
        return rec

    def test_supervizor_emas(self, calls: list[dict[str, Any]]) -> None:
        out = asyncio.run(
            records_svc.supervisor_qaydnoma_rows(_Db([_Result([])]), SimpleNamespace(id=uuid4()))  # type: ignore[arg-type]
        )
        assert out == [] and calls == []

    def test_standart_faol_yil(self, calls: list[dict[str, Any]]) -> None:
        sid, year = uuid4(), uuid4()
        db = _Db([_Result([sid]), _Result(value=year)])
        user = SimpleNamespace(id=uuid4())
        out = asyncio.run(records_svc.supervisor_qaydnoma_rows(db, user))  # type: ignore[arg-type]
        # Qatorlar qaytadi; biriktirishsiz qatorda ballar "—" (TZ 2026-12-17)
        assert [r["student_name"] for r in out] == ["A"]
        assert out[0]["total"] is None and out[0]["grade5"] is None
        assert calls == [
            {
                "academic_year_id": year,
                "supervisor_ids": [sid],
                "semester": None,
                "assignment_id": None,
            }
        ]

    def test_barcha_yillar_va_uuid(self, calls: list[dict[str, Any]]) -> None:
        sid, year = uuid4(), uuid4()
        user = SimpleNamespace(id=uuid4())
        asyncio.run(
            records_svc.supervisor_qaydnoma_rows(
                _Db([_Result([sid])]), user, academic_year_id="all", semester=Semester.SPRING  # type: ignore[arg-type]
            )
        )
        asyncio.run(
            records_svc.supervisor_qaydnoma_rows(
                _Db([_Result([sid])]), user, academic_year_id=str(year)  # type: ignore[arg-type]
            )
        )
        assert calls[0]["academic_year_id"] is None and calls[0]["semester"] == Semester.SPRING
        assert calls[1]["academic_year_id"] == year

    def test_notogri_yil_422(self, calls: list[dict[str, Any]]) -> None:
        with pytest.raises(HTTPException) as e:
            asyncio.run(
                records_svc.supervisor_qaydnoma_rows(
                    _Db([_Result([uuid4()])]), SimpleNamespace(id=uuid4()), academic_year_id="x"  # type: ignore[arg-type]
                )
            )
        assert e.value.status_code == 422

    def test_bitta_talaba_yil_filtrisiz(self, calls: list[dict[str, Any]]) -> None:
        aid = uuid4()
        db = _Db([_Result([uuid4()])])
        asyncio.run(
            records_svc.supervisor_qaydnoma_rows(db, SimpleNamespace(id=uuid4()), assignment_id=aid)  # type: ignore[arg-type]
        )
        assert len(db.statements) == 1  # faol yil so'ralmadi
        assert calls[0]["assignment_id"] == aid and calls[0]["academic_year_id"] is None


class TestEndpoint:
    @pytest.fixture
    def env(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
        env: dict[str, Any] = {"rows": [], "ctx": None, "kw": None}

        async def rows(db: Any, user: Any, **kw: Any) -> list[dict[str, Any]]:
            env["kw"] = kw
            return env["rows"]

        async def year_name(db: Any, **kw: Any) -> None:
            return None

        async def issue(db: Any, **kw: Any) -> None:
            # QR / hujjat raqami — tests/test_baholash_qaydnomasi.py (B bosqichi)
            return None

        def render(ctx: dict[str, Any]) -> bytes:
            env["ctx"] = ctx
            return b"%PDF-1.7"

        monkeypatch.setattr(records_svc, "supervisor_qaydnoma_rows", rows)
        monkeypatch.setattr(records_svc, "qaydnoma_year_name", year_name)
        monkeypatch.setattr(sup_api.grade_sheet_svc, "issue", issue)
        monkeypatch.setattr(sup_api.pdf_svc, "render_supervisor_qaydnoma_pdf", render)
        return env

    def _user(self) -> Any:
        return SimpleNamespace(id=uuid4(), first_name="Odiljon", last_name="Sirojiddinov")

    def _call(self, year: str | None, sem: Semester | None, aid: Any) -> Any:
        return asyncio.run(
            sup_api.my_qaydnoma_pdf(
                request=None,  # type: ignore[arg-type]
                db=None,  # type: ignore[arg-type]
                user=self._user(),
                academic_year_id=year,
                semester=sem,
                assignment_id=aid,
            )
        )

    def test_pdf_imzo_bilan(self, env: dict[str, Any]) -> None:
        env["rows"] = [{"student_name": "A"}]
        resp = self._call("all", Semester.FALL, None)
        assert resp.body == b"%PDF-1.7"
        assert resp.media_type == "application/pdf"
        assert 'filename="baholash_qaydnomasi_' in resp.headers["content-disposition"]
        assert env["ctx"]["supervisor_name"] == "Sirojiddinov Odiljon"
        # TZ 2026-12-17: bo'lim boshlig'i bloki rahbar qaydnomasidan olib tashlandi
        assert "head_of_practice_name" not in env["ctx"]
        assert env["kw"] == {
            "academic_year_id": "all",
            "semester": Semester.FALL,
            "assignment_id": None,
        }

    def test_bosh_royxat_ham_pdf(self, env: dict[str, Any]) -> None:
        resp = self._call(None, None, None)
        assert resp.status_code == 200 and env["ctx"]["rows"] == []

    def test_begona_talaba_404(self, env: dict[str, Any]) -> None:
        with pytest.raises(HTTPException) as e:
            self._call(None, None, uuid4())
        assert e.value.status_code == 404
        assert env["ctx"] is None


class TestTemplate:
    def test_barcha_talabalar_bahosiz_chiziqcha_va_imzolar(self) -> None:
        """Admin qaydnomasi (2026-12-20 dan yangi ko'rinish): baholangan va baholanmagan
        talabalar, imzo qo'yadiganlar avvalgicha."""
        row = {
            "student_name": "Valiyev Ali",
            "direction_name": "Matematika",
            "group_name": "M-21",
            "course": 3,
            "practice_type_name": "Pedagogik",
            "object_name": "12-maktab",
            "start_date": date(2026, 9, 1),
            "end_date": date(2026, 10, 1),
            "attendance_score": 9,
            "attendance_max": 10,
            "tasks_score": 70,
            "tasks_max": 80,
            "report_score": 7,
            "report_max": 10,
            "total": 86,
            "total_max": 100,
            "total_mismatch": False,
            "grade5": 4,
        }
        empty = {key: None for key in row if key.endswith(("_score", "total")) or key == "grade5"}
        rows = [row, {**row, **empty, "student_name": "Karimov Bek"}]
        html = _env.get_template("reports/records_sheet.html").render(
            rows=rows,
            col_max=records_svc.qaydnoma_column_max(rows),
            generated_at="27.11.2026 10:00",
            fail_grade=0,
            head_of_practice_name="Sh.U.Narmataliyev",
            supervisor_name="Sirojiddinov Odiljon",
        )
        assert "Valiyev Ali" in html and "Karimov Bek" in html
        assert ">86<" in html and '<td class="grade">4</td>' in html
        assert '<td class="grade">—</td>' in html  # baholanmagan
        assert "Jami: <strong>2</strong>" in html
        assert "Talabalar amaliyoti bo'limi boshlig'i" in html
        assert "Amaliyot rahbari" in html and "Sirojiddinov Odiljon" in html
