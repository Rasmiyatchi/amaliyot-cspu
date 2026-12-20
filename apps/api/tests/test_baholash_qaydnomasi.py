"""Amaliyot rahbarining baholash qaydnomasi (TZ 2026-12-17, A va B bosqichlari) — DB'siz.

Ballar `grading.compute_breakdown` natijasidan yig'iladi (qayta hisoblanmaydi): davomat,
topshiriqlar (topshiriq + tadbir mezonlari), hisobot (qo'lda qo'yiladigan), umumiy ball va
HEMIS bahosi (90/70/60 → 5/4/3, qolgani 0). Haqiqiy PostgreSQL bilan:
tests/test_baholash_qaydnomasi_db.py.
"""

import asyncio
import re
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from app.api.v1 import supervisors as sup_api
from app.models.enums import Semester
from app.models.practice_type import PracticeType
from app.services import grade_sheet, grading, qr, records
from app.services.pdf import _env
from fastapi import HTTPException


def _c(key: str, mx: int, score: int | None, grader: str = "supervisor") -> dict[str, Any]:
    return {"key": key, "name": key, "max": mx, "score": score, "grader": grader}


def _bd(criteria: list[dict[str, Any]], final: int | None = None) -> dict[str, Any]:
    """`compute_breakdown` natijasi shaklidagi lug'at."""
    return {
        "criteria": criteria,
        "total": sum(c["score"] or 0 for c in criteria),
        "max_total": sum(c["max"] for c in criteria),
        "missing_criteria": [c["key"] for c in criteria if c["score"] is None],
        "final_grade": final,
    }


def _four(a: int, e: int, t: int, d: int | None, final: int | None = None) -> dict[str, Any]:
    """«4+2» / pedagogik / malakaviy (umumiy).

    Davomat 10, tadbirlar 20, topshiriqlar 60, himoya 10.
    """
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
    """Dala, zoologiya, botanika, plener: davomat 20, amaliy vazifalar 60, hisobot 20."""
    return _bd(
        [
            _c("attendance", 20, a, "system"),
            _c("practical", 60, p),
            _c("report", 20, r, "department_head"),
        ]
    )


class TestGrade5:
    @pytest.mark.parametrize(
        ("total", "expected"),
        [(100, 5), (90, 5), (89, 4), (70, 4), (69, 3), (60, 3), (59, 0), (0, 0), (None, None)],
    )
    def test_100_ballik(self, total: int | None, expected: int | None) -> None:
        assert grading.grade5(total, 100) == expected

    @pytest.mark.parametrize(
        ("total", "expected"),
        # 120 ballik: 90% = 108, 70% = 84, 60% = 72 — chegaralar butun sonda, yaxlitlashsiz
        [(120, 5), (108, 5), (107, 4), (84, 4), (83, 3), (72, 3), (71, 0)],
    )
    def test_foiz_boyicha_120_ballik(self, total: int, expected: int) -> None:
        assert grading.grade5(total, 120) == expected

    def test_maksimum_nol_baho_yoq(self) -> None:
        assert grading.grade5(0, 0) is None

    def test_yiqilish_bahosi_bitta_konstantada(self) -> None:
        assert grading.FAIL_GRADE == 0
        assert grading.GRADE5_SCALE == ((90, 5), (70, 4), (60, 3))


class TestQaydnomaScores:
    def test_4_plus_2_ustunlari(self) -> None:
        s = grading.qaydnoma_scores(_four(9, 15, 50, 8))
        assert (s["attendance_score"], s["attendance_max"]) == (9, 10)
        assert (s["tasks_score"], s["tasks_max"]) == (65, 80)  # events + tasks
        assert (s["report_score"], s["report_max"]) == (8, 10)  # defense
        assert (s["total"], s["total_max"], s["grade5"]) == (82, 100, 4)
        assert s["total_mismatch"] is False

    def test_dala_amaliyoti_ustunlari(self) -> None:
        s = grading.qaydnoma_scores(_field(14, 45, 15))
        assert (s["attendance_score"], s["attendance_max"]) == (14, 20)
        assert (s["tasks_score"], s["tasks_max"]) == (45, 60)  # practical
        assert (s["report_score"], s["report_max"]) == (15, 20)  # report
        assert (s["total"], s["grade5"]) == (74, 4)

    def test_tadbirlar_10_topshiriqlar_70_ham_80(self) -> None:
        # Prod'dagi MaxP/MTT turlari: tadbirlar 10 + topshiriqlar 70 — ustun mantig'i o'zgarmaydi
        b = _bd(
            [
                _c("attendance", 10, 10, "system"),
                _c("events", 10, 10, "organization"),
                _c("tasks", 70, 61),
                _c("defense", 10, 9, "department_head"),
            ]
        )
        s = grading.qaydnoma_scores(b)
        assert (s["tasks_score"], s["tasks_max"], s["total"], s["grade5"]) == (71, 80, 90, 5)

    def test_hisobot_baholanmagan_hammasi_chiziqcha(self) -> None:
        s = grading.qaydnoma_scores(_four(10, 20, 60, None))
        assert s["report_score"] is None and s["report_max"] == 10
        assert s["total"] is None and s["grade5"] is None
        assert (s["attendance_score"], s["tasks_score"]) == (10, 80)  # avto ballar baribir bor

    def test_yakunlangan_keyin_ozgargan_yulduzcha(self) -> None:
        # final_grade 90 qo'yilgan, keyin davomat pasaygan: hozirgi jami 85
        s = grading.qaydnoma_scores(_four(5, 20, 50, 10, final=90))
        assert s["total"] == 90 and s["total_mismatch"] is True
        assert s["grade5"] == 5  # baho — qo'yilgan final_grade bo'yicha

    def test_yakunlangan_ozgarmagan(self) -> None:
        s = grading.qaydnoma_scores(_four(10, 20, 50, 10, final=90))
        assert s["total"] == 90 and s["total_mismatch"] is False

    def test_yakunlangan_lekin_mezon_endi_baholanmagan(self) -> None:
        s = grading.qaydnoma_scores(_four(10, 20, 60, None, final=90))
        assert s["total"] == 90 and s["total_mismatch"] is True and s["report_score"] is None

    def test_mezon_ustuni_xaritasi(self) -> None:
        col = grading.qaydnoma_column
        assert col({"key": "attendance", "grader": "system"}) == "attendance"
        for key in ("events", "spiritual", "event", "tasks", "practical"):
            assert col({"key": key, "grader": "supervisor"}) == "tasks"
        for key in ("defense", "report"):
            assert col({"key": key, "grader": "supervisor"}) == "report"


class TestMezonsizTur:
    """Prod'da "4+2 | MaxP: surdotarjimonlik faoliyati" turida mezon yo'q edi (grading_rules={}).
    Foydalanuvchi qarori: barcha amaliyotlar uchun bitta baholash — standart 4+2 mezonlari."""

    def test_mezonsiz_turga_standart_4_plus_2(self) -> None:
        crit = grading._criteria_of(PracticeType(grading_rules={}))
        assert [(c["key"], c["max"]) for c in crit] == [
            ("attendance", 10),
            ("events", 20),
            ("tasks", 60),
            ("defense", 10),
        ]
        assert sum(c["max"] for c in crit) == 100

    def test_mezoni_bor_tur_ozgarmaydi(self) -> None:
        rules = {"criteria": [{"key": "attendance", "max": 20, "grader": "system"}]}
        crit = grading._criteria_of(PracticeType(grading_rules=rules))
        assert crit == rules["criteria"]

    def test_standart_mezonlar_nusxa(self) -> None:
        crit = grading._criteria_of(PracticeType(grading_rules=None))
        crit[0]["max"] = 999
        assert grading.DEFAULT_CRITERIA[0]["max"] == 10  # seed o'zgarib qolmaydi


class TestColumnMax:
    def _rows(self, *bds: dict[str, Any]) -> list[dict[str, Any]]:
        return [grading.qaydnoma_scores(b) for b in bds]

    def test_bir_xil_tur_sarlavhada(self) -> None:
        cm = records.qaydnoma_column_max(self._rows(_four(9, 15, 50, 8), _four(1, 2, 3, None)))
        assert cm == {"attendance": 10, "tasks": 80, "report": 10, "total": 100}

    def test_aralash_turlar_sarlavhada_yoq(self) -> None:
        cm = records.qaydnoma_column_max(self._rows(_four(9, 15, 50, 8), _field(14, 45, 15)))
        assert cm == {"attendance": None, "tasks": None, "report": None, "total": 100}

    def test_bosh_qaydnoma(self) -> None:
        assert records.qaydnoma_column_max([]) == dict.fromkeys(records.QAYDNOMA_MAX_COLUMNS)


def _row(name: str, b: dict[str, Any], **kw: Any) -> dict[str, Any]:
    return {
        "student_name": name,
        "direction_name": "Matematika",
        "group_name": "M-21",
        "course": 3,
        "practice_type_name": "4+2 amaliyoti",
        "object_name": "12-maktab",
        "start_date": date(2026, 9, 1),
        "end_date": date(2027, 5, 31),
        **grading.qaydnoma_scores(b),
        **kw,
    }


def _render(rows: list[dict[str, Any]], **kw: Any) -> str:
    ctx: dict[str, Any] = {
        "rows": rows,
        "col_max": records.qaydnoma_column_max(rows),
        "supervisor_name": "Sirojiddinov Odiljon",
        "academic_year_name": "2026-2027",
        "semester_label": "Kuzgi",
        "generated_at": "17.12.2026 14:05",
        "fail_grade": grading.FAIL_GRADE,
        **kw,
    }
    return _env.get_template("reports/supervisor_qaydnoma.html").render(**ctx)


class TestTemplate:
    def test_ustunlar_va_imzolar(self) -> None:
        html = _render([_row("Valiyev Ali", _four(9, 15, 50, 8))])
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
            "Fakultet dekani",
            "Amaliyot rahbari",
            "Baholash shkalasi: 90–100 ball — 5 (a'lo)",
            "59 ball va undan past — 0 (qoniqarsiz).",
            "01.09.2026 – 31.05.2027",
            "O'quv yili: 2026-2027",
            "Semestr: Kuzgi",
            "Jami: <strong>1</strong> ta talaba",
        ):
            assert text in html, text
        forbidden = (
            "Korxona",
            "Davomat %",
            "Talabalar amaliyoti",
            "Narmataliyev",
            "Qaydnoma bahosi",
        )
        for text in forbidden:
            assert text not in html, text

    def test_shrift_times_new_roman_va_markazlangan_sarlavha(self) -> None:
        html = _render([])
        assert '"Times New Roman", "Liberation Serif", Times, serif' in html
        assert "DejaVu" not in html
        header_css = re.search(r"\.header \{(.*?)\}", html, re.S)
        assert header_css and "text-align: center" in header_css.group(1)
        # @page hoshiyasidagi sahifa raqami body'dan meros olmaydi — alohida shrift
        bottom = re.search(r"@bottom-center \{(.*?)\}", html, re.S)
        assert bottom and "Times New Roman" in bottom.group(1)

    def test_dekan_ismi_bosh_chiziq(self) -> None:
        html = _render([])
        dean = html.split("Fakultet dekani:", 1)[1]
        assert "(F.I.Sh.)" in dean and "Sirojiddinov" not in dean

    def test_bir_xil_maksimum_sarlavhada(self) -> None:
        html = _render([_row("A", _four(9, 15, 50, 8)), _row("B", _four(10, 20, 60, 10))])
        assert "maks. 10" in html and "maks. 80" in html and "maks. 100" in html
        assert ">9<" in html and "9/10" not in html

    def test_aralash_turlarda_katakda_maksimum(self) -> None:
        html = _render([_row("A", _four(9, 15, 50, 8)), _row("B", _field(14, 45, 15))])
        assert "maks. 10<" not in html and "maks. 20<" not in html
        assert "maks. 100<" in html  # umumiy ball maksimumi ikkala turda ham 100
        assert "9/10" in html and "14/20" in html and "65/80" in html and "45/60" in html

    def test_baholanmagan_chiziqcha_va_yulduzcha(self) -> None:
        html = _render([_row("A", _four(10, 20, 60, None))])
        assert "* Baho yakunlangandan keyin" not in html
        html = _render([_row("A", _four(5, 20, 50, 10, final=90))])
        assert ">90*<" in html
        note = "* Baho yakunlangandan keyin ma'lumotlar o'zgargan — bahoni qayta yakunlash kerak"
        assert note in html

    def test_qr_berilmasa_joyi_bosh(self) -> None:
        html = _render([])
        assert "data:image/png" not in html and "@bottom-right" not in html

    def test_qr_va_hujjat_raqami(self) -> None:
        """B bosqichi: QR o'ng yuqorida, ostida va sahifa pastki o'ng burchagida hujjat raqami."""
        html = _render([], qr_data_uri="QUJD", doc_number="Q-2026-000001")
        assert 'src="data:image/png;base64,QUJD"' in html
        assert '<div class="doc-number">Q-2026-000001</div>' in html
        bottom_right = re.search(r"@bottom-right \{(.*?)\}", html, re.S)
        assert bottom_right and 'content: "Q-2026-000001"' in bottom_right.group(1)
        assert "Times New Roman" in bottom_right.group(1)


class _FakeDB:
    """Endpoint testlari uchun: faqat commit'lar soni kuzatiladi."""

    def __init__(self) -> None:
        self.commits = 0

    async def commit(self) -> None:
        self.commits += 1


class TestEndpoint:
    @pytest.fixture
    def env(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
        env: dict[str, Any] = {"rows": [], "ctx": None, "kw": None, "issue": None}
        # 05:00 UTC — Toshkentda 10:00
        env["sheet"] = SimpleNamespace(
            number="Q-2026-000007",
            token="tok-123",
            created_at=datetime(2026, 12, 17, 5, 0, tzinfo=UTC),
        )

        async def rows(db: Any, user: Any, **kw: Any) -> list[dict[str, Any]]:
            env["kw"] = kw
            return env["rows"]

        async def year_name(db: Any, **kw: Any) -> str:
            return "2026-2027"

        async def issue(db: Any, **kw: Any) -> Any:
            env["issue"] = kw
            return env["sheet"] if kw["rows"] else None

        def render(ctx: dict[str, Any]) -> bytes:
            env["ctx"] = ctx
            return b"%PDF-1.7"

        monkeypatch.setattr(records, "supervisor_qaydnoma_rows", rows)
        monkeypatch.setattr(records, "qaydnoma_year_name", year_name)
        monkeypatch.setattr(sup_api.grade_sheet_svc, "issue", issue)
        monkeypatch.setattr(sup_api.pdf_svc, "render_supervisor_qaydnoma_pdf", render)
        return env

    def _user(self) -> Any:
        return SimpleNamespace(id=uuid4(), first_name="Odiljon", last_name="Sirojiddinov")

    def _call(self, db: Any, year: str | None, sem: Semester | None, aid: Any) -> Any:
        return asyncio.run(
            sup_api.my_qaydnoma_pdf(
                request=None,  # type: ignore[arg-type]
                db=db,
                user=self._user(),
                academic_year_id=year,
                semester=sem,
                assignment_id=aid,
            )
        )

    def test_yangi_shablon_va_fayl_nomi(self, env: dict[str, Any]) -> None:
        env["rows"] = [_row("A", _four(9, 15, 50, 8))]
        db = _FakeDB()
        resp = self._call(db, "all", Semester.FALL, None)
        assert resp.body == b"%PDF-1.7"
        assert re.search(
            r'filename="baholash_qaydnomasi_\d{8}_\d{4}\.pdf"', resp.headers["content-disposition"]
        )
        ctx = env["ctx"]
        assert ctx["supervisor_name"] == "Sirojiddinov Odiljon"
        assert ctx["academic_year_name"] == "2026-2027" and ctx["semester_label"] == "Kuzgi"
        assert ctx["col_max"] == {"attendance": 10, "tasks": 80, "report": 10, "total": 100}
        assert ctx["fail_grade"] == 0
        assert "head_of_practice_name" not in ctx

    def test_qr_raqam_va_hujjat_sanasi(self, env: dict[str, Any]) -> None:
        """B bosqichi: QR ichida ochiq tekshiruv manzili; «Shakllantirilgan» — hujjat yaratilgan
        sana (qayta yuklab olingan nusxada ham tekshiruv sahifasidagi bilan bir xil)."""
        env["rows"] = [_row("A", _four(9, 15, 50, 8))]
        db = _FakeDB()
        self._call(db, "all", Semester.FALL, None)
        ctx = env["ctx"]
        assert ctx["doc_number"] == "Q-2026-000007"
        assert ctx["qr_data_uri"] == qr.qr_base64(grade_sheet.verify_url("tok-123"))
        assert ctx["generated_at"] == "17.12.2026 10:00"
        assert db.commits == 1
        kw = env["issue"]
        filters = {"academic_year_id": "all", "semester": "fall", "assignment_id": None}
        assert kw["filters"] == filters
        assert kw["supervisor_name"] == "Sirojiddinov Odiljon"
        assert (kw["academic_year"], kw["semester"]) == ("2026-2027", "Kuzgi")
        assert kw["rows"] == env["rows"]

    def test_bosh_qaydnomada_qr_yoq(self, env: dict[str, Any]) -> None:
        db = _FakeDB()
        self._call(db, None, None, None)
        ctx = env["ctx"]
        assert ctx["qr_data_uri"] is None and ctx["doc_number"] is None
        assert re.fullmatch(r"\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}", ctx["generated_at"])
        assert db.commits == 0

    def test_begona_talaba_404(self, env: dict[str, Any]) -> None:
        with pytest.raises(HTTPException) as e:
            self._call(_FakeDB(), None, None, uuid4())
        assert e.value.status_code == 404
        assert env["ctx"] is None and env["issue"] is None
