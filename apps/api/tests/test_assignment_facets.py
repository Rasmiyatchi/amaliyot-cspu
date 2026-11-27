"""O'zaro bog'liq filtrlar (facets) va biriktirishlar ro'yxati filtri refaktori — 2026-11-26.

So'rovlar PostgreSQL dialektida kompilyatsiya qilinib tekshiriladi (DB talab qilinmaydi).
"""

import asyncio
import re
from typing import Any
from uuid import UUID, uuid4

import pytest
from app.models.academic import Direction, Group
from app.models.enums import AssignmentStatus, Semester
from app.models.practice_assignment import PracticeAssignment
from app.models.student import Student
from app.models.user import User
from app.schemas.practice_assignment import AssignmentFacets
from app.services import practice_assignment as svc
from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql


def _sql(stmt: Any) -> str:
    return " ".join(str(stmt.compile(dialect=postgresql.dialect())).lower().split())


def _where(stmt: Any) -> str:
    parts = re.split(r"\swhere\s", _sql(stmt), maxsplit=1)
    return parts[1] if len(parts) == 2 else ""


def _old_apply(stmt: Any, **f: Any) -> Any:
    """Refaktordan OLDINGI filtr mantig'i (qidiruvsiz) — natija o'zgarmaganini tekshirish uchun."""
    if f.get("faculty_id"):
        stmt = stmt.where(Direction.faculty_id == f["faculty_id"])
    if f.get("student_id"):
        stmt = stmt.where(PracticeAssignment.student_id == f["student_id"])
    if f.get("practice_type_id"):
        stmt = stmt.where(PracticeAssignment.practice_type_id == f["practice_type_id"])
    if f.get("academic_year_id"):
        stmt = stmt.where(PracticeAssignment.academic_year_id == f["academic_year_id"])
    if f.get("semester"):
        stmt = stmt.where(PracticeAssignment.semester == f["semester"])
    if f.get("organization_id"):
        stmt = stmt.where(PracticeAssignment.organization_id == f["organization_id"])
    if f.get("area_id"):
        stmt = stmt.where(PracticeAssignment.area_id == f["area_id"])
    if f.get("supervisor_id"):
        stmt = stmt.where(PracticeAssignment.supervisor_id == f["supervisor_id"])
    if f.get("group_id"):
        stmt = stmt.where(PracticeAssignment.group_id == f["group_id"])
    if f.get("direction_id"):
        stmt = stmt.where(Group.direction_id == f["direction_id"])
    if f.get("course") is not None:
        stmt = stmt.where(PracticeAssignment.course == f["course"])
    if f.get("status_filter"):
        stmt = stmt.where(PracticeAssignment.status == f["status_filter"])
    return stmt


def _all_filters() -> dict[str, Any]:
    return {
        "faculty_id": uuid4(),
        "student_id": uuid4(),
        "practice_type_id": uuid4(),
        "academic_year_id": uuid4(),
        "semester": Semester.SPRING,
        "organization_id": uuid4(),
        "area_id": uuid4(),
        "supervisor_id": uuid4(),
        "group_id": uuid4(),
        "direction_id": uuid4(),
        "course": 3,
        "status_filter": AssignmentStatus.ACTIVE,
    }


class TestRefactorRegression:
    @pytest.mark.parametrize(
        "filters",
        [
            {},
            {"course": 1},
            {"supervisor_id": uuid4(), "organization_id": uuid4()},
            _all_filters(),
        ],
    )
    def test_royxat_sql_ozgarmagan(self, filters: dict[str, Any]) -> None:
        base = svc._base_read_select()
        assert _sql(svc.apply_list_filters(base, **filters)) == _sql(_old_apply(base, **filters))

    def test_count_sql_ozgarmagan(self) -> None:
        filters = _all_filters()
        old = (
            select(func.count(PracticeAssignment.id))
            .join(Student, Student.id == PracticeAssignment.student_id)
            .join(User, User.id == Student.user_id)
            .outerjoin(Group, Group.id == PracticeAssignment.group_id)
            .outerjoin(Direction, Direction.id == Group.direction_id)
        )
        new = svc._filter_joins(
            select(func.count(PracticeAssignment.id)).select_from(PracticeAssignment)
        )
        assert _sql(svc.apply_list_filters(new, **filters)) == _sql(_old_apply(old, **filters))


class TestExclude:
    def test_ozi_chiqariladi_boshqalari_qoladi(self) -> None:
        sup, org = uuid4(), uuid4()
        stmt = svc.apply_list_filters(
            svc._base_read_select(),
            exclude=frozenset({"supervisor_id"}),
            supervisor_id=sup,
            organization_id=org,
        )
        where = _where(stmt)
        assert "practice_assignments.supervisor_id" not in where
        assert "practice_assignments.organization_id =" in where

    def test_fakultet_cheklovi_hech_qachon_chiqarilmaydi(self) -> None:
        stmt = svc.apply_list_filters(
            svc._base_read_select(),
            exclude=frozenset({"faculty_id", "direction_id"}),
            faculty_id=uuid4(),
        )
        assert "directions.faculty_id =" in _where(stmt)


class TestSearch:
    def test_ism_ikkala_tartibda_hemis_login(self) -> None:
        where = _where(svc.apply_list_filters(svc._base_read_select(), search="Aliyev Vali"))
        assert where.count(" like ") == 2  # F.I.Sh. ikkala tartibda (normallashtirilgan)
        assert "students.hemis_id ilike" in where
        assert "users.username ilike" in where
        assert "users.middle_name" in where
        assert "replace(" in where  # apostroflar olib tashlanadi

    def test_csv_eksport_bilan_bir_xil_qoida(self) -> None:
        from app.services.attendance import _search_clause

        assert _sql(svc._search_clause("Oʻgʻli")) == _sql(_search_clause("Oʻgʻli"))

    def test_bosh_qidiruv(self) -> None:
        where = _where(svc.apply_list_filters(svc._base_read_select(), search="  "))
        assert "like " not in where

    def test_maxsus_belgilar_escape(self) -> None:
        stmt = svc.apply_list_filters(svc._base_read_select(), search="12%_")
        params = stmt.compile(dialect=postgresql.dialect()).params
        assert any(isinstance(v, str) and "\\%" in v and "\\_" in v for v in params.values())


class TestFacetStatements:
    @pytest.fixture
    def statements(self) -> dict[str, Any]:
        """Haqiqiy `list_facets` chaqiriladi; soxta DB bajarilgan so'rovlarni yig'adi."""
        executed: list[Any] = []

        class _Result:
            def mappings(self) -> "_Result":
                return self

            def all(self) -> list[Any]:
                return []

        class _FakeDb:
            async def execute(self, stmt: Any) -> _Result:
                executed.append(stmt)
                return _Result()

        filters = {"supervisor_id": uuid4(), "organization_id": uuid4(), "course": 2}
        out = asyncio.run(svc.list_facets(_FakeDb(), **filters))  # type: ignore[arg-type]
        assert out["courses"] == []
        keys = ["organizations", "supervisors", "groups", "directions", "practice_types", "courses"]
        assert len(executed) == len(keys)
        return dict(zip(keys, executed, strict=True))

    def test_barcha_facetlar(self, statements: dict[str, Any]) -> None:
        assert set(statements) == {
            "organizations",
            "supervisors",
            "groups",
            "directions",
            "practice_types",
            "courses",
        }

    def test_supervizor_facet_oz_filtrisiz(self, statements: dict[str, Any]) -> None:
        sql = _sql(statements["supervisors"])
        where = _where(statements["supervisors"])
        assert "join supervisors on supervisors.id = practice_assignments.supervisor_id" in sql
        assert "practice_assignments.supervisor_id =" not in where
        assert "practice_assignments.organization_id =" in where
        assert "practice_assignments.course =" in where

    def test_tashkilot_facet(self, statements: dict[str, Any]) -> None:
        where = _where(statements["organizations"])
        assert "practice_assignments.organization_id =" not in where
        assert "practice_assignments.supervisor_id =" in where

    def test_rahbarlar_bolimi_boglanishi_ishlatilmaydi(self, statements: dict[str, Any]) -> None:
        # Faqat biriktirishlar — supervisor_organizations jadvali hech bir facet'da yo'q
        for stmt in statements.values():
            assert "supervisor_organizations" not in _sql(stmt)

    def test_bosh_qiymatlar_chiqariladi(self, statements: dict[str, Any]) -> None:
        assert "groups.id is not null" in _where(statements["groups"])
        assert "practice_assignments.course is not null" in _where(statements["courses"])


def test_facets_sxemasi() -> None:
    gid: UUID = uuid4()
    data = AssignmentFacets.model_validate(
        {
            "organizations": [{"id": str(uuid4()), "name": "48-maktab", "count": 12}],
            "supervisors": [],
            "groups": [{"id": str(gid), "name": "2301-01", "count": 3, "course": 3}],
            "directions": [{"id": str(uuid4()), "name": "Pedagogika", "count": 3, "code": "6011"}],
            "practice_types": [],
            "courses": [{"value": 3, "count": 3}],
        }
    )
    assert data.groups[0].course == 3
    assert data.organizations[0].code is None
