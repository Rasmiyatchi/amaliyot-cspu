"""TZ "oxirgisi" (2026-11) testlari.

Item 1/2: bekor qilingan va arxivlangan amaliyotga tegishli davomat yozuvlari
talaba va supervizordan yashirilishi kerak (DBda saqlanadi, faqat adminlar ko'radi).
"""

from app.services.attendance import _base_day_select, _exclude_cancelled_archived


def _sql(stmt: object) -> str:
    return str(stmt.compile(compile_kwargs={"literal_binds": True})).lower()  # type: ignore[attr-defined]


class TestHideCancelledArchived:
    def test_filter_adds_cancelled_and_archived_predicates(self) -> None:
        filtered = _sql(_exclude_cancelled_archived(_base_day_select()))
        # Bekor qilingan status chiqarib tashlanadi
        assert "cancelled" in filtered
        # Arxivlangan yozuvlar chiqarib tashlanadi
        assert "is_archived" in filtered

    def test_base_select_has_no_such_filter(self) -> None:
        base = _sql(_base_day_select())
        assert "is_archived" not in base

    def test_filter_is_narrower_than_base(self) -> None:
        base = _sql(_base_day_select())
        filtered = _sql(_exclude_cancelled_archived(_base_day_select()))
        assert len(filtered) > len(base)
