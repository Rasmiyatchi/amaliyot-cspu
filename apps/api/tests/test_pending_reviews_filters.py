"""Baholanmagan ishlar: kengaytirilgan filtrlar, qidiruv va faol biriktirish qoidasi (2026-11-26).

So'rovlar PostgreSQL dialektida SQL'ga kompilyatsiya qilinib tekshiriladi (DB talab qilinmaydi).
"""

import re
from datetime import date, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from app.core.clock import UZB_TZ
from app.models.enums import Semester
from app.schemas.pending_review import PendingReviewRow
from app.services import pending_reviews as svc
from sqlalchemy.dialects import postgresql


def _sql(stmt: Any) -> str:
    return str(stmt.compile(dialect=postgresql.dialect())).lower()


def _where(stmt: Any) -> str:
    """Faqat WHERE qismi (SELECT ustunlaridagi coalesce va h.k. aralashmasin)."""
    parts = re.split(r"\swhere\s", _sql(stmt), maxsplit=1)
    return " ".join(parts[1].split()) if len(parts) == 2 else ""


def _built(kind: svc.PendingKind = "tasks", **filters: Any) -> Any:
    stmt, title_col, submitted_col = svc._base(kind)
    return svc.apply_filters(stmt, title_col=title_col, submitted_col=submitted_col, **filters)


class TestActiveScope:
    @pytest.mark.parametrize("kind", ["tasks", "journals", "analyses"])
    def test_standart_faqat_faol(self, kind: svc.PendingKind) -> None:
        where = _where(_built(kind))
        assert "practice_assignments.status in" in where
        assert "practice_assignments.is_archived is false" in where

    @pytest.mark.parametrize("kind", ["tasks", "journals", "analyses"])
    def test_all_bekor_qilinganlar_ham(self, kind: svc.PendingKind) -> None:
        where = _where(_built(kind, scope="all"))
        assert "practice_assignments.status in" not in where
        assert "is_archived" not in where

    def test_faol_holatlar(self) -> None:
        assert {s.value for s in svc.ACTIVE_ASSIGNMENT_STATUSES} == {"draft", "active"}


class TestFilters:
    def test_filtrsiz_faqat_holat_shartlari(self) -> None:
        where = _where(_built(scope="all"))
        for col in (
            "faculty_id",
            "direction_id",
            "practice_type_id",
            "supervisor_id",
            "academic_year_id",
            "semester",
            "like",
        ):
            assert col not in where

    def test_har_bir_filtr_shart_qoshadi(self) -> None:
        where = _where(
            _built(
                faculty_id=uuid4(),
                direction_id=uuid4(),
                group_id=uuid4(),
                course=3,
                practice_type_id=uuid4(),
                supervisor_id=uuid4(),
                academic_year_id=uuid4(),
                semester=Semester.FALL,
            )
        )
        assert "directions.faculty_id =" in where
        assert "groups.direction_id =" in where
        assert "groups.id =" in where
        assert "coalesce(practice_assignments.course, groups.course) =" in where
        assert "practice_assignments.practice_type_id =" in where
        assert "practice_assignments.supervisor_id =" in where
        assert "practice_assignments.academic_year_id =" in where
        assert "practice_assignments.semester =" in where

    @pytest.mark.parametrize(
        ("kind", "col"),
        [
            ("tasks", "tasks.submitted_at"),
            ("journals", "journal_entries.updated_at"),
            ("analyses", "lesson_analyses.updated_at"),
        ],
    )
    def test_sana_oraligi_tur_ustuni_boyicha(self, kind: svc.PendingKind, col: str) -> None:
        where = _where(
            _built(kind, submitted_from=date(2026, 11, 1), submitted_to=date(2026, 11, 30))
        )
        assert f"{col} >=" in where
        assert f"{col} <" in where

    def test_kun_boshi_toshkent_vaqtida(self) -> None:
        start = svc._uzb_day_start(date(2026, 11, 26))
        assert start == datetime(2026, 11, 26, 0, 0, tzinfo=UZB_TZ)
        # "gacha" kuni ham kiradi: chegara keyingi kun boshi
        end = svc._uzb_day_start(date(2026, 11, 26) + timedelta(days=1))
        assert end - start == timedelta(days=1)


class TestSearch:
    def test_qidiruv_maydonlari(self) -> None:
        where = _where(_built(search="Aliyev"))
        # Talaba (2 tartib) + ish nomi + supervizor (2 tartib) + guruh — normallashtirilgan LIKE
        assert where.count(" like ") >= 7
        assert "students.hemis_id like" in where
        assert "task_templates.title" in where
        assert "groups.name" in where

    def test_dars_tahlili_fan_boyicha(self) -> None:
        where = _where(_built("analyses", search="biologiya"))
        assert "lesson_analyses.subject" in where

    def test_bosh_qidiruv_etiborsiz(self) -> None:
        assert " like " not in _where(_built(search="   "))

    def test_hemis_maxsus_belgilar_escape(self) -> None:
        stmt = _built(search="50%_x")
        params = stmt.compile(dialect=postgresql.dialect()).params
        assert any(isinstance(v, str) and "\\%" in v and "\\_" in v for v in params.values())


class TestRowSchema:
    def test_yangi_maydonlar_ixtiyoriy(self) -> None:
        # Eski javob shakli (direction_name/course'siz) ham qabul qilinadi
        row = PendingReviewRow(
            kind="tasks",
            id=uuid4(),
            title="Insho",
            assignment_id=uuid4(),
            student_id=uuid4(),
            student_hemis_id="123",
            student_full_name="Aliyev Vali",
        )
        assert row.direction_name is None
        assert row.course is None


def test_bosh_sahifa_soni_faol_qoida() -> None:
    """pending_counts ro'yxat bilan bir xil shartni ishlatadi."""
    sql = _sql(svc.active_assignment_clause())
    assert "practice_assignments.status in" in sql
    assert "is_archived is false" in sql
