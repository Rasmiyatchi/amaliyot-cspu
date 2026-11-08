"""TZ "oxirgisi" item 9: Baholash qaydnomasi PDF oxirida imzo bloki.

Bo'lim boshlig'i ismi sozlamadan, amaliyot rahbari ismi qaydnomaga uzatiladi.
Shablon HTML renderini tekshiramiz (WeasyPrint kerak emas).
"""

from typing import Any

from app.services.pdf import _env

_BASE: dict[str, Any] = {
    "rows": [],
    "app_name": "CHDPU",
    "generated_at": "2026-11-08 20:00",
    "head_of_practice_name": "Sh.U.Narmataliyev",
    "supervisor_name": "Sirojiddinov Odiljon",
}


def _render(ctx: dict[str, Any]) -> str:
    return _env.get_template("reports/records_sheet.html").render(**ctx)


class TestRecordsSignature:
    def test_signature_block_has_both_roles_and_names(self) -> None:
        html = _render(_BASE)
        assert "Talabalar amaliyoti" in html
        assert "Sh.U.Narmataliyev" in html
        assert "Amaliyot rahbari" in html
        assert "Sirojiddinov Odiljon" in html

    def test_supervisor_name_optional(self) -> None:
        ctx = dict(_BASE)
        ctx["supervisor_name"] = None
        html = _render(ctx)
        # Yagona supervizor bo'lmasa — qator qoladi, ism bo'sh.
        assert "Amaliyot rahbari" in html
        assert "Sh.U.Narmataliyev" in html
