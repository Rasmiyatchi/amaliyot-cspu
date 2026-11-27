"""Davomat dashboardi (2026-11-26): kesimlar, oddiy o'rtacha (B varianti), 60% chegara,
holat qamrovi va fakultet cheklovi. DB talab qilinmaydi."""

import asyncio
import re
from datetime import date, timedelta
from typing import Any
from uuid import uuid4

import pytest
from app.schemas.attendance import AttendanceDashboard
from app.services import attendance_dashboard as svc
from app.services.attendance_stats import compute_percent
from sqlalchemy.dialects import postgresql

F1, F2 = uuid4(), uuid4()
D1, D2 = uuid4(), uuid4()
G1, G2, G3 = uuid4(), uuid4(), uuid4()


def _row(percent: int | None, *, fac: Any, dir_: Any, grp: Any, course: int | None) -> dict:
    return {
        "assignment_id": uuid4(),
        "student_id": uuid4(),
        "percent": percent,
        "green_to_date": 0 if percent is None else percent // 10,
        "expected_days": None if percent is None else 10,
        "faculty_id": fac,
        "faculty_name": {F1: "Fizika", F2: "Tarix", None: None}[fac],
        "direction_id": dir_,
        "direction_name": {D1: "Fizika ta'limi", D2: "Tarix ta'limi", None: None}[dir_],
        "direction_code": "6011",
        "group_id": grp,
        "group_name": {G1: "101", G2: "102", G3: "201", None: None}[grp],
        "course": course,
    }


@pytest.fixture
def rows() -> list[dict]:
    return [
        _row(100, fac=F1, dir_=D1, grp=G1, course=1),
        _row(50, fac=F1, dir_=D1, grp=G1, course=1),
        _row(90, fac=F1, dir_=D1, grp=G2, course=2),
        _row(None, fac=F1, dir_=D1, grp=G2, course=2),  # hali boshlanmagan
        _row(30, fac=F2, dir_=D2, grp=G3, course=2),
        _row(70, fac=F2, dir_=D2, grp=G3, course=2),
    ]


def _by_name(buckets: list[dict], name: Any) -> dict:
    return next(b for b in buckets if b["name"] == name)


class TestBuild:
    def test_umumiy(self, rows: list[dict]) -> None:
        o = svc.build_dashboard(rows)["overall"]
        assert o["assignments"] == 6
        assert o["measured"] == 5
        assert o["not_started"] == 1
        # B varianti: (100+50+90+30+70)/5 = 68
        assert o["percent"] == 68
        assert o["below_threshold"] == 2  # 50 va 30

    def test_fakultetlar_oddiy_ortacha(self, rows: list[dict]) -> None:
        f = svc.build_dashboard(rows)["faculties"]
        assert _by_name(f, "Fizika")["percent"] == 80  # (100+50+90)/3 — boshlanmagani kirmaydi
        assert _by_name(f, "Tarix")["percent"] == 50  # (30+70)/2
        assert _by_name(f, "Fizika")["not_started"] == 1

    def test_guruh_va_kurs(self, rows: list[dict]) -> None:
        d = svc.build_dashboard(rows)
        assert _by_name(d["groups"], "101")["percent"] == 75
        assert _by_name(d["groups"], "102")["percent"] == 90
        courses = {b["course"]: b for b in d["courses"]}
        assert courses[1]["percent"] == 75
        assert courses[2]["percent"] == round((90 + 30 + 70) / 3)
        assert [b["course"] for b in d["courses"]] == [1, 2]

    def test_yonalish_kontekst(self, rows: list[dict]) -> None:
        d = _by_name(svc.build_dashboard(rows)["directions"], "Fizika ta'limi")
        assert d["faculty_name"] == "Fizika"
        assert d["code"] == "6011"

    def test_hech_biri_olchanmagan(self) -> None:
        out = svc.build_dashboard([_row(None, fac=F1, dir_=D1, grp=G1, course=1)])
        assert out["overall"]["percent"] is None
        assert out["faculties"][0]["percent"] is None

    def test_guruhsiz_talaba(self) -> None:
        out = svc.build_dashboard([_row(40, fac=None, dir_=None, grp=None, course=None)])
        assert out["faculties"][0]["id"] is None
        assert out["faculties"][0]["below_threshold"] == 1

    def test_bosh(self) -> None:
        out = svc.build_dashboard([])
        assert out["overall"]["assignments"] == 0
        assert out["faculties"] == []

    def test_sxema(self, rows: list[dict]) -> None:
        AttendanceDashboard.model_validate(svc.build_dashboard(rows))

    def test_chegara_qatiy_kichik(self) -> None:
        out = svc.build_dashboard([_row(60, fac=F1, dir_=D1, grp=G1, course=1)])
        assert out["overall"]["below_threshold"] == 0  # 60% — past emas


def _where(stmt: Any) -> str:
    sql = " ".join(str(stmt.compile(dialect=postgresql.dialect())).lower().split())
    parts = re.split(r"\swhere\s", sql)
    return parts[-1]


class TestLoadRows:
    @pytest.fixture
    def run(self, monkeypatch: pytest.MonkeyPatch) -> Any:
        executed: list[Any] = []
        today = date(2026, 11, 26)

        async def no_sync(db: Any) -> int:
            return 0

        monkeypatch.setattr(svc, "sync_missed_attendance_days", no_sync)
        monkeypatch.setattr(svc, "today_uzb", lambda: today)

        class _Result:
            def __init__(self, data: list[dict]) -> None:
                self.data = data

            def mappings(self) -> "_Result":
                return self

            def all(self) -> list[dict]:
                return self.data

        class _Db:
            def __init__(self, data: list[dict]) -> None:
                self.data = data

            async def execute(self, stmt: Any) -> _Result:
                executed.append(stmt)
                return _Result(self.data)

        def _run(data: list[dict] | None = None, **filters: Any) -> tuple[list[dict], Any]:
            out = asyncio.run(svc.load_rows(_Db(data or []), **filters))  # type: ignore[arg-type]
            return out, executed[-1]

        return _run

    def test_standart_faqat_faol_arxivsiz(self, run: Any) -> None:
        _, stmt = run()
        where = _where(stmt)
        assert "practice_assignments.status in" in where
        assert "practice_assignments.is_archived is false" in where
        params = stmt.compile(dialect=postgresql.dialect()).params
        flat = [getattr(x, "value", x) for v in params.values() if isinstance(v, list) for x in v]
        assert flat == ["active"]  # yakunlangan/qoralama/bekor qilinganlar emas

    def test_qamrov_faol_va_yakunlangan(self, run: Any) -> None:
        _, stmt = run(scope="active_completed")
        params = stmt.compile(dialect=postgresql.dialect()).params
        flat = [getattr(x, "value", x) for v in params.values() if isinstance(v, list) for x in v]
        assert sorted(flat) == ["active", "completed"]

    def test_fakultet_va_filtrlar(self, run: Any) -> None:
        _, stmt = run(faculty_id=uuid4(), academic_year_id=uuid4(), practice_type_id=uuid4())
        where = _where(stmt)
        assert "faculty_id =" in where
        assert "practice_assignments.academic_year_id =" in where
        assert "practice_assignments.practice_type_id =" in where

    def test_foiz_jadval_bilan_bir_xil(self, run: Any) -> None:
        start = date(2026, 11, 2)  # Dushanba
        data = [
            {
                "assignment_id": uuid4(),
                "student_id": uuid4(),
                "start_date": start,
                "end_date": start + timedelta(days=60),
                "required_weekdays": [1, 2, 3, 4, 5],
                "green_to_date": 12,
                "records_to_date": 19,
            }
        ]
        out, _ = run(data)
        expected = compute_percent(
            green=12,
            record_total=19,
            start=start,
            end=start + timedelta(days=60),
            weekdays=[1, 2, 3, 4, 5],
            upto=date(2026, 11, 26),
        )
        assert out[0]["percent"] == expected
        assert out[0]["expected_days"] == 19  # 2–26 noyabr ish kunlari
