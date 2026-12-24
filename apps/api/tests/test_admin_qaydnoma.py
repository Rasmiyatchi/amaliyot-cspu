"""Admin «Qaydnomalar» bo'limining baholash qaydnomasi — PDF va Excel (2026-12-20) — DB'siz.

Foydalanuvchi qarori: admin qaydnomasi ham amaliyot rahbari qaydnomasi ko'rinishiga o'tadi
(davomat / topshiriqlar / hisobot ballari, umumiy ball, baho, 90/70/60 shkala), lekin imzo
qo'yadiganlar o'zgarmaydi — talabalar amaliyoti bo'limi boshlig'i va amaliyot rahbari.
Ekrandagi ro'yxat (`list_records`) o'zgarmaydi. Haqiqiy PostgreSQL bilan:
tests/test_baholash_qaydnomasi_db.py.
"""

import asyncio
import io
import re
from datetime import date
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.api.v1 import records as records_api
from app.core.config import settings
from app.models.enums import UserRole
from app.services import grading, qaydnoma_excel, records
from app.services import pdf as pdf_svc
from app.services.pdf import _env
from openpyxl import load_workbook


def _c(key: str, mx: int, score: int | None, grader: str = "supervisor") -> dict[str, Any]:
    return {"key": key, "name": key, "max": mx, "score": score, "grader": grader}


def _bd(criteria: list[dict[str, Any]], final: int | None = None) -> dict[str, Any]:
    return {
        "criteria": criteria,
        "total": sum(c["score"] or 0 for c in criteria),
        "max_total": sum(c["max"] for c in criteria),
        "missing_criteria": [c["key"] for c in criteria if c["score"] is None],
        "final_grade": final,
    }


def _four(a: int, e: int, t: int, d: int | None, final: int | None = None) -> dict[str, Any]:
    """«4+2»: davomat 10, tadbirlar 20, topshiriqlar 60, himoya 10."""
    return _bd(
        [
            _c("attendance", 10, a, "system"),
            _c("events", 20, e, "organization"),
            _c("tasks", 60, t),
            _c("defense", 10, d, "department_head"),
        ],
        final,
    )


def _field(a: int, p: int, r: int | None) -> dict[str, Any]:
    """Dala amaliyoti: davomat 20, amaliy vazifalar 60, hisobot 20."""
    return _bd([_c("attendance", 20, a, "system"), _c("practical", 60, p), _c("report", 20, r)])


def _row(name: str, b: dict[str, Any] | None = None, **kw: Any) -> dict[str, Any]:
    """`list_records` qatori + (berilsa) qaydnoma ballari."""
    row: dict[str, Any] = {
        "assignment_id": uuid4(),
        "student_name": name,
        "direction_name": "Matematika",
        "direction_code": "60110600",
        "group_name": "M-21",
        "course": 3,
        "practice_type_name": "4+2 amaliyoti",
        "object_name": "12-maktab",
        "supervisor_name": "Sirojiddinov Odiljon",
        "start_date": date(2026, 9, 1),
        "end_date": date(2027, 5, 31),
        "semester_label": "Kuzgi",
        "attendance_pct": 90,
        "korxona_grade": 45,
        "korxona_grade_max": 60,
        "qaydnoma_grade": None,
    }
    if b is not None:
        row.update(grading.qaydnoma_scores(b))
    row.update(kw)
    return row


def _context(rows: list[dict[str, Any]], **kw: Any) -> dict[str, Any]:
    ctx: dict[str, Any] = {
        "rows": rows,
        "col_max": records.qaydnoma_column_max(rows),
        "header_meta": [("Amaliyot rahbari", "Sirojiddinov Odiljon", True)],
        "head_of_practice_name": "Sh.U.Narmataliyev",
        "supervisor_name": "Sirojiddinov Odiljon",
        "generated_at": "20.12.2026 14:30",
        "fail_grade": grading.FAIL_GRADE,
    }
    ctx.update(kw)
    return ctx


def _render(template: str, ctx: dict[str, Any]) -> str:
    return _env.get_template(f"reports/{template}").render(**ctx)


def _table(html: str) -> str:
    match = re.search(r'<table class="sheet">.*?</table>', html, re.S)
    assert match
    return match.group(0)


# ─── PDF shabloni ────────────────────────────────────────────────────────────


class TestAdminTemplate:
    def test_yangi_ustunlar_shkala_va_avvalgi_imzolar(self) -> None:
        html = _render("records_sheet.html", _context([_row("Valiyev Ali", _four(9, 15, 50, 8))]))
        for text in (
            "CHIRCHIQ DAVLAT PEDAGOGIKA UNIVERSITETI",
            "Baholash qaydnomasi",
            "Talaba (F.I.Sh.)",
            "Amaliyot obyekti",
            "Davomat bali",
            "Topshiriqlar bali",
            "Hisobot bali",
            "Umumiy ball",
            "Baho",
            "Baholash shkalasi: 90–100 ball — 5 (a'lo)",
            "59 ball va undan past — 0 (qoniqarsiz).",
            "01.09.2026 – 31.05.2027",
            "Jami: <strong>1</strong> ta talaba · Shakllantirilgan: 20.12.2026 14:30",
            # Imzo qo'yadiganlar avvalgicha
            "Talabalar amaliyoti bo'limi boshlig'i:",
            "Sh.U.Narmataliyev",
            "Amaliyot rahbari:",
        ):
            assert text in html, text
        # Eski ustunlar va rahbar qaydnomasining dekan imzosi yo'q
        for text in ("Korxona", "Davomat %", "Qaydnoma bahosi", "Fakultet dekani", "DejaVu"):
            assert text not in html, text
        assert '"Times New Roman", "Liberation Serif", Times, serif' in html

    def test_ballar_va_baho(self) -> None:
        html = _render("records_sheet.html", _context([_row("A", _four(9, 15, 50, 8))]))
        # 9 + (15 + 50) + 8 = 82 → 4
        assert ">9<" in html and ">65<" in html and ">8<" in html and ">82<" in html
        assert '<td class="grade">4</td>' in html
        assert "maks. 10" in html and "maks. 80" in html and "maks. 100" in html

    def test_qoniqarsiz_baho_nol(self) -> None:
        html = _render("records_sheet.html", _context([_row("A", _four(2, 10, 30, 5))]))
        assert '<td class="grade">0</td>' in html  # 47 ball → 0

    def test_aralash_turlarda_katakda_maksimum(self) -> None:
        rows = [_row("A", _four(9, 15, 50, 8)), _row("B", _field(14, 45, 15))]
        html = _render("records_sheet.html", _context(rows))
        assert "9/10" in html and "14/20" in html and "65/80" in html and "45/60" in html

    def test_baholanmagan_chiziqcha_va_yulduzcha(self) -> None:
        html = _render("records_sheet.html", _context([_row("A", _four(10, 20, 60, None))]))
        assert '<td class="grade">—</td>' in html
        assert "* Baho yakunlangandan keyin" not in html
        html = _render("records_sheet.html", _context([_row("A", _four(5, 20, 50, 10, final=90))]))
        assert ">90*<" in html and "* Baho yakunlangandan keyin" in html

    def test_jadval_rahbar_qaydnomasi_bilan_aynan_bir_xil(self) -> None:
        rows = [
            _row("A", _four(9, 15, 50, 8)),
            _row("B", _field(14, 45, None)),
            _row("C", _four(5, 20, 50, 10, final=90)),
        ]
        admin = _render("records_sheet.html", _context(rows))
        supervisor = _render(
            "supervisor_qaydnoma.html",
            _context(rows, academic_year_name="2026-2027", semester_label="Kuzgi"),
        )
        assert _table(admin) == _table(supervisor)
        notes = re.compile(r'<div class="notes">.*?</div>\s*</div>', re.S)
        admin_notes, supervisor_notes = notes.search(admin), notes.search(supervisor)
        assert admin_notes and supervisor_notes
        assert admin_notes.group(0) == supervisor_notes.group(0)

    def test_sarlavha_meta_qatori(self) -> None:
        meta = [
            ("Amaliyot rahbari", "Sirojiddinov Odiljon", True),
            ("O'quv yili", "2026-2027", False),
            ("Semestr", "Kuzgi", False),
        ]
        html = _render("records_sheet.html", _context([], header_meta=meta))
        expected = (
            '<div class="meta">Amaliyot rahbari: <strong>Sirojiddinov Odiljon</strong> · '
            "O'quv yili: 2026-2027 · Semestr: Kuzgi</div>"
        )
        assert expected in html.replace("&#39;", "'")

    def test_meta_bosh_bolsa_qator_yoq(self) -> None:
        html = _render("records_sheet.html", _context([], header_meta=[]))
        assert html.count('<div class="meta">') == 1  # faqat «Jami: …» qatori

    def test_rahbar_yagona_bolmasa_bosh_chiziq(self) -> None:
        html = _render("records_sheet.html", _context([], supervisor_name=None, header_meta=[]))
        sig = html.split("Amaliyot rahbari:", 1)[1]
        assert "(F.I.Sh.)" in sig and "Sirojiddinov" not in sig
        assert "Sh.U.Narmataliyev" in html

    def test_qr_va_hujjat_raqami_yoq(self) -> None:
        html = _render("records_sheet.html", _context([_row("A", _four(9, 15, 50, 8))]))
        assert "data:image/png" not in html and "@bottom-right" not in html
        assert '<div class="header">' in html  # QR uchun bo'sh joy (min-height) qoldirilmaydi

    def test_bosh_qaydnoma(self) -> None:
        html = _render("records_sheet.html", _context([]))
        assert "Ma'lumot yo'q" in html and "Jami: <strong>0</strong>" in html


# ─── Servis: admin_qaydnoma_context va with_grades ───────────────────────────


class _Result:
    def __init__(self, value: Any = None) -> None:
        self._value = value

    def scalar_one_or_none(self) -> Any:
        return self._value


class _Db:
    def __init__(self, value: Any = None) -> None:
        self.value = value
        self.statements: list[Any] = []

    async def execute(self, stmt: Any) -> _Result:
        self.statements.append(stmt)
        return _Result(self.value)


class TestContext:
    @pytest.fixture
    def graded(self, monkeypatch: pytest.MonkeyPatch) -> list[list[dict[str, Any]]]:
        """`with_grades` o'rnida: qatorlarni o'zgartirmay qaytaradi (chaqiruvlar yoziladi)."""
        calls: list[list[dict[str, Any]]] = []

        async def fake(db: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            calls.append(rows)
            return rows

        monkeypatch.setattr(records, "with_grades", fake)
        return calls

    def _ctx(self, rows: list[dict[str, Any]], db: Any = None, year: Any = None) -> Any:
        session: Any = db if db is not None else _Db()
        return asyncio.run(records.admin_qaydnoma_context(session, rows, academic_year_id=year))

    def test_yagona_rahbar_yil_va_semestr(self, graded: list[Any]) -> None:
        rows = [_row("A", _four(9, 15, 50, 8)), _row("B", _four(10, 20, 60, 10))]
        db = _Db("2026-2027")
        ctx = self._ctx(rows, db, uuid4())
        assert graded == [rows] and ctx["rows"] == rows
        assert ctx["header_meta"] == [
            ("Amaliyot rahbari", "Sirojiddinov Odiljon", True),
            ("O'quv yili", "2026-2027", False),
            ("Semestr", "Kuzgi", False),
        ]
        assert ctx["supervisor_name"] == "Sirojiddinov Odiljon"
        assert ctx["head_of_practice_name"] == settings.PRACTICE_DEPT_HEAD_NAME
        assert ctx["fail_grade"] == grading.FAIL_GRADE == 0
        assert ctx["col_max"] == {"attendance": 10, "tasks": 80, "report": 10, "total": 100}
        assert re.fullmatch(r"\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}", ctx["generated_at"])
        assert len(db.statements) == 1  # o'quv yili nomi

    def test_turli_rahbar_va_semestr_sarlavhada_yoq(self, graded: list[Any]) -> None:
        rows = [
            _row("A", _four(9, 15, 50, 8)),
            _row("B", _four(9, 15, 50, 8), supervisor_name="Boshqa Rahbar", semester_label=None),
        ]
        db = _Db()
        ctx = self._ctx(rows, db)
        assert ctx["header_meta"] == [] and ctx["supervisor_name"] is None
        assert db.statements == []  # yil filtri yo'q — so'rov ham yo'q

    def test_rahbarsiz_qatorlar_imzoni_ozgartirmaydi(self, graded: list[Any]) -> None:
        """Avvalgi qoida: rahbari yo'q qatorlar hisobga olinmaydi."""
        rows = [
            _row("A", _four(9, 15, 50, 8)),
            _row("B", _four(9, 15, 50, 8), supervisor_name=None),
        ]
        assert self._ctx(rows)["supervisor_name"] == "Sirojiddinov Odiljon"

    def test_bosh_royxat(self, graded: list[Any]) -> None:
        ctx = self._ctx([])
        assert ctx["rows"] == [] and ctx["header_meta"] == [] and ctx["supervisor_name"] is None
        assert ctx["col_max"] == dict.fromkeys(records.QAYDNOMA_MAX_COLUMNS)


class TestWithGrades:
    def test_bolaklarda_hisoblanadi(self, monkeypatch: pytest.MonkeyPatch) -> None:
        sizes: list[int] = []

        async def breakdowns(db: Any, ids: list[Any]) -> dict[Any, dict[str, Any]]:
            sizes.append(len(ids))
            return {aid: _four(9, 15, 50, 8) for aid in ids}

        monkeypatch.setattr(records, "GRADES_CHUNK", 2)
        monkeypatch.setattr(grading, "compute_breakdowns", breakdowns)
        rows = [_row(f"T{i}") for i in range(5)]
        out = asyncio.run(records.with_grades(None, rows))  # type: ignore[arg-type]
        assert sizes == [2, 2, 1]
        assert [r["student_name"] for r in out] == [f"T{i}" for i in range(5)]
        assert all(r["total"] == 82 and r["grade5"] == 4 for r in out)

    def test_bosh_royxat_sorovsiz(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def breakdowns(db: Any, ids: list[Any]) -> dict[Any, dict[str, Any]]:
            raise AssertionError("chaqirilmasligi kerak")

        monkeypatch.setattr(grading, "compute_breakdowns", breakdowns)
        assert asyncio.run(records.with_grades(None, [])) == []  # type: ignore[arg-type]

    def test_hisoblab_bolmasa_chiziqcha(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def breakdowns(db: Any, ids: list[Any]) -> dict[Any, dict[str, Any]]:
            return {}

        monkeypatch.setattr(grading, "compute_breakdowns", breakdowns)
        (out,) = asyncio.run(records.with_grades(None, [_row("A")]))  # type: ignore[arg-type]
        assert out["total"] is None and out["grade5"] is None and out["attendance_score"] is None


# ─── Endpointlar ─────────────────────────────────────────────────────────────


class TestEndpoints:
    @pytest.fixture
    def env(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
        env: dict[str, Any] = {"list_kw": None, "ctx_kw": None, "rendered": None}
        rows = [_row("A", _four(9, 15, 50, 8))]

        async def list_records(db: Any, **kw: Any) -> list[dict[str, Any]]:
            env["list_kw"] = kw
            return rows

        async def context(db: Any, rows_: list[dict[str, Any]], **kw: Any) -> dict[str, Any]:
            env["ctx_kw"] = {"rows": rows_, **kw}
            return _context(rows_)

        def render(ctx: dict[str, Any]) -> bytes:
            env["rendered"] = ctx
            return b"%PDF-1.7"

        # Endpoint modulidagi `svc` / `pdf_svc` — shu modullarning o'zi
        monkeypatch.setattr(records, "list_records", list_records)
        monkeypatch.setattr(records, "admin_qaydnoma_context", context)
        monkeypatch.setattr(pdf_svc, "render_records_pdf", render)
        # Yuklab olish audit jurnaliga yoziladi (2026-12-23) — bu yerda baza yo'q
        env["audit"] = AsyncMock()
        monkeypatch.setattr(records_api.audit_svc, "log_export", env["audit"])
        env["rows"] = rows
        return env

    @staticmethod
    def _filters(year: Any) -> dict[str, Any]:
        return {
            "academic_year_id": year,
            "direction_id": None,
            "course": None,
            "group_id": None,
            "supervisor_id": None,
            "education_form": None,
            "degree_type": None,
            "start_from": None,
            "end_to": None,
            "search": None,
            "is_archived": False,
            "status": None,
        }

    @staticmethod
    def _user(role: UserRole) -> Any:
        return SimpleNamespace(id=uuid4(), role=role, faculty_id=uuid4())

    def test_pdf_yangi_kontekst_bilan(self, env: dict[str, Any]) -> None:
        year = uuid4()
        user = self._user(UserRole.ADMIN)
        resp = asyncio.run(
            records_api.baholash_qaydnomasi(
                request=None,  # type: ignore[arg-type]
                db=None,  # type: ignore[arg-type]
                current_user=user,
                **self._filters(year),
            )
        )
        assert resp.body == b"%PDF-1.7"
        assert 'filename="baholash_qaydnomasi.pdf"' in resp.headers["content-disposition"]
        # Fakultet admini — faqat o'z fakulteti (avvalgicha)
        assert env["list_kw"]["faculty_id"] == user.faculty_id
        assert env["ctx_kw"] == {"rows": env["rows"], "academic_year_id": year}
        assert env["rendered"]["head_of_practice_name"] == "Sh.U.Narmataliyev"
        assert env["audit"].await_args.kwargs["rows"] == len(env["rows"])

    def test_excel_yangi_kontekst_bilan(self, env: dict[str, Any]) -> None:
        user = self._user(UserRole.SUPER_ADMIN)
        resp = asyncio.run(
            records_api.export_xlsx(
                request=None,  # type: ignore[arg-type]
                db=None,  # type: ignore[arg-type]
                current_user=user,
                **self._filters(None),
            )
        )
        assert env["list_kw"]["faculty_id"] is None  # super admin — barcha fakultetlar
        assert env["ctx_kw"] == {"rows": env["rows"], "academic_year_id": None}
        ws = load_workbook(io.BytesIO(resp.body)).active
        assert ws["A2"].value == "Baholash qaydnomasi"


# ─── Excel ───────────────────────────────────────────────────────────────────


def _sheet(ctx: dict[str, Any]) -> Any:
    return load_workbook(io.BytesIO(qaydnoma_excel.build_qaydnoma_xlsx(ctx))).active


def _find(ws: Any, text: str) -> Any:
    for row in ws.iter_rows():
        for cell in row:
            if isinstance(cell.value, str) and text in cell.value:
                return cell
    raise AssertionError(f"topilmadi: {text}")


def _header_row(ws: Any) -> int:
    row: int = _find(ws, "Talaba (F.I.Sh.)").row
    return row


class TestExcel:
    def test_sarlavha_va_ustunlar(self) -> None:
        ws = _sheet(_context([_row("Valiyev Ali", _four(9, 15, 50, 8))]))
        assert ws["A1"].value == "CHIRCHIQ DAVLAT PEDAGOGIKA UNIVERSITETI"
        assert ws["A2"].value == "Baholash qaydnomasi"
        assert ws["A3"].value == "Amaliyot rahbari: Sirojiddinov Odiljon"
        assert ws["A4"].value == "Jami: 1 ta talaba · Shakllantirilgan: 20.12.2026 14:30"
        hr = _header_row(ws)
        headers = [ws.cell(row=hr, column=ci).value for ci in range(1, 14)]
        assert headers == [
            "№",
            "Talaba (F.I.Sh.)",
            "Mutaxassislik",
            "Guruh",
            "Kurs",
            "Amaliyot nomi",
            "Amaliyot obyekti",
            "Muddat",
            "Davomat bali\n(maks. 10)",
            "Topshiriqlar bali\n(maks. 80)",
            "Hisobot bali\n(maks. 10)",
            "Umumiy ball\n(maks. 100)",
            "Baho",
        ]
        assert ws.cell(row=hr, column=1).font.name == "Times New Roman"

    def test_qator_qiymatlari_son(self) -> None:
        ws = _sheet(_context([_row("Valiyev Ali", _four(9, 15, 50, 8))]))
        r = _header_row(ws) + 1
        values = [ws.cell(row=r, column=ci).value for ci in range(1, 14)]
        assert values == [
            1,
            "Valiyev Ali",
            "Matematika",
            "M-21",
            3,
            "4+2 amaliyoti",
            "12-maktab",
            "01.09.2026 – 31.05.2027",
            9,
            65,
            8,
            82,
            4,
        ]

    def test_aralash_maksimum_chiziqcha_va_yulduzcha(self) -> None:
        rows = [
            _row("A", _four(9, 15, 50, 8)),
            _row("B", _field(14, 45, None)),
            _row("C", _four(5, 20, 50, 10, final=90)),
        ]
        ws = _sheet(_context(rows))
        hr = _header_row(ws)
        assert ws.cell(row=hr, column=9).value == "Davomat bali"  # aralash — maksimum katakda
        assert ws.cell(row=hr, column=12).value == "Umumiy ball\n(maks. 100)"
        a, b, c = ([ws.cell(row=hr + i, column=ci).value for ci in range(9, 14)] for i in (1, 2, 3))
        assert a == ["9/10", "65/80", "8/10", 82, 4]
        assert b == ["14/20", "45/60", "—", "—", "—"]
        assert c == ["5/10", "70/80", "10/10", "90*", 5]
        _find(ws, "* Baho yakunlangandan keyin ma'lumotlar o'zgargan")

    def test_izohlar_pdf_bilan_bir_xil(self) -> None:
        rows = [_row("A", _four(9, 15, 50, 8))]
        ctx = _context(rows)
        html = _render("records_sheet.html", ctx)
        ws = _sheet(ctx)
        for note in (qaydnoma_excel.scale_note(0), qaydnoma_excel.DASH_NOTE):
            assert note in html, note
            _find(ws, note)
        assert "59 ball va undan past — 0 (qoniqarsiz)." in qaydnoma_excel.scale_note(0)

    def test_avvalgi_imzo_qoyadiganlar(self) -> None:
        ws = _sheet(_context([_row("A", _four(9, 15, 50, 8))]))
        _find(ws, "Talabalar amaliyoti bo'limi boshlig'i:")
        assert "Sh.U.Narmataliyev" in _find(ws, "Narmataliyev").value
        sig = _find(ws, "(imzo)   Sirojiddinov Odiljon")
        assert sig.column > _find(ws, "Narmataliyev").column  # o'ngda — amaliyot rahbari
        with pytest.raises(AssertionError):
            _find(ws, "Fakultet dekani")

    def test_yagona_rahbar_bolmasa_bosh_chiziq(self) -> None:
        ws = _sheet(_context([], supervisor_name=None, header_meta=[]))
        assert ws["A3"].value.startswith("Jami: 0 ta talaba")  # meta qatori yo'q
        _find(ws, "(imzo)   ______________________ (F.I.Sh.)")
        _find(ws, "Ma'lumot yo'q")

    def test_formula_inyeksiyasi_matn(self) -> None:
        name = '=HYPERLINK("http://x","bos")'
        ws = _sheet(_context([_row(name, _four(9, 15, 50, 8))]))
        cell = ws.cell(row=_header_row(ws) + 1, column=2)
        assert cell.value == name and cell.data_type == "s"

    def test_chop_etish_sozlamalari(self) -> None:
        ws = _sheet(_context([_row("A", _four(9, 15, 50, 8))]))
        hr = _header_row(ws)
        assert ws.page_setup.orientation == "landscape"
        assert ws.print_title_rows == f"${hr}:${hr}"  # har sahifada jadval sarlavhasi
        assert ws.freeze_panes == f"A{hr + 1}"
