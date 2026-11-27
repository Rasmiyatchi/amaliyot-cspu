"""Bir xil F.I.Sh.li talabalarni birlashtirish — DB'siz qism (2026-11-27).

Haqiqiy PostgreSQL bilan to'liq oqim: tests/test_student_merge_db.py (TEST_DATABASE_URL).
"""

import inspect
from types import SimpleNamespace
from typing import Any, get_args

import pytest
from app.api import deps
from app.api.v1 import student_merge as merge_api
from app.services import student_merge as svc
from sqlalchemy import UniqueConstraint
from sqlalchemy.dialects import postgresql


class TestNameKey:
    @pytest.mark.parametrize(
        ("a", "b"),
        [
            (("Valiyev", "Ali", "Olim o'g'li"), ("VALIYEV", "ali", "Olim oʻgʻli")),
            (("  Valiyev ", "Ali", "Olim  o’g’li"), ("Valiyev", " Ali", "olim o`g`li")),
            (("Karimova", "Dilnoza", None), ("Karimova", "Dilnoza", "")),
        ],
    )
    def test_bir_xil(self, a: tuple[Any, ...], b: tuple[Any, ...]) -> None:
        assert svc.name_key(*a) == svc.name_key(*b)

    def test_farqli(self) -> None:
        assert svc.name_key("Valiyev", "Ali", "Olim o'g'li") != svc.name_key(
            "Valiyev", "Ali", "Salim o'g'li"
        )
        assert svc.name_key("Valiyev", "Ali", None) != svc.name_key("Valiyev", "Ali", "Olim")

    def test_sql_kalit(self) -> None:
        sql = str(
            svc._name_key_sql().compile(
                dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
            )
        )
        assert "concat_ws" in sql and "regexp_replace" in sql and "lower" in sql
        # 6 xil apostrof — har biri alohida replace(); + bitta regexp_replace
        assert sql.count("replace(") == 7


class TestFkInventory:
    """Yangi jadval talaba/hisobga bog'lansa — bu test birlashtirish qoidasini qayta ko'rib
    chiqishni eslatadi (unikal cheklov ko'chirishni buzmasin)."""

    def test_talaba_boglanishlari(self) -> None:
        cols = {(c.table.name, c.name) for c in svc.fk_columns("students")}
        assert cols == {
            ("practice_assignments", "student_id"),
            ("practice_applications", "student_id"),
            ("inquiries", "student_id"),
            ("student_daily_hours", "student_id"),
        }

    def _unique_with(self, col: Any) -> list[str]:
        return [
            str(c.name)
            for c in col.table.constraints
            if isinstance(c, UniqueConstraint) and c.columns.contains_column(col)
        ] + (["column-unique"] if col.unique else [])

    def test_talaba_unikallari_faqat_kunlik_soat(self) -> None:
        uniques = {
            c.table.name: self._unique_with(c)
            for c in svc.fk_columns("students")
            if self._unique_with(c)
        }
        # Faqat shu — merge_students uni alohida hal qiladi (asosiy profilnikisi qoladi)
        assert uniques == {"student_daily_hours": ["uq_student_daily_hours_student_date"]}

    def test_hisob_boglanishlari_kochirish_xavfsiz(self) -> None:
        moved = svc._user_fk_columns()
        names = {(c.table.name, c.name) for c in moved}
        # Sessiyalar va tasdiq kodlari HECH QACHON asosiy hisobga o'tmaydi
        assert ("refresh_tokens", "user_id") not in names
        assert ("email_verifications", "user_id") not in names
        assert ("students", "user_id") not in names
        assert ("notifications", "user_id") in names
        # Audit jurnali append-only (DB trigger) — ko'chirilmaydi, hisob o'chganda NULL bo'ladi
        assert ("audit_logs", "actor_user_id") not in names
        assert ("contracts", "created_by_id") in names  # RESTRICT — ko'chmasa o'chirish yiqilardi
        assert ("attendance_overrides", "super_admin_id") in names
        # Ko'chiriladigan ustunlarda unikal cheklov yo'q — UPDATE to'qnashmaydi
        assert [n for c in moved for n in self._unique_with(c)] == []


def _u(**kw: Any) -> Any:
    base = {
        "email": None,
        "is_email_verified": False,
        "phone": None,
        "avatar_url": None,
        "device_id": None,
    }
    base.update(kw)
    return SimpleNamespace(**base)


def _s(**kw: Any) -> Any:
    base = dict.fromkeys(svc.STUDENT_FILL_FIELDS)
    base.update(kw)
    return SimpleNamespace(**base)


class TestFills:
    def test_bosh_asosiy_toldiriladi(self) -> None:
        su = _u(
            email="a@b.uz",
            is_email_verified=True,
            phone="+998901234567",
            avatar_url="/x.jpg",
            device_id="d1",
        )
        out = svc._fills(_s(), _u(), _s(region="Toshkent", gender="male"), su)
        assert out == ["email", "phone", "avatar_url", "device", "gender", "region"]

    def test_asosiy_maydonlar_saqlanadi(self) -> None:
        pu = _u(
            email="p@b.uz",
            is_email_verified=True,
            phone="+998",
            avatar_url="/p.jpg",
            device_id="dp",
        )
        su = _u(
            email="s@b.uz",
            is_email_verified=True,
            phone="+999",
            avatar_url="/s.jpg",
            device_id="ds",
        )
        assert svc._fills(_s(region="A"), pu, _s(region="B"), su) == []

    def test_tasdiqlangan_email_tasdiqlanmagandan_ustun(self) -> None:
        pu = _u(email="p@b.uz", is_email_verified=False)
        assert svc._fills(_s(), pu, _s(), _u(email="s@b.uz", is_email_verified=True)) == ["email"]
        # Ikkalasi ham tasdiqlanmagan — asosiyniki qoladi
        assert svc._fills(_s(), pu, _s(), _u(email="s@b.uz")) == []


class TestEndpoints:
    @pytest.mark.parametrize("fn", [merge_api.list_duplicates, merge_api.merge])
    def test_faqat_super_admin(self, fn: Any) -> None:
        params = inspect.signature(fn).parameters
        ann = next(p.annotation for p in params.values() if p.annotation is deps.RequireSuperAdmin)
        dep = get_args(ann)[1].dependency
        roles = next(
            c.cell_contents for c in (dep.__closure__ or ()) if isinstance(c.cell_contents, list)
        )
        assert [r.value for r in roles] == ["super_admin"]

    def test_hemis_importiga_tegilmagan(self) -> None:
        """Birlashtirish moduli HEMIS servisini ishlatmaydi va o'zgartirmaydi."""
        src = inspect.getsource(svc) + inspect.getsource(merge_api)
        assert "app.services.hemis" not in src and "from app.services import hemis" not in src
