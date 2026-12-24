"""Monitoring → Tahlil: Excel hisobotlar (2026-12-03). DB talab qilinmaydi.

Tekshiriladi: umumiy shakl (sarlavha qatorlari, formatlash, JAMI, chop etish sozlamalari),
qatorlarni yig'ish qoidalari, fayl nomi, ruxsatlar (Monitoring huquqi), fakultet doirasi,
filtr parametrlari va tezlik cheklovi.
"""

import asyncio
import re
from io import BytesIO
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from app.api.deps import get_current_user, require_permission
from app.api.v1 import reports as reports_api
from app.db.session import get_db
from app.models.enums import AssignmentStatus, Semester, UserRole
from app.services import excel_reports as svc
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy.dialects import postgresql

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _ws(content: bytes) -> Any:
    return load_workbook(BytesIO(content)).active


def _row(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "assignment_id": uuid4(),
        "student_id": uuid4(),
        "status": AssignmentStatus.ACTIVE,
        "student_name": "Aliyev Ali",
        "faculty_id": None,
        "faculty_name": "Fizika",
        "direction_name": "Fizika ta'limi",
        "group_name": "301",
        "course": 3,
        "supervisor_id": uuid4(),
        "supervisor_name": "Karimov Bek",
        "practice_type_name": "Pedagogik amaliyot",
        "object_key": ("org", uuid4()),
        "object_name": "48-maktab",
        "object_address": "Toshkent, Chirchiq, Amir Temur 1",
        "object_head": "Rahimov Olim",
    }
    base.update(kw)
    return base


# ─── Umumiy Excel shakli ──────────────────────────────────────────────────────


class TestWorkbookLayout:
    def _sheet(self, rows: list[list[Any]], **kw: Any) -> svc.Sheet:
        return svc.Sheet(
            title="Rahbarlar hisoboti",
            sheet_name="Rahbarlar",
            columns=[svc.Column("Fakultet"), svc.Column("Talaba soni")],
            rows=rows,
            filters_summary="O'quv yili: 2025-2026",
            **kw,
        )

    def test_sarlavha_qatorlari_va_jadval_5_qatordan(self) -> None:
        ws = _ws(svc.build_workbook(self._sheet([["Fizika", 3], ["Kimyo", 2]], totals={1: "SUM"})))
        assert ws.title == "Rahbarlar"
        assert ws["A1"].value == svc.UNIVERSITY_NAME
        assert ws["A1"].font.b and ws["A1"].font.sz == 14
        assert ws["A1"].alignment.horizontal == "center"
        assert ws["A2"].value == "Rahbarlar hisoboti" and ws["A2"].font.sz == 12
        assert re.fullmatch(r"Sana: \d{2}\.\d{2}\.\d{4}", ws["A3"].value)
        assert ws["A3"].alignment.horizontal == "right"
        merged = {str(r) for r in ws.merged_cells.ranges}
        assert {"A1:C1", "A2:C2", "A3:C3"} <= merged
        # 5-qator — jadval sarlavhasi: qalin, kulrang fon, chegara
        assert [c.value for c in ws[5]] == ["T/R", "Fakultet", "Talaba soni"]
        for c in ws[5]:
            assert c.font.b
            assert c.fill.start_color.rgb.endswith(svc.HEADER_FILL)
            assert c.border.left.style == "thin"
        # Ma'lumot 6-qatordan, T/R avtomatik
        assert [c.value for c in ws[6]] == [1, "Fizika", 3]
        assert [c.value for c in ws[7]] == [2, "Kimyo", 2]
        # JAMI — SUM formulasi
        assert ws["B8"].value == "JAMI"
        assert ws["C8"].value == "=SUM(C6:C7)"
        assert ws["C8"].font.b

    def test_chop_etish_sozlamalari(self) -> None:
        ws = _ws(svc.build_workbook(self._sheet([["Fizika", 3]])))
        assert ws.page_setup.orientation == "landscape"
        assert int(ws.page_setup.paperSize) == 9  # A4
        assert ws.page_margins.left == pytest.approx(0.2)
        assert ws.print_title_rows == "$5:$5"
        assert ws.oddFooter.center.text == "&P / &N"
        assert ws.freeze_panes == "A6"
        assert ws.column_dimensions["B"].width >= len("Fakultet")

    def test_bosh_jadval_xatosiz(self) -> None:
        ws = _ws(svc.build_workbook(self._sheet([], totals={1: "SUM"})))
        assert [c.value for c in ws[5]] == ["T/R", "Fakultet", "Talaba soni"]
        assert ws["B6"].value == "JAMI" and ws["C6"].value == 0

    def test_foiz_formati_va_bosh_foiz(self) -> None:
        sheet = svc.Sheet(
            title="Davomat hisoboti",
            sheet_name="Davomat",
            columns=[svc.Column("F.I.Sh."), svc.Column("Davomat (%)", number_format="0.0%")],
            rows=[["A", 85], ["B", None]],
            totals={1: None},
            totals_label="O'rtacha davomat",
        )
        ws = _ws(svc.build_workbook(sheet))
        assert ws["C6"].value == pytest.approx(0.85) and ws["C6"].number_format == "0.0%"
        assert ws["C7"].value == svc.DASH
        assert ws["C8"].value == svc.DASH  # o'rtacha yo'q — "—"


class TestRealDataSafety:
    """Haqiqiy ma'lumotdagi xavfli matnlar hisobotni buzmasligi kerak."""

    def _build(self, rows: list[list[Any]]) -> Any:
        sheet = svc.Sheet(
            title="T",
            sheet_name="S",
            columns=[svc.Column("Nomi"), svc.Column("Soni")],
            rows=rows,
            totals={1: "SUM"},
        )
        return _ws(svc.build_workbook(sheet))

    def test_boshqaruv_belgilari_olib_tashlanadi(self) -> None:
        ws = self._build([["Ali\x0bVali\x00", 1]])
        assert ws["B6"].value == "AliVali"

    def test_formula_inyeksiyasi_matn_bolib_qoladi(self) -> None:
        evil = '=HYPERLINK("http://x","bosing")'
        ws = self._build([[evil, 1]])
        assert ws["B6"].value == evil and ws["B6"].data_type == "s"
        # O'zimizning JAMI formulamiz esa formula bo'lib qoladi
        assert ws["C7"].value == "=SUM(C6:C6)" and ws["C7"].data_type == "f"

    def test_davomat_sorovi_bolaklanadi(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from datetime import date

        from app.services import attendance as attendance_svc

        async def no_sync(_db: Any) -> int:
            return 0

        monkeypatch.setattr(attendance_svc, "sync_missed_attendance_days", no_sync)
        monkeypatch.setattr(svc, "IN_CHUNK", 2)
        rows = [
            _row(start_date=date(2026, 9, 1), end_date=date(2026, 9, 30), required_weekdays=[1])
            for _ in range(5)
        ]
        db = _Db([_Rows([]) for _ in range(3)])
        asyncio.run(svc.attach_attendance(db, rows))  # type: ignore[arg-type]
        assert db.results == []  # 5 ta id, bo'lagi 2 — aynan 3 ta so'rov
        assert all(r["days_present"] == 0 and r["percent"] == 0 for r in rows)


class TestReportRows:
    def test_rahbarlar_guruhlash_va_tartib(self) -> None:
        s1 = uuid4()
        rows = [
            _row(student_id=s1, supervisor_name="Bakirov B"),
            _row(student_id=s1, supervisor_name="Bakirov B"),  # o'sha talaba — bir marta
            _row(supervisor_name="Bakirov B"),
            _row(supervisor_id=None, supervisor_name=svc.NO_SUPERVISOR),
            _row(supervisor_name="Abdullayev A"),
        ]
        out = svc.leaders_rows(rows)
        assert [r[4] for r in out] == ["Abdullayev A", "Bakirov B", svc.NO_SUPERVISOR]
        assert [r[3] for r in out] == [1, 2, 1]
        assert out[0][:3] == ["Fizika", "301", 3]

    def test_umumiy_qator_ustunlari(self) -> None:
        out = svc.general_rows([_row()])
        assert out == [
            [
                "Aliyev Ali",
                "Fizika",
                "Fizika ta'limi",
                "301",
                "Karimov Bek",
                "48-maktab",
                "Toshkent, Chirchiq, Amir Temur 1",
                "Rahimov Olim",
                "Pedagogik amaliyot",
            ]
        ]

    def test_obyektlar_kamayish_tartibida(self) -> None:
        big, small = ("org", uuid4()), ("area", uuid4())
        rows = [
            _row(object_key=small, object_name="Hudud", object_head=svc.DASH, faculty_name="Kimyo"),
            _row(object_key=big, faculty_name="Fizika"),
            _row(object_key=big, faculty_name="Biologiya", practice_type_name="Malakaviy"),
            _row(object_key=None),  # obyektsiz — hisobga olinmaydi
        ]
        out = svc.objects_rows(rows)
        assert [r[0] for r in out] == ["48-maktab", "Hudud"]
        assert out[0][3] == 2
        assert out[0][4] == "Biologiya, Fizika"
        assert out[0][5] == "Malakaviy, Pedagogik amaliyot"
        assert out[1][2] == svc.DASH

    def test_manzil_va_ism(self) -> None:
        assert svc.join_address("Toshkent", None, " ") == "Toshkent"
        assert svc.join_address(None, None) == svc.DASH
        assert svc.full_name("Aliyev", "Ali", None) == "Aliyev Ali"


class TestFills:
    def test_davomat_ranglari(self) -> None:
        assert svc._attendance_fill(7, 79) == svc.RED_FILL
        assert svc._attendance_fill(7, 80) == svc.GREEN_FILL
        assert svc._attendance_fill(7, 100) == svc.GREEN_FILL
        assert svc._attendance_fill(7, None) is None
        assert svc._attendance_fill(4, 10) is None

    def test_biriktirilmagan_sariq(self) -> None:
        assert svc._unassigned_fill(3, 5) == svc.YELLOW_FILL
        assert svc._unassigned_fill(3, 0) is None
        assert svc._unassigned_fill(2, 5) is None


def test_fayl_nomi_sana_bilan() -> None:
    from datetime import date

    assert svc.report_filename("Rahbarlar_hisoboti", date(2026, 12, 3)) == (
        "Rahbarlar_hisoboti_2026-12-03.xlsx"
    )
    assert {s.filename_prefix for s in svc.REPORTS.values()} == {
        "Rahbarlar_hisoboti",
        "Umumiy_hisobot",
        "Davomat_hisoboti",
        "Obyektlar_hisoboti",
        "Fakultet_statistika",
    }


# ─── SQL filtrlari ────────────────────────────────────────────────────────────


def _sql(stmt: Any) -> str:
    return str(stmt.compile(dialect=postgresql.dialect()))


class TestAssignmentSelect:
    def _rf(self, **kw: Any) -> svc.ResolvedFilters:
        base: dict[str, Any] = {
            "year_id": None,
            "semester": None,
            "faculty_id": None,
            "course": None,
            "practice_type_id": None,
        }
        base.update(kw)
        return svc.ResolvedFilters(**base)

    def test_bekor_va_arxiv_chiqmaydi(self) -> None:
        sql = _sql(svc.assignment_select(self._rf(), svc.REPORT_STATUSES))
        assert "practice_assignments.status IN" in sql
        assert "practice_assignments.is_archived IS false" in sql
        assert "academic_year_id =" not in sql
        assert "cancelled" not in str(svc.REPORT_STATUSES)

    def test_filtrlar(self) -> None:
        sql = _sql(
            svc.assignment_select(
                self._rf(
                    year_id=uuid4(),
                    semester=Semester.FALL,
                    faculty_id=uuid4(),
                    course=3,
                    practice_type_id=uuid4(),
                ),
                svc.REPORT_STATUSES,
            )
        )
        assert "practice_assignments.academic_year_id =" in sql
        assert "practice_assignments.semester =" in sql
        assert "practice_assignments.practice_type_id =" in sql
        assert re.search(r"directions_\d+\.faculty_id =", sql)
        assert "coalesce(practice_assignments.course, groups_1.course) =" in sql


class _Db:
    def __init__(self, results: list[Any]) -> None:
        self.results = list(results)

    async def execute(self, _stmt: Any) -> Any:
        return self.results.pop(0)


class _Rows:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def all(self) -> list[Any]:
        return self._rows


def test_fakultet_statistikasi_jami() -> None:
    f1, f2 = uuid4(), uuid4()
    sup = uuid4()
    obj = ("org", uuid4())
    db = _Db([_Rows([(f1, "Fizika", 10, 7, 1), (f2, "Kimyo", 4, 4, 0)])])
    rows = [
        _row(faculty_id=f1, supervisor_id=sup, object_key=obj, percent=80),
        _row(faculty_id=f2, supervisor_id=sup, object_key=obj, percent=60),
        _row(faculty_id=f1, supervisor_id=None, object_key=None, percent=None),
    ]
    rf = TestAssignmentSelect()._rf()
    stats, overall = asyncio.run(svc.faculty_stats(db, rf, rows))  # type: ignore[arg-type]
    fiz, kim = stats
    # 2-OTM (saytda amaliyot o'tmaydi) biriktirilmaganlarga kirmaydi
    assert (fiz.total, fiz.assigned, fiz.exempt, fiz.unassigned) == (10, 7, 1, 2)
    assert (kim.total, kim.assigned, kim.unassigned) == (4, 4, 0)
    assert len(fiz.supervisors) == 1 and svc._mean(fiz.percents) == 80.0
    # JAMI: talabalar yig'indi, rahbar/obyekt takrorsiz, davomat — oddiy o'rtacha
    assert (overall.total, overall.assigned, overall.exempt) == (14, 11, 1)
    assert len(overall.supervisors) == 1 and len(overall.objects) == 1
    assert svc._mean(overall.percents) == 70.0


# ─── Ruxsatlar, filtr parametrlari, tezlik cheklovi ───────────────────────────


def _user(role: UserRole, perms: list[str] | None = None, faculty_id: UUID | None = None) -> Any:
    return SimpleNamespace(
        id=uuid4(), role=role, permissions=perms or [], faculty_id=faculty_id, username="u"
    )


class TestPermission:
    def _check(self, user: Any) -> Any:
        return asyncio.run(require_permission("monitoring")(user))

    def test_talaba_va_rahbar_403(self) -> None:
        for role in (UserRole.STUDENT, UserRole.SUPERVISOR):
            with pytest.raises(HTTPException) as e:
                self._check(_user(role))
            assert e.value.status_code == 403

    def test_monitoring_huquqisiz_admin_403(self) -> None:
        with pytest.raises(HTTPException) as e:
            self._check(_user(UserRole.ADMIN, ["practice"]))
        assert e.value.status_code == 403

    def test_ruxsat_borlar(self) -> None:
        assert self._check(_user(UserRole.ADMIN, ["monitoring"]))
        assert self._check(_user(UserRole.SUPER_ADMIN))


class TestRateLimit:
    def test_5_tadan_keyin_429_va_daqiqadan_keyin_ochiladi(self) -> None:
        uid = uuid4()
        for i in range(5):
            reports_api.check_rate_limit(uid, now=1000.0 + i)
        with pytest.raises(HTTPException) as e:
            reports_api.check_rate_limit(uid, now=1010.0)
        assert e.value.status_code == 429
        assert e.value.headers is not None and int(e.value.headers["Retry-After"]) >= 1
        # Boshqa foydalanuvchiga ta'sir qilmaydi
        reports_api.check_rate_limit(uuid4(), now=1010.0)
        # Birinchi so'rovdan 60 soniya o'tgach — yana ruxsat
        reports_api.check_rate_limit(uid, now=1060.5)


class TestQueryParams:
    def test_yil_parametri(self) -> None:
        assert reports_api.report_query(academic_year_id=None).academic_year_id is None
        assert reports_api.report_query(academic_year_id="all").academic_year_id == "all"
        yid = uuid4()
        assert reports_api.report_query(academic_year_id=str(yid)).academic_year_id == yid
        with pytest.raises(HTTPException) as e:
            reports_api.report_query(academic_year_id="2025")
        assert e.value.status_code == 422


# ─── Endpoint (HTTP) — DB'siz, builder almashtirilgan ─────────────────────────


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Any:
    captured: dict[str, Any] = {}

    async def fake_resolve(_db: Any, f: svc.ReportFilters) -> svc.ResolvedFilters:
        captured["filters"] = f
        return svc.ResolvedFilters(
            year_id=None, semester=None, faculty_id=f.faculty_id, course=None, practice_type_id=None
        )

    async def fake_builder(_db: Any, _rf: svc.ResolvedFilters) -> svc.Sheet:
        return svc.Sheet(title="T", sheet_name="S", columns=[svc.Column("A")], rows=[["x"]])

    monkeypatch.setattr(svc, "resolve_filters", fake_resolve)
    monkeypatch.setattr(
        svc,
        "REPORTS",
        {k: svc.ReportSpec(fake_builder, v.filename_prefix) for k, v in svc.REPORTS.items()},
    )
    reports_api._hits.clear()

    async def fake_db() -> Any:
        yield None

    app.dependency_overrides[get_db] = fake_db
    yield TestClient(app), captured
    app.dependency_overrides.clear()
    reports_api._hits.clear()


# Faqat hisobot router'i bor kichik ilova — asosiy ilovaning middleware'lari (bazaga
# murojaat qiladiganlari) testga aralashmaydi
app = FastAPI()
app.include_router(reports_api.router, prefix="/api/v1")


@pytest.mark.parametrize(
    ("kind", "prefix"),
    [
        ("leaders", "Rahbarlar_hisoboti"),
        ("general", "Umumiy_hisobot"),
        ("attendance", "Davomat_hisoboti"),
        ("objects", "Obyektlar_hisoboti"),
        ("faculty-stats", "Fakultet_statistika"),
    ],
)
def test_endpoint_excel_javobi(client: Any, kind: str, prefix: str) -> None:
    tc, _ = client
    app.dependency_overrides[get_current_user] = lambda: _user(UserRole.SUPER_ADMIN)
    r = tc.get(f"/api/v1/reports/{kind}/excel")
    assert r.status_code == 200
    assert r.headers["content-type"] == XLSX_MIME
    assert re.fullmatch(
        rf'attachment; filename="{prefix}_\d{{4}}-\d{{2}}-\d{{2}}\.xlsx"',
        r.headers["content-disposition"],
    )
    assert _ws(r.content)["A1"].value == svc.UNIVERSITY_NAME


def test_endpoint_talaba_403(client: Any) -> None:
    tc, _ = client
    app.dependency_overrides[get_current_user] = lambda: _user(UserRole.STUDENT)
    assert tc.get("/api/v1/reports/leaders/excel").status_code == 403


def test_endpoint_fakultet_admini_faqat_oz_fakulteti(client: Any) -> None:
    tc, captured = client
    own = uuid4()
    app.dependency_overrides[get_current_user] = lambda: _user(UserRole.ADMIN, ["monitoring"], own)
    r = tc.get(f"/api/v1/reports/general/excel?faculty_id={uuid4()}&course=3")
    assert r.status_code == 200
    assert captured["filters"].faculty_id == own
    assert captured["filters"].course == 3


def test_endpoint_tezlik_cheklovi(client: Any) -> None:
    tc, _ = client
    user = _user(UserRole.SUPER_ADMIN)
    app.dependency_overrides[get_current_user] = lambda: user
    codes = [tc.get("/api/v1/reports/objects/excel").status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]


def test_endpoint_notogri_kurs_422(client: Any) -> None:
    tc, _ = client
    app.dependency_overrides[get_current_user] = lambda: _user(UserRole.SUPER_ADMIN)
    assert tc.get("/api/v1/reports/leaders/excel?course=9").status_code == 422
